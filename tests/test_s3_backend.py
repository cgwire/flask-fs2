import logging

import boto3
import pytest
from botocore.exceptions import ClientError

from flask_fs.backends.s3 import S3Backend
from flask_fs.storage import Config

from .test_backend_mixin import BackendTestCase

# Hide over verbose boto3 logging
logging.getLogger("boto3").setLevel(logging.WARNING)
logging.getLogger("botocore").setLevel(logging.WARNING)


S3_SERVER = "http://localhost:9000"
S3_REGION = "us-east-1"
S3_ACCESS_KEY = "ABCDEFGHIJKLMNOQRSTU"
S3_SECRET_KEY = "abcdefghiklmnoqrstuvwxyz1234567890abcdef"


class S3BackendTest(BackendTestCase):
    hasher = "md5"

    @pytest.fixture(autouse=True)
    def setup(self):
        self.session = boto3.session.Session()
        self.config = boto3.session.Config(signature_version="s3v4")

        self.s3 = self.session.resource(
            "s3",
            config=self.config,
            endpoint_url=S3_SERVER,
            region_name=S3_REGION,
            aws_access_key_id=S3_ACCESS_KEY,
            aws_secret_access_key=S3_SECRET_KEY,
        )
        self.bucket = self.s3.Bucket("test")

        self.config = Config(
            endpoint=S3_SERVER,
            region=S3_REGION,
            access_key=S3_ACCESS_KEY,
            secret_key=S3_SECRET_KEY,
            create_bucket=True,
        )
        self.backend = S3Backend("test", self.config)
        yield
        for obj in self.bucket.objects.all():
            obj.delete()
        self.bucket.delete()

    def put_file(self, filename, content):
        self.bucket.put_object(Key=filename, Body=content)

    def get_file(self, filename):
        obj = self.bucket.Object(filename).get()
        return obj["Body"].read()

    def file_exists(self, filename):
        try:
            self.bucket.Object(filename).load()
            return True
        except ClientError:
            return False

    def requests_of(self, call):
        requests = []
        events = self.backend.s3.meta.client.meta.events
        events.register(
            "before-call.s3",
            lambda model, **kwargs: requests.append(model.name),
        )
        call()
        return requests

    def test_is_missing_makes_no_request_and_refuses_a_failure(self):
        self.put_file("file.test", "test")
        busy = ClientError({"Error": {"Code": "503"}}, "GetObject")

        requests = self.requests_of(
            lambda: self.backend.is_missing("file.test", busy)
        )

        assert requests == []
        assert not self.backend.is_missing("file.test", busy)
        assert not self.backend.is_missing("file.test", OSError("reset"))

    def test_exists_fails_when_s3_cannot_tell_if_the_file_exists(self, mocker):
        self.put_file("file.test", "test")
        busy = ClientError({"Error": {"Code": "503"}}, "HeadObject")
        mocker.patch.object(
            self.backend.s3.meta.client, "head_object", side_effect=busy
        )

        with pytest.raises(ClientError):
            self.backend.exists("file.test")


def test_s3_backend_passes_its_settings_to_boto3(mocker):
    """The S3 server of the tests accepts any credentials: check them here."""
    session = mocker.patch("flask_fs.backends.s3.boto3.session.Session")
    config = Config(
        endpoint=S3_SERVER,
        region=S3_REGION,
        access_key=S3_ACCESS_KEY,
        secret_key=S3_SECRET_KEY,
    )

    S3Backend("test", config)

    resource = session.return_value.resource
    resource.assert_called_once_with(
        "s3",
        config=mocker.ANY,
        endpoint_url=S3_SERVER,
        region_name=S3_REGION,
        aws_access_key_id=S3_ACCESS_KEY,
        aws_secret_access_key=S3_SECRET_KEY,
    )
    assert resource.call_args.kwargs["config"].signature_version == "s3v4"


def test_s3_backend_passes_its_timeout_and_retries_to_boto3(mocker):
    session = mocker.patch("flask_fs.backends.s3.boto3.session.Session")
    config = Config(
        endpoint=S3_SERVER,
        region=S3_REGION,
        access_key=S3_ACCESS_KEY,
        secret_key=S3_SECRET_KEY,
        timeout="0.5",
        retries="0",
    )

    S3Backend("test", config)

    s3config = session.return_value.resource.call_args.kwargs["config"]
    assert s3config.connect_timeout == 0.5
    assert s3config.read_timeout == 0.5
    assert s3config.retries == {"max_attempts": 0}
