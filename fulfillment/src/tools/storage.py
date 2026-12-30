import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from api.settings import Settings


class Storage:
    def __init__(self, settings: Settings):
        self.bucket = settings.s3_bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint_url,
            aws_access_key_id=(
                settings.s3_access_key.get_secret_value() if settings.s3_access_key else None
            ),
            aws_secret_access_key=(
                settings.s3_secret_key.get_secret_value() if settings.s3_secret_key else None
            ),
            region_name="us-east-1",
            config=Config(
                connect_timeout=3,
                read_timeout=5,
                retries={"total_max_attempts": 2},
                s3={"addressing_style": "path"},
            ),
        )

    def ensure_bucket(self):
        try:
            self.client.head_bucket(Bucket=self.bucket)
        except ClientError as error:
            if error.response["ResponseMetadata"]["HTTPStatusCode"] != 404:
                raise
            try:
                self.client.create_bucket(Bucket=self.bucket)
            except self.client.exceptions.BucketAlreadyOwnedByYou:
                pass

    def put(self, key, data):
        self.ensure_bucket()
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data)

    def get(self, key):
        with self.client.get_object(Bucket=self.bucket, Key=key)["Body"] as stream:
            return stream.read()

    def delete(self, key):
        try:
            self.client.delete_object(Bucket=self.bucket, Key=key)
        except self.client.exceptions.NoSuchBucket:
            pass
