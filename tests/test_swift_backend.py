import io
from datetime import datetime, timedelta, timezone

import pytest
import swiftclient

from flask_fs.backends.swift import SwiftBackend
from flask_fs.storage import Config

from .test_backend_mixin import BackendTestCase

USER = "test:tester"
KEY = "testing"
AUTHURL = "http://127.0.0.1:8085/auth/v1.0"
TENANT_NAME = ""
REGION_NAME = ""


class SwiftBackendTest(BackendTestCase):
    hasher = "md5"

    @pytest.fixture(autouse=True)
    def setup(self):
        self.conn = swiftclient.Connection(
            user=USER,
            key=KEY,
            authurl=AUTHURL,
        )
        self.container = "test"

        self.config = Config(
            {
                "user": USER,
                "key": KEY,
                "authurl": AUTHURL,
                "tenant_name": TENANT_NAME,
                "region_name": REGION_NAME,
                "auth_version": 1,
                "create_container": True,
            }
        )
        self.backend = SwiftBackend(self.container, self.config)

        yield

        try:
            headers, items = self.conn.get_container(self.backend.name)
            for i in items:
                self.conn.delete_object(self.backend.name, i["name"])

            self.conn.delete_container(self.backend.name)
        except swiftclient.ClientException as e:
            assert False, "Failed to delete container ->" + str(e)

    def put_file(self, filename, content):
        self.conn.put_object(self.container, filename, contents=content)

    def get_file(self, filename):
        _, data = self.conn.get_object(self.container, filename)
        return data

    def file_exists(self, filename):
        try:
            self.conn.head_object(self.container, filename)
            return True
        except swiftclient.ClientException:
            return False

    def test_save_text_stream(self, faker):
        content = str(faker.sentence())

        self.backend.save(io.StringIO(content), "test.txt")

        self.assert_text_equal("test.txt", content)

    def test_metadata_gives_the_modification_date_in_utc(self):
        self.put_file("file.txt", "content")

        modified = self.backend.metadata("file.txt")["modified"]

        assert modified.utcoffset() == timedelta(0)
        assert abs(datetime.now(timezone.utc) - modified) < timedelta(
            minutes=5
        )
