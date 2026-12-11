# EDI M0 local runbook

Use `app/edi/`, `compose.edi.yaml`, and the EDI storage directory under `runs/edi/`. The legacy prototype uses `app.cli`, `app.ui`, `make up`, and its own PostgreSQL instance. Use synthetic files and the EDI fixture registration path to exercise workspace access. The legacy eval measures the prototype question grammar.

Use Python 3.10, Docker Compose, and the pinned direct dependencies in `requirements.txt`. Run the commands from the repository root with the virtual environment active.

```sh
python -m pip install -r requirements.txt
export EDI_MIGRATION_PASSWORD="$(openssl rand -hex 24)"
export EDI_RUNTIME_PASSWORD="$(openssl rand -hex 24)"
export EDI_MIGRATION_DSN="postgresql://edi_migrator:${EDI_MIGRATION_PASSWORD}@127.0.0.1:55433/edi"
export EDI_RUNTIME_DSN="postgresql://edi_runtime:${EDI_RUNTIME_PASSWORD}@127.0.0.1:55433/edi"
export EDI_DEPLOYMENT=development
export EDI_ORIGINALS=runs/edi/originals
docker compose -f compose.edi.yaml -p edi-m0 up -d --wait
python -m app.edi.database
make check
make check-edi
```

The passwords initialize a new volume. Keep them in a private shell configuration for later sessions using the same volume. To start with a fresh test volume, use a new Compose project and an unused port, and update both DSNs. The legacy Compose project has its own port and volume.

`python -m app.edi.dev user --new-workspace "EDI dev"` creates a local workspace and its first admin. `python -m app.edi.dev user` creates a user with no workspace access. The command shows the credential once. The token expires in 24 hours. `python -m app.edi.dev revoke USER_ID` revokes it. Treat terminal output as secret. Start the development API with `python -m app.edi.dev serve`; it listens at `127.0.0.1:8000`. Keep it on loopback without a reverse proxy. The regular application entry point requires a future deployment provider.

| Action | Rule |
|---|---|
| Assign or remove a member | Active admin of the named workspace. A workspace retains at least one active admin. |
| Grant or revoke document read | Active admin of the document's workspace. The target must have membership there. |
| Open a source version | Active member, explicit document grant, and active version. The same rule applies to admins. |
| Remove membership | Associated grants cascade. Adding the member again requires fresh grants. |

Set the role with `PUT /api/v1/workspaces/{workspace}/members/{user}` and a body such as `{"role":"analyst"}`. Grant source access with `PUT /api/v1/workspaces/{workspace}/documents/{document}/grants/{user}`. Use `DELETE` on the same paths to revoke. All protected routes take a bearer credential in the authorization header. Audit stores the action, outcome, timestamp, and verified scope. Authentication failures are anonymous. Permission denials include the verified actor when available, and workspace only when independently established by membership or authorized source lookup. Denied events omit requested resource IDs. Missing, damaged, or unreadable originals are recorded as source-integrity denials. The loopback guard and request-schema validation reject traffic before application authorization. They do not write to the EDI audit database. Never log credentials, token digests, headers, source content, filenames, paths, checksums, or raw queries in denial events. Existing denied audit rows from the first M0 migration are preserved. The second migration enforces the new resource-ID rule for new rows.

The PostgreSQL integration suite uses fixture registration to verify source storage and ACLs. No M0 upload route is available. Keep the originals directory private. The application verifies byte length and SHA-256 after authorization and sends the same verified bytes as the attachment. A read buffers at most 50 MiB plus one byte. Unavailable, unauthorized, and damaged originals return the same 404 response. After stopping writers, `python -m app.edi.dev orphans` lists unreferenced files for operator review. The check does not remove files.

The legacy grammar evaluated 100 generated cases. It measures fixed-grammar parsing only. The M0 gold below `data/synthetic/edi/` is separate and describes fixture behavior. The independently annotated real-document evaluation gate is defined in [D-13](adr/D-13.md).
