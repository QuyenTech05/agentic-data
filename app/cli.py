import argparse
import json
import sys
from pathlib import Path

import psycopg

from app.db import connect, initialize
from app.ingest.inspect_pdf import inspect_pdf
from app.ingest.pipeline import ingest
from app.ingest.review import approve as approve_fact
from app.query.parse_question import parse_question
from app.query.templates import lookup


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("ingest").add_argument("file", type=Path)
    sub.add_parser("review")
    sub.add_parser("inspect-pdf").add_argument("file", type=Path)
    approve = sub.add_parser("approve")
    approve.add_argument("id", type=int)
    approve.add_argument("--reviewer", required=True)
    approve.add_argument("--value", help="Giá trị sửa tính bằng VND")
    sub.add_parser("ask").add_argument("question")
    args = parser.parse_args()
    try:
        if args.command == "inspect-pdf":
            print(inspect_pdf(args.file).model_dump_json(indent=2))
            return 0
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
                result = approve_fact(conn, args.id, args.reviewer, args.value)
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
