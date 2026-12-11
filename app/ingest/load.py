from app.schemas import ParsedReport


def load(report: ParsedReport, conn) -> dict:
    with conn.transaction():
        doc = conn.execute("INSERT INTO documents (filename, file_hash) VALUES (%s, %s) RETURNING id", (report.filename, report.file_hash)).fetchone()
        for f in report.facts:
            conn.execute("""INSERT INTO facts (document_id, ticker, period, scope, metric, value_vnd, source_sheet, source_row)
                         VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""", (doc["id"], f.ticker, f.period, f.scope, f.metric, f.value_vnd, f.source_sheet, f.source_row))
    return {"document_id": doc["id"], "pending": len(report.facts)}
