import io
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.edi.api import create_app
from app.edi.database import connect, migrate
from app.edi.dev import create_local_app, provision_user
from app.edi.identity import LocalIdentityProvider
from app.edi.storage import Originals

PREFIX = "/api/v1"


@pytest.fixture(scope="module")
def database():
    migration = os.environ.get("EDI_MIGRATION_DSN")
    runtime = os.environ.get("EDI_RUNTIME_DSN")
    if not (migration and runtime):
        if os.environ.get("EDI_REQUIRE_DB") == "1":
            pytest.fail("Required integration database DSNs are missing")
        pytest.skip("Use make check-edi for PostgreSQL integration")
    migrate(migration, Path("migrations"))
    return migration, runtime


def test_migration_replay_rollback_and_runtime_role(database, tmp_path):
    migration, runtime = database
    assert migrate(migration, Path("migrations")) == []
    probe = f"edi_rollback_{uuid4().hex}"
    (tmp_path / "099_probe.sql").write_text(f"CREATE TABLE {probe} (id integer); SELECT 1/0;")
    with pytest.raises(psycopg.errors.DivisionByZero):
        migrate(migration, tmp_path)
    with connect(migration) as conn:
        assert conn.execute("SELECT to_regclass(%s) AS relation", (probe,)).fetchone()["relation"] is None
    with connect(runtime) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            conn.execute("CREATE TABLE edi.forbidden (id integer)")
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            conn.execute("DELETE FROM edi.audit_events")


def test_local_boundary(tmp_path):
    with pytest.raises(RuntimeError):
        create_app("unused", tmp_path, LocalIdentityProvider(None))
    with pytest.raises(RuntimeError):
        create_local_app("unused", tmp_path, "production")
    app = create_local_app("unused", tmp_path, "development")
    with TestClient(app, base_url="http://127.0.0.1", client=("192.0.2.1", 45678)) as client:
        assert client.get("/missing").status_code == 403
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 45678)) as client:
        assert client.get("/missing", headers={"Host": "untrusted.example"}).status_code == 403
        assert client.get("/missing", headers={"X-Forwarded-For": "127.0.0.1"}).status_code == 403
    assert len(app.routes) == 5


def test_acl_and_source_lifecycle(database, tmp_path, monkeypatch):
    migration, runtime = database
    with connect(migration) as owner:
        _, admin_token, workspace = provision_user(owner, "A")
        _, outsider_token, other_workspace = provision_user(owner, "B")
        user, user_token, _ = provision_user(owner)
        document = uuid4()
        owner.execute("INSERT INTO edi.documents VALUES (%s, %s, 'Fixture', 'synthetic')", (workspace, document))
        with pytest.raises(psycopg.errors.ForeignKeyViolation), owner.transaction():
            owner.execute("INSERT INTO edi.versions VALUES (%s,%s,%s,1,%s,1,'active')",
                          (other_workspace, document, uuid4(), b"x" * 32))

    originals = Originals(tmp_path)
    content = b"synthetic,125"
    def write():
        with connect(runtime) as conn:
            return originals.register_fixture(conn, workspace, document, io.BytesIO(content))

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = list(pool.map(lambda _: write(), range(2)))
    assert first == second
    with connect(runtime) as runtime_conn:
        assert originals.orphans(runtime_conn) == []
        with monkeypatch.context() as patch:
            patch.setattr("app.edi.storage.MAX_BYTES", 4)
            with pytest.raises(ValueError, match="size limit"):
                originals.register_fixture(runtime_conn, workspace, document, io.BytesIO(content))
        with monkeypatch.context() as patch:
            def fail_install(*_):
                raise OSError("simulated private volume failure")
            patch.setattr("app.edi.storage.os.link", fail_install)
            with pytest.raises(OSError):
                originals.register_fixture(runtime_conn, workspace, document, io.BytesIO(b"second"))
        assert runtime_conn.execute("SELECT count(*) AS count FROM edi.versions WHERE document_id=%s",
                                    (document,)).fetchone()["count"] == 1

    def headers(token):
        return {"Authorization": f"Bearer {token}"}

    admin = headers(admin_token)
    outsider = headers(outsider_token)
    reviewer = headers(user_token)
    member_url = f"{PREFIX}/workspaces/{workspace}/members/{user}"
    grant_url = f"{PREFIX}/workspaces/{workspace}/documents/{document}/grants/{user}"
    source_url = f"{PREFIX}/documents/{document}/versions/{first}/source"
    app = create_local_app(runtime, tmp_path, "development")
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 45678)) as client:
        assert client.get(source_url).status_code == 401
        assert client.get(source_url, headers=outsider).status_code == 404
        assert client.get(source_url, headers=admin).status_code == 404
        assert client.put(member_url, json={"role": "reviewer"}, headers=outsider).status_code == 404
        assert client.put(member_url, json={"role": "reviewer"}, headers=admin).status_code == 204
        assert client.put(grant_url, headers=reviewer).status_code == 403
        assert client.get(source_url, headers=reviewer).status_code == 404
        assert client.put(grant_url, headers=admin).status_code == 204
        download = client.get(source_url, headers=reviewer)
        assert (download.status_code, download.content) == (200, content)
        assert download.headers["cache-control"] == "no-store"
        assert client.get(source_url.replace(str(document), str(uuid4())), headers=reviewer).status_code == 404
        assert client.delete(grant_url, headers=admin).status_code == 204
        assert client.get(source_url, headers=reviewer).status_code == 404
        assert client.put(grant_url, headers=admin).status_code == 204
        assert client.delete(member_url, headers=admin).status_code == 204
        assert client.put(member_url, json={"role": "analyst"}, headers=admin).status_code == 204
        assert client.get(source_url, headers=reviewer).status_code == 404
        assert client.put(grant_url, headers=admin).status_code == 204
        with connect(migration) as conn:
            conn.execute("UPDATE edi.versions SET lifecycle='revoked' WHERE id=%s", (first,))
        assert client.get(source_url, headers=reviewer).status_code == 404
        with connect(migration) as conn:
            conn.execute("UPDATE edi.dev_credentials SET expires_at=now() WHERE subject=%s", (str(user),))
        assert client.get(source_url, headers=reviewer).status_code == 401
        with connect(migration) as conn:
            conn.execute("UPDATE edi.dev_credentials SET expires_at=now()+interval '1 hour', revoked_at=now() "
                         "WHERE subject=%s", (str(user),))
        assert client.get(source_url, headers=reviewer).status_code == 401

    with connect(migration) as conn:
        outcomes = conn.execute("SELECT outcome FROM edi.audit_events WHERE workspace_id=%s", (workspace,)).fetchall()
        assert {row["outcome"] for row in outcomes} == {"allowed", "denied"}
