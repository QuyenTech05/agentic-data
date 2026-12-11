CREATE SCHEMA edi;
REVOKE ALL ON SCHEMA edi FROM PUBLIC;
GRANT USAGE ON SCHEMA edi TO edi_runtime;

CREATE TABLE edi.workspaces (id uuid PRIMARY KEY, name text NOT NULL);
CREATE TABLE edi.users (id uuid PRIMARY KEY, active boolean NOT NULL DEFAULT true);
CREATE TABLE edi.identities (
    issuer text NOT NULL,
    subject text NOT NULL,
    user_id uuid NOT NULL REFERENCES edi.users,
    PRIMARY KEY (issuer, subject)
);
CREATE TABLE edi.dev_credentials (
    digest bytea PRIMARY KEY CHECK (octet_length(digest) = 32),
    issuer text NOT NULL CHECK (issuer = 'edi-local-development'),
    subject text NOT NULL,
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    FOREIGN KEY (issuer, subject) REFERENCES edi.identities
);
CREATE TABLE edi.members (
    workspace_id uuid REFERENCES edi.workspaces,
    user_id uuid REFERENCES edi.users,
    role text NOT NULL CHECK (role IN ('analyst', 'reviewer', 'admin')),
    PRIMARY KEY (workspace_id, user_id)
);
CREATE TABLE edi.documents (
    workspace_id uuid NOT NULL REFERENCES edi.workspaces,
    id uuid NOT NULL,
    title text NOT NULL,
    source text NOT NULL,
    PRIMARY KEY (workspace_id, id),
    UNIQUE (id)
);
CREATE TABLE edi.versions (
    workspace_id uuid NOT NULL,
    document_id uuid NOT NULL,
    id uuid NOT NULL,
    version_no integer NOT NULL CHECK (version_no > 0),
    sha256 bytea NOT NULL CHECK (octet_length(sha256) = 32),
    size_bytes bigint NOT NULL CHECK (size_bytes > 0),
    lifecycle text NOT NULL DEFAULT 'active'
        CHECK (lifecycle IN ('active', 'archived', 'revoked')),
    PRIMARY KEY (workspace_id, document_id, id),
    UNIQUE (id),
    UNIQUE (workspace_id, document_id, sha256),
    UNIQUE (workspace_id, document_id, version_no),
    FOREIGN KEY (workspace_id, document_id) REFERENCES edi.documents
);
CREATE TABLE edi.document_grants (
    workspace_id uuid NOT NULL,
    document_id uuid NOT NULL,
    user_id uuid NOT NULL,
    PRIMARY KEY (workspace_id, document_id, user_id),
    FOREIGN KEY (workspace_id, document_id) REFERENCES edi.documents,
    FOREIGN KEY (workspace_id, user_id) REFERENCES edi.members ON DELETE CASCADE
);
CREATE TABLE edi.audit_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    actor_id uuid NOT NULL REFERENCES edi.users,
    workspace_id uuid NOT NULL REFERENCES edi.workspaces,
    action text NOT NULL,
    resource_id uuid NOT NULL,
    preserved_at timestamptz NOT NULL DEFAULT now(),
    outcome text NOT NULL CHECK (outcome IN ('allowed', 'denied'))
);

GRANT SELECT ON edi.users, edi.identities, edi.dev_credentials,
    edi.members, edi.documents, edi.versions, edi.document_grants, edi.workspaces TO edi_runtime;
GRANT INSERT, UPDATE, DELETE ON edi.members, edi.document_grants TO edi_runtime;
GRANT INSERT ON edi.audit_events, edi.versions TO edi_runtime;
