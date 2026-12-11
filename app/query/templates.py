from app.schemas import Question

SQL = """SELECT f.value_vnd, f.scope, d.filename, d.file_hash, f.source_sheet, f.source_row
FROM facts f JOIN documents d ON d.id = f.document_id
WHERE f.ticker = %s AND f.period = %s AND f.scope = %s AND f.metric = %s AND f.status = 'approved'
ORDER BY f.id LIMIT 2"""


def lookup(conn, question: Question):
    with conn.transaction():
        conn.execute("SET TRANSACTION READ ONLY")
        conn.execute("SET LOCAL statement_timeout = '5s'")
        rows = conn.execute(SQL, (question.ticker, question.period, question.scope, question.metric)).fetchall()
    if len(rows) > 1:
        raise ValueError("Có nhiều nguồn phù hợp; cần đối chiếu trước khi kết luận")
    return rows


def pending_ids(conn, question: Question):
    with conn.transaction():
        conn.execute("SET TRANSACTION READ ONLY")
        conn.execute("SET LOCAL statement_timeout = '5s'")
        rows = conn.execute(
            """SELECT id FROM facts
            WHERE ticker = %s AND period = %s AND scope = %s AND metric = %s
              AND status = 'pending'
            ORDER BY id LIMIT 10""",
            (question.ticker, question.period, question.scope, question.metric),
        ).fetchall()
    return [row["id"] for row in rows]
