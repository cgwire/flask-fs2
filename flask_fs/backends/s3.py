import codecs
import io
import logging
from contextlib import contextmanager

import boto3
from botocore.exceptions import ClientError

from . import BaseBackend

log = logging.getLogger(__name__)


class S3Backend(BaseBackend):
    """
    A backend for Amazon S3 and for the services that have the same API.

    The name of the bucket is the name of the storage.

    It uses these settings:

    - `endpoint`: The URL of the S3 API.
    - `region`: The region of the bucket.
    - `access_key`: The access key of the AWS credentials.
    - `secret_key`: The secret key of the AWS credentials.
    - `create_bucket`: If True, create the bucket if it does not exist.
      It is optional. The default value is False.
    - `timeout`: The time in seconds that a request waits for the connection,
      then for each part of the answer. It is optional. The default value
      is the value of boto3 (60 seconds).
    - `retries`: The number of times that boto3 sends a failed request
      again. It is optional. The default value is the value of boto3.
    """

    def __init__(self, name, config):
        super(S3Backend, self).__init__(name, config)

        self.session = boto3.session.Session()
        options = {"signature_version": "s3v4"}
        timeout = getattr(config, "timeout", None)
        if timeout is not None:
            options["connect_timeout"] = float(timeout)
            options["read_timeout"] = float(timeout)
        retries = getattr(config, "retries", None)
        if retries is not None:
            options["retries"] = {"max_attempts": int(retries)}
        self.s3config = boto3.session.Config(**options)

        self.s3 = self.session.resource(
            "s3",
            config=self.s3config,
            endpoint_url=config.endpoint,
            region_name=config.region,
            aws_access_key_id=config.access_key,
            aws_secret_access_key=config.secret_key,
        )
        self.bucket = self.s3.Bucket(name)

        bucket_exists = True

        if getattr(config, "create_bucket", False):
            try:
                self.s3.meta.client.head_bucket(Bucket=name)
            except ClientError as e:
                error_code = e.response["Error"]["Code"]
                if error_code == "404":
                    bucket_exists = False

            if not bucket_exists:
                try:
                    if config.region == "us-east-1":
                        self.bucket.create()
                    else:
                        self.bucket.create(
                            CreateBucketConfiguration={
                                "LocationConstraint": config.region
                            }
                        )
                except self.s3.meta.client.exceptions.BucketAlreadyOwnedByYou:
                    pass

    def exists(self, filename):
        """
        Return True if the given file exists, and False if S3 answers that it
        does not. If S3 cannot tell, raise its error: a failure is not an
        absent file.
        """
        try:
            self.bucket.Object(filename).load()
        except ClientError as error:
            if error.response["Error"]["Code"] != "404":
                raise
            return False
        return True

    def is_missing(self, filename, error):
        if not isinstance(error, ClientError):
            return False
        return error.response["Error"]["Code"] in ("404", "NoSuchKey")

    @contextmanager
    def open(self, filename, mode="r", encoding="utf8"):
        obj = self.bucket.Object(filename)
        if "r" in mode:
            f = obj.get()["Body"]
            yield f if "b" in mode else codecs.getreader(encoding)(f)
        else:  # mode == 'w'
            f = io.BytesIO() if "b" in mode else io.StringIO()
            yield f
            obj.put(Body=f.getvalue())

    def read(self, filename):
        obj = self.bucket.Object(filename).get()
        return obj["Body"].read()

    def read_chunks(self, filename, chunks_size=1024 * 1024):
        obj = self.bucket.Object(filename).get()
        return obj["Body"].iter_chunks(chunks_size)

    def write(self, filename, content):
        return self.bucket.put_object(
            Key=filename, Body=self.as_binary(content)
        )

    def delete(self, filename):
        """
        Delete the given file. If the filename is a directory, delete all the
        files in it.
        """
        self.bucket.Object(filename).delete()
        prefix = filename.rstrip("/") + "/"
        for obj in self.bucket.objects.filter(Prefix=prefix):
            obj.delete()

    def copy(self, filename, target):
        src = {
            "Bucket": self.bucket.name,
            "Key": filename,
        }
        self.bucket.copy(src, target)

    def list_files(self):
        for f in self.bucket.objects.all():
            yield f.key

    def get_metadata(self, filename):
        """
        Return the checksum, the size, the MIME type and the modification date
        of the given file. The checksum is the ETag of the object.
        """
        obj = self.bucket.Object(filename)
        checksum = "md5:{0}".format(obj.e_tag[1:-1])
        mime = obj.content_type.split(";", 1)[0] if obj.content_type else None
        return {
            "checksum": checksum,
            "size": obj.content_length,
            "mime": mime,
            "modified": obj.last_modified,
        }
