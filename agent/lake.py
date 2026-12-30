"""The data lake: files in Amazon S3, or in a practice S3 server on this computer.

All the safety rules for the lake live here, in ordinary code. The AI can ask for
anything it likes, but it cannot get past these checks.
"""

import logging
import re

import boto3
from botocore.exceptions import ClientError

from agent.settings import BUCKET_PREFIX, CLEAN_BUCKET, LAKE_MODE


class LakeError(Exception):
    """A request the lake refused, with a reason a person can read."""


class Lake:
    def __init__(self, mode=LAKE_MODE):
        self.mode = mode
        if mode == "local":
            from moto.server import ThreadedMotoServer

            logging.getLogger("werkzeug").setLevel(logging.ERROR)  # hide its request log

            self.server = ThreadedMotoServer(ip_address="127.0.0.1", port=0, verbose=False)
            self.server.start()
            host, port = self.server.get_host_and_port()
            # Made-up keys and a local address, so this can never reach a real AWS account.
            self.s3 = boto3.client(
                "s3",
                endpoint_url=f"http://{host}:{port}",
                aws_access_key_id="local",
                aws_secret_access_key="local",
                region_name="us-east-1",
            )
        elif mode == "aws":
            self.s3 = boto3.client("s3")
        else:
            raise LakeError(f"LAKE_MODE must be 'local' or 'aws', not '{mode}'.")

    # ---------- checks ----------

    def _full_name(self, bucket):
        """Turn 'reports' into 'delivery-lake-reports', and refuse bad names."""
        name = bucket.strip().lower().replace("_", "-").replace(" ", "-")
        if not name.startswith(BUCKET_PREFIX):
            name = BUCKET_PREFIX + name
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", name):
            raise LakeError(f"'{bucket}' is not a valid bucket name.")
        return name

    def _must_exist(self, bucket):
        if bucket not in self.list_buckets():
            raise LakeError(f"There is no bucket called {bucket}.")

    def _must_be_changeable(self, bucket):
        if bucket == CLEAN_BUCKET:
            raise LakeError(f"{CLEAN_BUCKET} holds the source tables, so the agent can't change it.")

    # ---------- reading ----------

    def list_buckets(self):
        names = [b["Name"] for b in self.s3.list_buckets()["Buckets"]]
        return sorted(n for n in names if n.startswith(BUCKET_PREFIX))

    def list_files(self, bucket):
        bucket = self._full_name(bucket)
        self._must_exist(bucket)
        pages = self.s3.get_paginator("list_objects_v2").paginate(Bucket=bucket)
        return [(f["Key"], f["Size"]) for page in pages for f in page.get("Contents", [])]

    def read_file(self, bucket, path):
        bucket = self._full_name(bucket)
        try:
            return self.s3.get_object(Bucket=bucket, Key=path)["Body"].read()
        except ClientError as error:
            raise LakeError(f"Could not read {bucket}/{path}.") from error

    # ---------- changing ----------

    def create_bucket(self, bucket):
        bucket = self._full_name(bucket)
        if bucket in self.list_buckets():
            raise LakeError(f"{bucket} already exists.")
        region = self.s3.meta.region_name
        extra = {} if region == "us-east-1" else {
            "CreateBucketConfiguration": {"LocationConstraint": region}
        }
        self.s3.create_bucket(Bucket=bucket, **extra)
        return bucket

    def put_file(self, bucket, path, content, _setup=False):
        bucket = self._full_name(bucket)
        self._must_exist(bucket)
        if not _setup:
            self._must_be_changeable(bucket)
            if path in [name for name, _ in self.list_files(bucket)]:
                raise LakeError(f"{bucket}/{path} already exists. Delete it first or use a new name.")
        if isinstance(content, str):
            content = content.encode("utf-8")
        self.s3.put_object(Bucket=bucket, Key=path, Body=content)
        return f"{bucket}/{path}"

    def delete_file(self, bucket, path):
        bucket = self._full_name(bucket)
        self._must_exist(bucket)
        self._must_be_changeable(bucket)
        if path not in [name for name, _ in self.list_files(bucket)]:
            raise LakeError(f"There is no file called {bucket}/{path}.")
        self.s3.delete_object(Bucket=bucket, Key=path)
        return f"{bucket}/{path}"

    def delete_bucket(self, bucket):
        bucket = self._full_name(bucket)
        self._must_exist(bucket)
        self._must_be_changeable(bucket)
        if self.list_files(bucket):
            raise LakeError(f"{bucket} still has files in it. Delete those first.")
        self.s3.delete_bucket(Bucket=bucket)
        return bucket
