import logging
from time import sleep

import httpx
from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy.exc import OperationalError

from api.settings import Settings
from tools.database import database
from tools.storage import Storage
from tools.telemetry import cloud_client, sync_one
from workflows.retention import purge_one

logger = logging.getLogger(__name__)


def main():
    settings = Settings()
    db = database(settings)
    client = cloud_client(settings)
    storage = Storage(settings) if settings.s3_access_key and settings.s3_secret_key else None
    while True:
        purged = sent = False
        if storage is not None:
            try:
                with db.begin() as session:
                    purged = purge_one(session, storage)
            except (BotoCoreError, ClientError, OperationalError):
                logger.warning("Document purge pending")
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
