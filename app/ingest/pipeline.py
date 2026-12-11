from app.ingest.load import load
from app.ingest.parse import parse
from app.ingest.validate import validate
from app.trace import Trace


def ingest(path, conn):
    trace = Trace()
    report = trace.step("01_parse", parse, path)
    report = trace.step("02_validate", validate, report)
    return trace.step("03_load", load, report, conn)
