import hashlib
import io
from datetime import datetime

import pytest


class PartReads(io.BytesIO):
    """
    A file that records the size of the largest read.
    """

    largest_read = 0

    def read(self, size=-1):
        data = super().read(size)
        self.largest_read = max(self.largest_read, len(data))
        return data


class BackendTestCase(object):
    def b(self, content):
        if isinstance(content, str):
            content = content.encode("latin-1")
        return content

    def put_file(self, filename, content):
        raise NotImplementedError("You must implement this method")

    def get_file(self, filename):
        raise NotImplementedError("You must implement this method")

    def file_exists(self, filename):
        raise NotImplementedError("You must implement this method")

    def assert_bin_equal(self, filename, expected):
        data = self.get_file(filename)
        assert data == self.b(expected)

    def assert_text_equal(self, filename, expected):
        data = self.get_file(filename)
        assert data == self.b(expected)

    def test_exists(self):
        self.put_file("file.test", "test")
        assert self.backend.exists("file.test")
        assert not self.backend.exists("other.test")

    def test_open_read(self, faker):
        content = str(faker.sentence())
        self.put_file("file.test", content)

        with self.backend.open("file.test") as f:
            data = f.read()
            assert isinstance(data, str)
            assert data == content

    def test_open_read_binary(self, faker):
        content = bytes(faker.binary())
        self.put_file("file.test", content)

        with self.backend.open("file.test", "rb") as f:
            data = f.read()
            assert isinstance(data, bytes)
            assert data == content

    def test_open_write_new_file(self, faker):
        filename = "test.text"
        content = str(faker.sentence())

        with self.backend.open(filename, "w") as f:
            f.write(content)

        self.assert_text_equal(filename, content)

    def test_open_write_new_file_with_prefix(self, faker):
        filename = "some/new/dir/test.text"
        content = str(faker.sentence())

        with self.backend.open(filename, "w") as f:
            f.write(content)

        self.assert_text_equal(filename, content)

    def test_open_write_new_binary_file(self, faker):
        filename = "test.bin"
        content = bytes(faker.binary())

        with self.backend.open(filename, "wb") as f:
            f.write(content)

        self.assert_bin_equal(filename, content)

    def test_open_write_existing_file(self, faker):
        filename = "test.txt"
        content = str(faker.sentence())
        self.put_file(filename, str(faker.sentence()))

        with self.backend.open(filename, "w") as f:
            f.write(content)

        self.assert_text_equal(filename, content)

    def test_read(self, faker):
        content = str(faker.sentence())
        self.put_file("file.test", content)

        assert self.backend.read("file.test") == self.b(content)

    def test_read_chunks(self, faker):
        content = str(faker.sentence())
        self.put_file("file.test", content)
        data = b""
        for chunk in self.backend.read_chunks("file.test"):
            data += chunk
        assert data == self.b(content)

    def test_read_chunks_of_the_given_size(self, faker):
        content = bytes(faker.binary(length=5000))
        self.put_file("file.test", content)

        chunks = list(self.backend.read_chunks("file.test", 1024))

        assert len(chunks) > 1
        assert max(len(chunk) for chunk in chunks) <= 1024
        assert b"".join(chunks) == content

    def test_is_missing_finds_the_error_of_a_missing_file(self):
        with pytest.raises(Exception) as read:
            self.backend.read("missing.test")
        with pytest.raises(Exception) as copy:
            self.backend.copy("missing.test", "other.test")

        assert self.backend.is_missing("missing.test", read.value)
        assert self.backend.is_missing("missing.test", copy.value)

    def test_is_missing_refuses_a_failure_on_a_file_that_exists(self):
        self.put_file("file.test", "test")

        assert not self.backend.is_missing("file.test", OSError("reset"))

    def test_read_chunks_of_a_missing_file_fails_at_the_call(self):
        with pytest.raises(Exception):
            self.backend.read_chunks("missing.test")

    def test_write_text(self, faker):
        content = str(faker.sentence())
        self.backend.write("test.txt", content)

        self.assert_text_equal("test.txt", content)

    def test_write_binary(self, faker):
        content = bytes(faker.binary())
        self.backend.write("test.bin", content)

        self.assert_bin_equal("test.bin", content)

    def test_write_file(self, faker, utils):
        content = bytes(faker.binary())
        self.backend.write("test.bin", utils.file(content))

        self.assert_bin_equal("test.bin", content)

    def test_write_with_prefix(self, faker):
        content = str(faker.sentence())
        self.backend.write("some/path/to/test.txt", content)

        self.assert_text_equal("some/path/to/test.txt", content)

    def test_delete(self, faker):
        content = faker.sentence()
        self.put_file("file.test", content)

        self.backend.delete("file.test")

        assert not self.file_exists("file.test")

    def test_delete_keeps_files_with_the_same_prefix(self, faker):
        content = faker.sentence()
        self.put_file("file.test", content)
        self.put_file("file.test.bak", content)

        self.backend.delete("file.test")

        assert not self.file_exists("file.test")
        assert self.file_exists("file.test.bak")

    def test_delete_directory(self, faker):
        content = faker.sentence()
        self.put_file("test/file.01", content)
        self.put_file("test/file.02", content)

        self.backend.delete("test")

        assert not self.file_exists("test/file.01")
        assert not self.file_exists("test/file.02")
        assert not self.file_exists("test")

    def test_write_reads_a_large_file_by_parts(self, faker):
        content = bytes(faker.binary(length=3 * 1024 * 1024))
        file = PartReads(content)

        self.backend.write("large.bin", file)

        self.assert_bin_equal("large.bin", content)
        assert file.largest_read < len(content)

    def test_save_reads_a_large_file_by_parts(self, faker):
        content = bytes(faker.binary(length=3 * 1024 * 1024))
        file = PartReads(content)

        self.backend.save(file, "large.bin")

        self.assert_bin_equal("large.bin", content)
        assert file.largest_read < len(content)

    def test_save_content(self, faker, utils):
        content = str(faker.sentence())
        storage = utils.filestorage("test.txt", content)
        self.backend.save(storage, "test.txt")

        self.assert_text_equal("test.txt", content)

    def test_save_from_file(self, faker, utils):
        content = bytes(faker.binary())
        f = utils.file(content)
        self.backend.save(f, "test.png")

        f.seek(0)

        self.assert_bin_equal("test.png", content)

    def test_save_with_filename(self, faker, utils):
        filename = "somewhere/test.test"
        content = str(faker.sentence())
        storage = utils.filestorage("test.txt", content)
        self.backend.save(storage, filename)

        self.assert_text_equal(filename, content)

    def test_list_files(self, faker, utils):
        files = set(["first.test", "second.test", "some/path/to/third.test"])
        for f in files:
            content = str(faker.sentence())
            self.put_file(f, content)

        assert set(self.backend.list_files()) == files

    def test_metadata(self, app, faker):
        content = str(faker.sentence())
        hasher = getattr(hashlib, self.hasher)
        hashed = hasher(content.encode("utf8")).hexdigest()
        self.put_file("file.txt", content)

        metadata = self.backend.metadata("file.txt")
        assert metadata["checksum"] == "{0}:{1}".format(self.hasher, hashed)
        assert metadata["size"] == len(content)
        assert metadata["mime"] in ("text/plain", "binary/octet-stream")
        assert isinstance(metadata["modified"], datetime)

    def test_metadata_unknown_mime(self, app, faker):
        content = str(faker.sentence())
        self.put_file("file.whatever", content)

        metadata = self.backend.metadata("file.whatever")
        assert metadata["mime"] in (
            "application/octet-stream",
            "text/plain",
            "binary/octet-stream",
        )

    def test_copy(self, faker):
        content = faker.sentence()
        self.put_file("file.test", content)
        target = "other/path/to/file.test2"

        self.backend.copy("file.test", target)

        assert self.file_exists("file.test")
        assert self.file_exists(target)
        self.assert_text_equal(target, content)

    def test_move(self, faker):
        content = faker.sentence()
        self.put_file("file.test", content)
        target = "other/path/to/file.test2"

        self.backend.move("file.test", target)

        assert not self.file_exists("file.test")
        assert self.file_exists(target)
        self.assert_text_equal(target, content)
