"""Isolated parser subprocess entry point."""
import resource
import sys
from contextlib import redirect_stdout

from app.edi.document_ir import DocumentError, parse_document
from app.edi.storage import MAX_BYTES

MAX_IR_BYTES = 16 * 1024 * 1024


def main() -> None:
    resource.setrlimit(resource.RLIMIT_AS, (1024**3, 1024**3))
    resource.setrlimit(resource.RLIMIT_CPU, (20, 22))
    try:
        with redirect_stdout(sys.stderr):
            result = parse_document(sys.stdin.buffer.read(MAX_BYTES + 1), sys.argv[1])
        ir = result.model_dump_json().encode()
        if len(ir) > MAX_IR_BYTES:
            raise DocumentError("structure_limit")
    except DocumentError as exc:
        print(str(exc), end="")
        sys.exit(2)
    sys.stdout.buffer.write(ir)


if __name__ == "__main__":
    main()
