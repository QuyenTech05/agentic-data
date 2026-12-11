"""EDI policies and scoped resource access."""
from typing import Literal
from uuid import UUID

from app.edi.identity import Principal

Role = Literal["analyst", "reviewer", "admin"]


def actor_for(conn, principal: Principal) -> UUID | None:
    row = conn.execute("""
        SELECT u.id FROM edi.identities i JOIN edi.users u ON u.id=i.user_id
        WHERE i.issuer=%s AND i.subject=%s AND u.active
    """, (principal.issuer, principal.subject)).fetchone()
    return row["id"] if row else None


def workspace_role(conn, actor: UUID, workspace: UUID) -> Role | None:
    row = conn.execute("""
        SELECT role FROM edi.members WHERE workspace_id=%s AND user_id=%s
    """, (workspace, actor)).fetchone()
    return row["role"] if row else None


def audit(conn, actor, workspace, action, resource):
    conn.execute("""
        INSERT INTO edi.audit_events (actor_id, workspace_id, action, resource_id, outcome)
        VALUES (%s, %s, %s, %s, 'allowed')
    """, (actor, workspace, action, resource))


def audit_denial(conn, action, *, actor=None, workspace=None):
    conn.execute("""
        INSERT INTO edi.audit_events (actor_id, workspace_id, action, outcome)
        VALUES (%s, %s, %s, 'denied')
    """, (actor, workspace, action))


def readable_source(conn, actor, document, version):
    return conn.execute("""
        SELECT v.workspace_id, v.size_bytes, v.sha256
        FROM edi.versions v
        JOIN edi.document_grants g USING (workspace_id, document_id)
        JOIN edi.members m USING (workspace_id, user_id)
        WHERE g.user_id=%s AND v.document_id=%s AND v.id=%s AND v.lifecycle='active'
    """, (actor, document, version)).fetchone()
