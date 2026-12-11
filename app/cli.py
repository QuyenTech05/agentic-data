import argparse
import json
import sys
from pathlib import Path

import psycopg

from app.db import connect, initialize
from app.ingest.pipeline import ingest
from app.query.parse_question import parse_question
from app.query.templates import lookup


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("ingest").add_argument("file", type=Path)
    sub.add_parser("review")
    approve = sub.add_parser("approve")
    approve.add_argument("id", type=int)
    approve.add_argument("--reviewer", required=True)
    sub.add_parser("ask").add_argument("question")
    args = parser.parse_args()
    try:
        question = parse_question(args.question) if args.command == "ask" else None
        with connect() as conn:
            initialize(conn)
            if args.command == "ingest":
                result = ingest(args.file, conn)
            elif args.command == "review":
                result = conn.execute("""SELECT f.id, f.ticker, f.period, f.scope, f.metric, f.value_vnd,
                    d.filename, d.file_hash, f.source_sheet, f.source_row FROM facts f
                    JOIN documents d ON d.id=f.document_id WHERE f.status='pending' ORDER BY f.id""").fetchall()
            elif args.command == "approve":
                if not args.reviewer.strip():
                    raise ValueError("Tên người duyệt không được rỗng")
                with conn.transaction():
                    row = conn.execute("UPDATE facts SET status='approved' WHERE id=%s AND status='pending' RETURNING id", (args.id,)).fetchone()
                    if not row:
                        raise ValueError("Không tìm thấy dòng đang chờ duyệt")
                    conn.execute("INSERT INTO reviews (fact_id, reviewer) VALUES (%s, %s)", (args.id, args.reviewer.strip()))
                result = row
            else:
                result = lookup(conn, question)
                if not result:
                    result = {"message": "Không có dữ liệu đã duyệt phù hợp"}
            print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    except (ValueError, OSError, psycopg.Error) as exc:
        print(f"Lỗi: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
