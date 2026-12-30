"""EDI API shared by identity providers."""
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel

from app.edi.authorization import (
    Role,
    actor_for,
    audit,
    audit_denial,
    readable_source,
    workspace_role,
)
from app.edi.database import connect
from app.edi.document_routes import document_routes
from app.edi.identity import IdentityProvider, LocalIdentityProvider
from app.edi.storage import Originals

PREFIX = "/api/v1"


class MembershipChange(BaseModel):
    role: Role


def create_app(dsn: str, root: Path, provider: IdentityProvider | None = None) -> FastAPI:
    """Regular entry point for a deployment with a non-development provider."""
    if provider is None or isinstance(provider, LocalIdentityProvider):
        raise RuntimeError("A deployment identity provider is required")
    return _build_api(dsn, root, lambda _: provider)


def _build_api(dsn: str, root: Path, identity: Callable[..., IdentityProvider]) -> FastAPI:
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    originals = Originals(root)

    @contextmanager
    def authenticated(request: Request):
        scheme, _, credential = request.headers.get("authorization", "").partition(" ")
        with connect(dsn) as conn:
            principal = identity(conn).authenticate(credential) if scheme.lower() == "bearer" else None
            actor = actor_for(conn, principal) if principal else None
            if actor is not None:
                yield conn, actor
                return
            audit_denial(conn, "authenticate")
        raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Bearer"})

    def admin_error(conn, actor, workspace):
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (str(workspace),))
        role = workspace_role(conn, actor, workspace)
        if role is None:
            audit_denial(conn, "manage_permissions", actor=actor)
            return HTTPException(404, "Workspace unavailable")
        if role != "admin":
            audit_denial(conn, "manage_permissions", actor=actor, workspace=workspace)
            return HTTPException(403, "Workspace administrator required")
        return None

    members_path = PREFIX + "/workspaces/{workspace}/members/{user}"

    def change_membership(request, workspace, user, role):
        with authenticated(request) as (conn, actor):
            denied = admin_error(conn, actor, workspace)
            if denied is None:
                denied = membership_error(conn, workspace, user, role)
                if denied is not None:
                    audit_denial(conn, "manage_permissions", actor=actor, workspace=workspace)
                else:
                    if role:
                        conn.execute("""
                            INSERT INTO edi.members (workspace_id, user_id, role) VALUES (%s, %s, %s)
                            ON CONFLICT (workspace_id, user_id) DO UPDATE SET role=excluded.role
                        """, (workspace, user, role))
                    else:
                        conn.execute("DELETE FROM edi.members WHERE workspace_id=%s AND user_id=%s", (workspace, user))
                    audit(conn, actor, workspace, "set_membership" if role else "remove_membership", user)
                    return Response(status_code=204)
        raise denied

    @api.put(members_path)
    def assign_member(request: Request, workspace: UUID, user: UUID, change: MembershipChange):
        return change_membership(request, workspace, user, change.role)

    @api.delete(members_path)
    def remove_member(request: Request, workspace: UUID, user: UUID):
        return change_membership(request, workspace, user, None)

    grants_path = PREFIX + "/workspaces/{workspace}/documents/{document}/grants/{user}"

    def change_grant(request, workspace, document, user, grant: bool):
        with authenticated(request) as (conn, actor):
            denied = admin_error(conn, actor, workspace)
            if denied is None:
                if not conn.execute("""
                    SELECT 1 FROM edi.documents WHERE workspace_id=%s AND id=%s
                """, (workspace, document)).fetchone() or not workspace_role(conn, user, workspace):
                    audit_denial(conn, "manage_permissions", actor=actor, workspace=workspace)
                    denied = HTTPException(404, "Document or member unavailable")
                else:
                    if grant:
                        conn.execute("""
                            INSERT INTO edi.document_grants VALUES (%s, %s, %s) ON CONFLICT DO NOTHING
                        """, (workspace, document, user))
                    else:
                        conn.execute("""
                            DELETE FROM edi.document_grants
                            WHERE workspace_id=%s AND document_id=%s AND user_id=%s
                        """, (workspace, document, user))
                    audit(conn, actor, workspace, "grant_document" if grant else "revoke_document", document)
                    return Response(status_code=204)
        raise denied

    @api.put(grants_path)
    def grant_document(request: Request, workspace: UUID, document: UUID, user: UUID):
        return change_grant(request, workspace, document, user, True)

    @api.delete(grants_path)
    def revoke_document(request: Request, workspace: UUID, document: UUID, user: UUID):
        return change_grant(request, workspace, document, user, False)

    @api.get(PREFIX + "/documents/{document}/versions/{version}/source")
    def download_original(request: Request, document: UUID, version: UUID):
        with authenticated(request) as (conn, actor):
            source = readable_source(conn, actor, document, version)
            if source is None:
                audit_denial(conn, "read_source", actor=actor)
            else:
                workspace = source["workspace_id"]
                snapshot = originals.verified_bytes(workspace, document, version, source["size_bytes"], source["sha256"])
                if snapshot is not None:
                    audit(conn, actor, workspace, "read_source", document)
                    return Response(
                        snapshot,
                        media_type="application/octet-stream",
                        headers={"Content-Disposition": "attachment", "Cache-Control": "no-store"},
                    )
                audit_denial(conn, "source_integrity", actor=actor, workspace=workspace)
        raise HTTPException(404, "Source unavailable")

    document_routes(api, authenticated, originals, PREFIX)
    return api


def membership_error(conn, workspace, user, role):
    if role and not conn.execute("SELECT 1 FROM edi.users WHERE id=%s AND active", (user,)).fetchone():
        return HTTPException(404, "User unavailable")
    if role != "admin" and workspace_role(conn, user, workspace) == "admin":
        another = conn.execute("""
            SELECT 1 FROM edi.members m JOIN edi.users u ON u.id=m.user_id
            WHERE m.workspace_id=%s AND m.role='admin' AND u.active AND u.id<>%s
        """, (workspace, user)).fetchone()
        if another is None:
            return HTTPException(409, "Workspace requires an active administrator")
    return None
