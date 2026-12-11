import psycopg
from psycopg.rows import dict_row

from app.config import database_url

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 filename text NOT NULL, file_hash text NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS facts (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 document_id bigint NOT NULL REFERENCES documents(id),
 ticker text NOT NULL, period integer NOT NULL, scope text NOT NULL,
 metric text NOT NULL, value_vnd numeric NOT NULL,
 source_sheet text NOT NULL, source_row integer NOT NULL,
 status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved'))
);
CREATE TABLE IF NOT EXISTS reviews (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 fact_id bigint NOT NULL REFERENCES facts(id), reviewer text NOT NULL,
 reviewed_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE reviews ADD COLUMN IF NOT EXISTS old_value_vnd numeric;
ALTER TABLE reviews ADD COLUMN IF NOT EXISTS new_value_vnd numeric;
"""


def connect():
    return psycopg.connect(database_url(), row_factory=dict_row)


def initialize(conn):
    with conn.transaction():
        conn.execute(SCHEMA)
