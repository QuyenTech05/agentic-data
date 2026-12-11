"""EDI API shared by identity providers."""
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.edi.authorization import (
    Role,
    actor_for,
    audit,
    readable_source,
    workspace_role,
)
from app.edi.database import connect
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
            if actor is None:
                raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Bearer"})
            yield conn, actor

    def authorize_admin(conn, actor, workspace, resource):
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (str(workspace),))
        role = workspace_role(conn, actor, workspace)
        if not role:
            raise HTTPException(404, "Workspace unavailable")
        if role != "admin":
            audit(conn, actor, workspace, "manage_permissions", resource, "denied")
            return False
        return True

    members_path = PREFIX + "/workspaces/{workspace}/members/{user}"

    def change_membership(request, workspace, user, role):
        with authenticated(request) as (conn, actor):
            if authorize_admin(conn, actor, workspace, user):
                verify_membership_change(conn, workspace, user, role)
                if role:
                    conn.execute("""
                        INSERT INTO edi.members (workspace_id, user_id, role) VALUES (%s, %s, %s)
                        ON CONFLICT (workspace_id, user_id) DO UPDATE SET role=excluded.role
                    """, (workspace, user, role))
                else:
                    conn.execute("DELETE FROM edi.members WHERE workspace_id=%s AND user_id=%s", (workspace, user))
                audit(conn, actor, workspace, "set_membership" if role else "remove_membership", user)
                return Response(status_code=204)
        raise HTTPException(403, "Workspace administrator required")

    @api.put(members_path)
    def assign_member(request: Request, workspace: UUID, user: UUID, change: MembershipChange):
        return change_membership(request, workspace, user, change.role)

    @api.delete(members_path)
    def remove_member(request: Request, workspace: UUID, user: UUID):
        return change_membership(request, workspace, user, None)

    grants_path = PREFIX + "/workspaces/{workspace}/documents/{document}/grants/{user}"

    def change_grant(request, workspace, document, user, grant: bool):
        with authenticated(request) as (conn, actor):
            if authorize_admin(conn, actor, workspace, document):
                if not conn.execute("""
                    SELECT 1 FROM edi.documents WHERE workspace_id=%s AND id=%s
                """, (workspace, document)).fetchone() or not workspace_role(conn, user, workspace):
                    raise HTTPException(404, "Document or member unavailable")
                if grant:
                    conn.execute("""
                        INSERT INTO edi.document_grants VALUES (%s, %s, %s) ON CONFLICT DO NOTHING
                    """, (workspace, document, user))
                else:
                    conn.execute("""
                        DELETE FROM edi.document_grants WHERE workspace_id=%s AND document_id=%s AND user_id=%s
                    """, (workspace, document, user))
                audit(conn, actor, workspace, "grant_document" if grant else "revoke_document", document)
                return Response(status_code=204)
        raise HTTPException(403, "Workspace administrator required")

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
            if source:
                path = originals.path(source["workspace_id"], document, version)
                if path.is_file() and path.stat().st_size == source["size_bytes"]:
                    audit(conn, actor, source["workspace_id"], "read_source", document)
                    return StreamingResponse(
                        stream_original(path),
                        media_type="application/octet-stream",
                        headers={"Content-Disposition": "attachment", "Cache-Control": "no-store"},
                    )
                audit(conn, actor, source["workspace_id"], "read_source", document, "denied")
        raise HTTPException(404, "Source unavailable")

    return api


def stream_original(path: Path):
    with path.open("rb") as source:
        while chunk := source.read(65536):
            yield chunk


def verify_membership_change(conn, workspace, user, role):
    if role and not conn.execute("SELECT 1 FROM edi.users WHERE id=%s AND active", (user,)).fetchone():
        raise HTTPException(404, "User unavailable")
    if role != "admin" and workspace_role(conn, user, workspace) == "admin":
        another = conn.execute("""
            SELECT 1 FROM edi.members m JOIN edi.users u ON u.id=m.user_id
            WHERE m.workspace_id=%s AND m.role='admin' AND u.active AND u.id<>%s
        """, (workspace, user)).fetchone()
        if another is None:
            raise HTTPException(409, "Workspace requires an active administrator")
