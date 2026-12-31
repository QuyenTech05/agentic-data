import logging
from datetime import UTC, datetime
from time import monotonic, sleep

import httpx
from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy.exc import OperationalError

from api.settings import Settings
from tools.chat_limits import expire_limits
from tools.database import database
from tools.storage import Storage
from tools.telemetry import cloud_client, expire_traces, sync_one
from workflows.retention import purge_one

logger = logging.getLogger(__name__)


def purge_pending(db, storage, retry, now):
    try:
        with db.begin() as session:
            return purge_one(session, storage, retry=retry, now=now)
    except (BotoCoreError, ClientError, OperationalError):
        logger.warning("Document purge pending")
        return False


def main():
    settings = Settings()
    db = database(settings)
    client = cloud_client(settings)
    storage = Storage(settings) if settings.s3_access_key and settings.s3_secret_key else None
    retry = {}
    next_maintenance = 0
    while True:
        purged = sent = False
        if storage is not None:
            purged = purge_pending(db, storage, retry, datetime.now(UTC))
        if monotonic() >= next_maintenance:
            next_maintenance = monotonic() + 10
            try:
                with db.begin() as session:
                    if expire_traces(session, pending_limit=settings.trace_pending_limit):
                        logger.warning("Trace backlog limit exceeded")
                    expire_limits(session)
            except OperationalError:
                logger.warning("Trace maintenance pending")
        if client is not None:
            try:
                with db.begin() as session:
                    sent = sync_one(session, client)
            except (httpx.HTTPError, ValueError, OperationalError):
                logger.warning("Trace delivery pending")
        if not (purged or sent):
            sleep(10)


if __name__ == "__main__":
    main()
