"""Local-only identity setup and API launcher."""
import argparse
import hashlib
import os
import re
import secrets
from pathlib import Path
from uuid import UUID, uuid4

import uvicorn
from fastapi.responses import JSONResponse

from app.edi.api import _build_api
from app.edi.database import connect
from app.edi.identity import LocalIdentityProvider
from app.edi.storage import Originals


def require_local_profile(profile: str) -> None:
    if profile != "development":
        raise RuntimeError("Local identity requires EDI_DEPLOYMENT=development")


def create_local_app(dsn: str, root: Path, profile: str):
    require_local_profile(profile)
    api = _build_api(dsn, root, LocalIdentityProvider)

    @api.middleware("http")
    async def local_requests(request, call_next):
        host = request.headers.get("host", "")
        if not request.client or request.client.host != "127.0.0.1" or not re.fullmatch(
            r"(?:127\.0\.0\.1|localhost)(?::[0-9]{1,5})?", host
        ):
            return JSONResponse({"detail": "Development requests require loopback"}, 403)
        if any(name.startswith("x-forwarded-") or name == "forwarded" for name in request.headers):
            return JSONResponse({"detail": "Development requests cannot use proxy headers"}, 403)
        return await call_next(request)

    return api


def provision_user(conn, workspace_name: str | None = None):
    user = uuid4()
    credential = secrets.token_urlsafe(32)
    digest = hashlib.sha256(credential.encode("ascii")).digest()
    conn.execute("INSERT INTO edi.users (id) VALUES (%s)", (user,))
    conn.execute("INSERT INTO edi.identities VALUES ('edi-local-development', %s, %s)", (str(user), user))
    conn.execute("""
        INSERT INTO edi.dev_credentials (digest, issuer, subject, expires_at)
        VALUES (%s, 'edi-local-development', %s, now() + interval '24 hours')
    """, (digest, str(user)))
    workspace = None
    if workspace_name:
        workspace = uuid4()
        conn.execute("INSERT INTO edi.workspaces VALUES (%s, %s)", (workspace, workspace_name))
        conn.execute("INSERT INTO edi.members VALUES (%s, %s, 'admin')", (workspace, user))
    return user, credential, workspace


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("serve")
    commands.add_parser("orphans")
    commands.add_parser("user").add_argument("--new-workspace")
    commands.add_parser("revoke").add_argument("user", type=UUID)
    args = parser.parse_args()
    profile = os.environ.get("EDI_DEPLOYMENT", "")
    require_local_profile(profile)
    if args.command == "serve":
        app = create_local_app(os.environ["EDI_RUNTIME_DSN"], Path(os.environ["EDI_ORIGINALS"]), profile)
        uvicorn.run(app, host="127.0.0.1", port=8000, proxy_headers=False, access_log=False)
        return
    if args.command == "orphans":
        with connect(os.environ["EDI_RUNTIME_DSN"]) as conn:
            for path in Originals(Path(os.environ["EDI_ORIGINALS"])).orphans(conn):
                print(path)
        return
    with connect(os.environ["EDI_MIGRATION_DSN"]) as conn:
        if args.command == "revoke":
            conn.execute("""
                UPDATE edi.dev_credentials SET revoked_at=now()
                WHERE subject=%s AND revoked_at IS NULL
            """, (str(args.user),))
            return
        user, credential, workspace = provision_user(conn, args.new_workspace)
    print(f"User {user}")
    if workspace:
        print(f"Workspace {workspace}")
    print(credential)


if __name__ == "__main__":
    main()
