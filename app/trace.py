import json
import traceback
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


class Trace:
    def __init__(self):
        self.directory = Path("runs") / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid4().hex)  # noqa: UP017
        self.directory.mkdir(parents=True)

    def step(self, name, function, *args):
        try:
            result = function(*args)
            data = result.model_dump(mode="json") if hasattr(result, "model_dump") else result
            (self.directory / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
            return result
        except Exception:
            (self.directory / f"{name}.error.txt").write_text(traceback.format_exc(), encoding="utf-8")
            raise
