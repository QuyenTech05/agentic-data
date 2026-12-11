import io
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from uuid import UUID, uuid4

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
    assert not any(segment in route.path for route in app.routes for segment in ("/query", "/review", "/candidates"))


def test_acl_and_source_lifecycle(database, tmp_path, monkeypatch):
    migration, runtime = database
    with connect(migration) as owner:
        _, admin_token, workspace = provision_user(owner, "A")
        outsider_id, outsider_token, other_workspace = provision_user(owner, "B")
        user, user_token, _ = provision_user(owner)
        document, other_document = uuid4(), uuid4()
        owner.execute("INSERT INTO edi.documents VALUES (%s, %s, 'Other fixture', 'synthetic')",
                      (other_workspace, other_document))
        owner.execute("INSERT INTO edi.documents VALUES (%s, %s, 'Fixture', 'synthetic')", (workspace, document))
        with pytest.raises(psycopg.errors.ForeignKeyViolation), owner.transaction():
            owner.execute("INSERT INTO edi.versions VALUES (%s,%s,%s,1,%s,1,'active')",
                          (other_workspace, document, uuid4(), b"x" * 32))

    originals = Originals(tmp_path)
    content = b"synthetic,125"
    def write():
        with connect(runtime) as conn:
            return originals.register_original(conn, workspace, document, io.BytesIO(content))

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = list(pool.map(lambda _: write(), range(2)))
    assert first == second
    with connect(runtime) as runtime_conn:
        other_version = originals.register_original(runtime_conn, other_workspace, other_document, io.BytesIO(content))
        assert originals.orphans(runtime_conn) == []
        with monkeypatch.context() as patch:
            patch.setattr("app.edi.storage.MAX_BYTES", 4)
            with pytest.raises(ValueError, match="size limit"):
                originals.register_original(runtime_conn, workspace, document, io.BytesIO(content))
        with monkeypatch.context() as patch:
            def fail_install(*_):
                raise OSError("simulated private volume failure")
            patch.setattr("app.edi.storage.os.link", fail_install)
            with pytest.raises(OSError):
                originals.register_original(runtime_conn, workspace, document, io.BytesIO(b"second"))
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
    with connect(migration) as conn:
        before = conn.execute("SELECT COALESCE(MAX(id), 0) AS id FROM edi.audit_events").fetchone()["id"]
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 45678)) as client:
        assert client.get(source_url).status_code == 401
        assert client.get(source_url, headers={"Authorization": "Bearer invalid"}).status_code == 401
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
        unmatched = f"{PREFIX}/documents/{document}/versions/{other_version}/source"
        assert client.get(unmatched, headers=reviewer).status_code == 404
        assert client.get(source_url.replace(str(document), str(other_document)), headers=reviewer).status_code == 404
        path = originals.path(workspace, document, first)
        path.write_bytes(b"synthetic,999")
        assert path.stat().st_size == len(content)
        tampered = client.get(source_url, headers=reviewer)
        assert tampered.status_code == 404
        assert b"synthetic,999" not in tampered.content
        path.unlink()
        assert client.get(source_url, headers=reviewer).json() == tampered.json()
        path.write_bytes(content)
        assert client.get(source_url, headers=reviewer).content == content
        with connect(migration) as conn:
            conn.execute("UPDATE edi.users SET active=false WHERE id=%s", (user,))
        assert client.get(source_url, headers=reviewer).status_code == 401
        with connect(migration) as conn:
            conn.execute("UPDATE edi.users SET active=true WHERE id=%s", (user,))
        assert client.get(source_url, headers=reviewer).status_code == 200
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
        rows = conn.execute("""
            SELECT action, outcome, actor_id, workspace_id, resource_id FROM edi.audit_events WHERE id>%s
        """, (before,)).fetchall()
        denials = [row for row in rows if row["outcome"] == "denied"]
        assert all(row["resource_id"] is None for row in denials)
        auth_denials = [row for row in denials if row["action"] == "authenticate"]
        assert len(auth_denials) == 5
        assert all(row["actor_id"] is None and row["workspace_id"] is None for row in auth_denials)
        outsider_denials = [row for row in denials if row["actor_id"] == outsider_id]
        assert {row["action"] for row in outsider_denials} == {"read_source", "manage_permissions"}
        assert all(row["workspace_id"] is None for row in outsider_denials)
        integrity_denials = [row for row in denials if row["action"] == "source_integrity"]
        assert len(integrity_denials) == 2
        assert all(row["actor_id"] == user and row["workspace_id"] == workspace for row in integrity_denials)
        assert any(row["action"] == "read_source" and row["outcome"] == "allowed"
                   and row["resource_id"] == document for row in rows)


def test_last_admin_remove_and_demote_are_rejected(database, tmp_path):
    migration, runtime = database
    with connect(migration) as conn:
        admin, token, workspace = provision_user(conn, "Single admin")
        disabled, _, _ = provision_user(conn)
        conn.execute("INSERT INTO edi.members VALUES (%s, %s, 'admin')", (workspace, disabled))
        conn.execute("UPDATE edi.users SET active=false WHERE id=%s", (disabled,))
    app = create_local_app(runtime, tmp_path, "development")
    path = f"{PREFIX}/workspaces/{workspace}/members/{admin}"
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 45678)) as client:
        assert client.delete(path, headers=headers).status_code == 409
        assert client.put(path, headers=headers, json={"role": "reviewer"}).status_code == 409
    with connect(migration) as conn:
        assert conn.execute("""
            SELECT role FROM edi.members WHERE workspace_id=%s AND user_id=%s
        """, (workspace, admin)).fetchone()["role"] == "admin"
        assert conn.execute("""
            SELECT COUNT(*) AS count FROM edi.audit_events
            WHERE workspace_id=%s AND actor_id=%s AND action='manage_permissions' AND outcome='denied'
        """, (workspace, admin)).fetchone()["count"] == 2


def test_concurrent_membership_changes_leave_one_active_admin(database, tmp_path):
    migration, runtime = database
    with connect(migration) as conn:
        first, first_token, workspace = provision_user(conn, "Concurrent workspace")
        second, second_token, _ = provision_user(conn)
        conn.execute("INSERT INTO edi.members VALUES (%s, %s, 'admin')", (workspace, second))
    app = create_local_app(runtime, tmp_path, "development")
    barrier = Barrier(2, timeout=10)

    def change_membership(user, token, remove):
        path = f"{PREFIX}/workspaces/{workspace}/members/{user}"
        headers = {"Authorization": f"Bearer {token}"}
        with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 45678)) as client:
            barrier.wait()
            if remove:
                return client.delete(path, headers=headers).status_code
            return client.put(path, headers=headers, json={"role": "reviewer"}).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        removal = pool.submit(change_membership, first, first_token, True)
        demotion = pool.submit(change_membership, second, second_token, False)
        assert sorted([removal.result(), demotion.result()]) == [204, 409]
    with connect(migration) as conn:
        assert conn.execute("""
            SELECT COUNT(*) AS count FROM edi.members m JOIN edi.users u ON u.id=m.user_id
            WHERE m.workspace_id=%s AND m.role='admin' AND u.active
        """, (workspace,)).fetchone()["count"] == 1


def test_upload_worker_evidence_and_isolation(database, tmp_path):
    from app.edi.ingestion import run_once

    migration, runtime = database
    with connect(migration) as conn:
        user, token, workspace = provision_user(conn, "M1 ingestion")
        _, foreign_token, _ = provision_user(conn, "M1 other workspace")
    app = create_local_app(runtime, tmp_path, "development")
    headers = {"Authorization": f"Bearer {token}"}
    foreign = {"Authorization": f"Bearer {foreign_token}"}
    upload_url = f"{PREFIX}/workspaces/{workspace}/documents"
    data = {"source": "synthetic", "security_class": "restricted"}
    files = {"file": ("report.csv", b"metric,2024\nrevenue,125\n")}
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 45678)) as client:
        assert client.post(upload_url, files=files, data=data, headers=foreign).status_code == 404
        assert client.post(upload_url, files={"file": ("bad.exe", b"file")}, data=data, headers=headers).status_code == 415
        uploaded = client.post(upload_url, files=files, data=data, headers=headers)
        assert uploaded.status_code == 202, uploaded.text
        ids = uploaded.json()
        assert client.post(upload_url, files=files, data=data, headers=headers).json() == ids
        status_url = f"{PREFIX}/jobs/{ids['job_id']}"
        assert client.get(status_url, headers=headers).json()["status"] == "queued"
        assert client.get(status_url, headers=foreign).status_code == 404
        assert client.post(status_url + "/retry", headers=foreign).status_code == 404
        assert client.post(status_url + "/retry", headers=headers).json()["status"] == "queued"
        assert run_once(runtime, Originals(tmp_path))
        result = client.get(status_url, headers=headers)
        assert result.status_code == 200
        assert result.json()["status"] == "needs_metadata_review", result.text
        evidence_url = f"{status_url}/evidence/3"
        assert client.get(evidence_url, headers=foreign).status_code == 404
        evidence = client.get(evidence_url, headers=headers).json()["evidence"]
        assert evidence["locator"] == {"kind": "csv", "row": 2, "column": 2}
        assert evidence["raw_text"] == "125"
        stored = Originals(tmp_path).path(workspace, UUID(ids["document_id"]), UUID(ids["version_id"]))
        stored.write_bytes(b"X" * stored.stat().st_size)
        assert client.get(evidence_url, headers=headers).status_code == 404
        stored.write_bytes(files["file"][1])
        assert client.get(evidence_url, headers=headers).status_code == 200
        assert client.get(f"{status_url}/evidence/-1", headers=headers).status_code == 404
        with connect(migration) as conn:
            conn.execute("DELETE FROM edi.document_grants WHERE document_id=%s AND user_id=%s",
                         (ids["document_id"], user))
        assert client.get(evidence_url, headers=headers).status_code == 404

        broken = client.post(upload_url, files={"file": ("broken.pdf", b"invalid pdf")}, data=data, headers=headers)
        assert broken.status_code == 202
        assert run_once(runtime, Originals(tmp_path))
        bad_status = client.get(f"{PREFIX}/jobs/{broken.json()['job_id']}", headers=headers).json()
        assert (bad_status["status"], bad_status["reason"], bad_status["evidence_count"]) == (
            "failed", "invalid_file", 0,
        )
        assert client.post(f"{PREFIX}/jobs/{broken.json()['job_id']}/retry", headers=headers).status_code == 409


def test_worker_recovers_expired_lease_without_duplicate_processing(database, tmp_path):
    import io

    from app.edi.ingestion import claim, run_once

    migration, runtime = database
    with connect(migration) as conn:
        _, _, workspace = provision_user(conn, "M1 lease")
        document = uuid4()
        conn.execute("INSERT INTO edi.documents VALUES (%s,%s,'Lease','fixture')", (workspace, document))
    originals = Originals(tmp_path)
    with connect(runtime) as conn:
        version = originals.register_original(conn, workspace, document, io.BytesIO(b"metric,2024\nassets,125"))
        job = uuid4()
        conn.execute("""
            INSERT INTO edi.ingestion_jobs (id,workspace_id,document_id,version_id,format,security_class)
            VALUES (%s,%s,%s,%s,'csv','restricted')
        """, (job, workspace, document, version))
    with connect(runtime) as conn:
        first = claim(conn)
        assert first["id"] == job
    with connect(runtime) as conn:
        assert claim(conn) is None
        conn.execute("UPDATE edi.ingestion_jobs SET lease_until=now()-interval '1 second' WHERE id=%s", (job,))
    assert run_once(runtime, originals)
    with connect(runtime) as conn:
        final = conn.execute("SELECT status, attempts, lease_token FROM edi.ingestion_jobs WHERE id=%s",
                             (job,)).fetchone()
    assert final == {"status": "needs_metadata_review", "attempts": 2, "lease_token": None}
