from collections import OrderedDict
from threading import Lock
from time import monotonic


class SchemaCache:
    """Worker-local cache for already filtered field lists."""

    def __init__(self, ttl, capacity):
        self.ttl = ttl
        self.capacity = capacity
        self.values = OrderedDict()
        self.lock = Lock()

    def read(self, key):
        with self.lock:
            item = self.values.pop(key, None)
            if item is None:
                return "miss", None, len(self.values)
            expires, value = item
            if expires <= monotonic():
                return "expired", None, len(self.values)
            self.values[key] = item
            return "hit", value, len(self.values)

    def write(self, key, schemas):
        value = tuple((dataset, tuple(fields)) for dataset, fields in schemas.items())
        with self.lock:
            self.values[key] = (monotonic() + self.ttl, value)
            self.values.move_to_end(key)
            while len(self.values) > self.capacity:
                self.values.popitem(last=False)


def schema_fields(cache, trace, actor, policy, *, purpose, dataset, period, documents, load):
    with trace.step("schema_cache", kind="span", metadata={"purpose": purpose}) as step:
        if cache is None or not documents or any(not doc.published_at for doc in documents):
            step.decision = "bypass"
            return load()
        # Each request obtains the current publication and policy inputs from the database.
        # Prior keys become unreachable on every worker as soon as those inputs change.
        key = (
            actor.user_id,
            actor.role,
            policy,
            purpose,
            dataset,
            period,
            tuple(
                (
                    doc.id,
                    doc.dataset_type,
                    doc.data_from,
                    doc.data_to,
                    doc.published_at,
                    tuple(doc.fields),
                    tuple(doc.approved),
                )
                for doc in documents
            ),
        )
        try:
            step.decision, value, step.entries = cache.read(key)
        except RuntimeError:
            step.decision = "bypass_error"
            return load()
        if value is not None:
            return {name: list(fields) for name, fields in value}
        schemas = load()
        try:
            cache.write(key, schemas)
        except RuntimeError:
            step.decision = "bypass_error"
        return schemas
