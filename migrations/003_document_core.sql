CREATE TABLE edi.ingestion_jobs (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL,
    document_id uuid NOT NULL,
    version_id uuid NOT NULL UNIQUE,
    format text NOT NULL CHECK (format IN ('csv', 'xlsx', 'pdf')),
    security_class text NOT NULL CHECK (security_class IN ('public', 'internal', 'restricted')),
    status text NOT NULL DEFAULT 'queued' CHECK (
        status IN ('queued', 'running', 'needs_metadata_review', 'unsupported', 'failed')
    ),
    reason text,
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 3),
    lease_token uuid,
    lease_until timestamptz,
    ir jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (workspace_id, document_id, version_id) REFERENCES edi.versions
);
CREATE INDEX ingestion_jobs_queue ON edi.ingestion_jobs (status, created_at)
    WHERE status IN ('queued', 'running');
GRANT INSERT ON edi.documents TO edi_runtime;
GRANT SELECT, INSERT, UPDATE ON edi.ingestion_jobs TO edi_runtime;
