ALTER TABLE edi.audit_events
    ALTER COLUMN actor_id DROP NOT NULL,
    ALTER COLUMN workspace_id DROP NOT NULL,
    ALTER COLUMN resource_id DROP NOT NULL,
    ADD CHECK (outcome <> 'allowed' OR (
        actor_id IS NOT NULL AND workspace_id IS NOT NULL AND resource_id IS NOT NULL
    )),
    ADD CONSTRAINT denied_events_omit_resource
        CHECK (outcome <> 'denied' OR resource_id IS NULL) NOT VALID;
