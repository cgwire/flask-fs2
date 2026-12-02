import io

import pytest
from flask import url_for

import flask_fs as fs

ENCRYPTION_KEY = "jHEyo0GjTZDCUEnCkMcaF-LIxmnOix8b3JH633I7dls="


def test_by_name(app, mock_backend):
    storage = fs.Storage("test_storage")
    app.configure(storage)

    assert fs.by_name("test_storage") == storage


def test_exists(app, mock_backend):
    storage = fs.Storage("test")
    app.configure(storage)

    backend = mock_backend.return_value

    backend.exists.return_value = True
    assert storage.exists("file.test")
    backend.exists.assert_called_with("file.test")

    backend.exists.return_value = False
    assert not storage.exists("other.test")


def test_in_operator(app, mock_backend):
    storage = fs.Storage("test")
    app.configure(storage)

    backend = mock_backend.return_value

    backend.exists.return_value = True
    assert "file.test" in storage
    backend.exists.assert_called_with("file.test")

    backend.exists.return_value = False
    assert "other.test" not in storage


def test_open(app, mock_backend):
    storage = fs.Storage("test")
    app.configure(storage)

    backend = mock_backend.return_value
    backend.open.return_value = io.StringIO("content")

    with storage.open("file.test") as f:
        assert f.read() == "content"

    backend.open.assert_called_with("file.test", "r")


def test_open_write_new_file(app, mock_backend):
    storage = fs.Storage("test")
    app.configure(storage)

    backend = mock_backend.return_value
    backend.open.return_value = io.StringIO("content")

    with storage.open("file.test", "w") as f:
        f.write("test")

    backend.open.assert_called_with("file.test", "w")


def test_open_read_not_found(app, mock_backend):
    storage = fs.Storage("test")
    app.configure(storage)

    backend = mock_backend.return_value
    backend.exists.return_value = False

    with pytest.raises(fs.FileNotFound):
        with storage.open("file.test"):
            pass


def test_read(app, mock_backend):
    storage = fs.Storage("test")
    app.configure(storage)

    backend = mock_backend.return_value
    backend.read.return_value = "content"

    assert storage.read("file.test") == "content"
    # One request to the backend: no check of the file before the read.
    backend.exists.assert_not_called()


def test_read_encrypted(app, mock_encrypted_backend):
    storage = fs.Storage("test")
    app.configure(storage)

    backend = mock_encrypted_backend.return_value
    backend.read.return_value = (
        b"\x80\x00\x00\x00\x00d}\xe9O\xa0x\x19\xd4\xbf\xc8\xec\x86\x05\x80\x8e"
        b"\\\xd2\x0e\xa5-\x1f\xf3\xb9\xf5\xa7Nv\\\xca\x9e\xef\xf2\x03\x0eQ\xf8"
        b"\t>\x99\xf0\r\xba\x12\xc1\xd3x\xcd\xd8\xfe\x81b*"
        b" u0\xbd;\x05+\x8c\xb3\x01\x97\xfc\x82\x8a\xd5\xeb\xad1\xe7Z\xc8n"
        b" \xe5\xe3\x1f\xfd\xbb\x1b\xd3\xa4\xd3"
    )

    assert storage.read("file.test") == b"It's an encrypted file."


def test_read_chunks(app, mock_backend):
    storage = fs.Storage("test")
    app.configure(storage)

    backend = mock_backend.return_value
    backend.read_chunks.return_value = ["c", "o", "n", "t", "e", "n", "t"]
    data = ""
    for chunk in storage.read_chunks("file.test"):
        data += chunk
    assert data == "content"
    backend.exists.assert_not_called()


def test_read_chunks_encrypted(app, mock_encrypted_backend):
    storage = fs.Storage("test")
    app.configure(storage)

    backend = mock_encrypted_backend.return_value
    backend.read_chunks.return_value = iter(
        [
            (
                b"\x80\x00\x00\x00\x00d}\xe9O\xa0x\x19\xd4\xbf\xc8\xec\x86\x05"
                b"\x80\x8e\\\xd2\x0e\xa5-\x1f\xf3\xb9\xf5\xa7Nv\\\xca\x9e"
            ),
            (
                b"\xef\xf2\x03\x0eQ\xf8\t>\x99\xf0\r\xba\x12\xc1\xd3x\xcd\xd8\xfe\x81b*"
                b" u0\xbd;\x05+\x8c\xb3\x01\x97\xfc\x82\x8a\xd5\xeb\xad1\xe7Z\xc8n"
                b" \xe5\xe3\x1f\xfd\xbb\x1b\xd3\xa4\xd3"
            ),
        ]
    )
    data = b""
    for chunk in storage.read_chunks("file.test"):
        data += chunk
    assert data == b"It's an encrypted file."


def test_read_not_found(app, mock_backend):
    storage = fs.Storage("test")
    app.configure(storage)

    backend = mock_backend.return_value
    backend.read.side_effect = OSError("no such file")
    backend.is_missing.return_value = True

    with pytest.raises(fs.FileNotFound):
        storage.read("file.test")


def test_read_keeps_the_error_of_the_backend_when_the_file_exists(
    app, mock_backend
):
    storage = fs.Storage("test")
    app.configure(storage)

    backend = mock_backend.return_value
    backend.read.side_effect = OSError("connection reset")
    backend.is_missing.return_value = False

    with pytest.raises(OSError):
        storage.read("file.test")

    backend.is_missing.assert_called_with(
        "file.test", backend.read.side_effect
    )


def test_read_chunks_not_found(app, mock_backend):
    storage = fs.Storage("test")
    app.configure(storage)

    backend = mock_backend.return_value
    backend.read_chunks.side_effect = OSError("no such file")
    backend.is_missing.return_value = True

    with pytest.raises(fs.FileNotFound):
        storage.read_chunks("file.test")


def test_write(app, mock_backend):
    storage = fs.Storage("test")
    app.configure(storage)

    backend = mock_backend.return_value
    backend.exists.return_value = False

    storage.write("file.test", "content")
    backend.exists.assert_called_with("file.test")
    backend.write.assert_called_with("file.test", "content")


def test_write_encrypted(app, mock_encrypted_backend):
    storage = fs.Storage("test")
    app.configure(storage)

    backend = mock_encrypted_backend.return_value
    backend.exists.return_value = False

    storage.write("file.test", b"It's an encrypted file.")
    backend.exists.assert_called_with("file.test")
    args = backend.write.call_args.args
    assert args[0] == "file.test"
    assert (
        storage.backend.encryptor.decrypt_entire_file(args[1])
        == b"It's an encrypted file."
    )


def test_write_encrypted_text(app, mock_encrypted_backend):
    storage = fs.Storage("test")
    app.configure(storage)

    backend = mock_encrypted_backend.return_value
    backend.exists.return_value = False

    storage.write("file.test", "It's an encrypted file.")
    args = backend.write.call_args.args
    assert (
        storage.backend.encryptor.decrypt_entire_file(args[1])
        == b"It's an encrypted file."
    )


def test_write_encrypted_bytes_that_look_like_a_path(
    app, mock_encrypted_backend, tmp_path
):
    storage = fs.Storage("test")
    app.configure(storage)

    backend = mock_encrypted_backend.return_value
    backend.exists.return_value = False
    path = tmp_path / "other.file"
    path.write_bytes(b"Other file.")

    storage.write("file.test", bytes(path))
    args = backend.write.call_args.args
    assert storage.backend.encryptor.decrypt_entire_file(args[1]) == bytes(
        path
    )


def test_write_file_exists(app, mock_backend):
    storage = fs.Storage("test")
    app.configure(storage)

    backend = mock_backend.return_value
    backend.exists.return_value = True

    with pytest.raises(fs.FileExists):
        storage.write("file.test", "content")


def test_write_overwrite(app, mock_backend):
    storage = fs.Storage("test")
    app.configure(storage)

    backend = mock_backend.return_value

    storage.write("file.test", "content", overwrite=True)

    backend.write.assert_called_with("file.test", "content")


def test_write_overwritable(app, mock_backend):
    storage = fs.Storage("test", overwrite=True)
    app.configure(storage)

    backend = mock_backend.return_value

    storage.write("file.test", "content")

    backend.write.assert_called_with("file.test", "content")


def test_save_file_exists(app, mock_backend, utils, faker):
    storage = fs.Storage("test")
    app.configure(storage)

    f = utils.file(faker.binary())

    backend = mock_backend.return_value
    backend.exists.return_value = True

    with pytest.raises(fs.FileExists):
        storage.save(f, "test.png")


def test_save_overwrite(app, mock_backend, utils, faker):
    storage = fs.Storage("test")
    app.configure(storage)

    f = utils.file(faker.binary())

    backend = mock_backend.return_value
    backend.exists.return_value = True

    filename = storage.save(f, "test.png", overwrite=True)

    assert filename == "test.png"
    backend.save.assert_called_with(f, "test.png")


def test_save_from_file(app, mock_backend, utils, faker):
    storage = fs.Storage("test")
    f = utils.file(faker.binary())

    app.configure(storage)

    backend = mock_backend.return_value
    backend.exists.return_value = False

    filename = storage.save(f, "test.png")

    assert filename == "test.png"
    backend.save.assert_called_with(f, "test.png")


def test_save_from_file_storage(app, mock_backend, utils):
    storage = fs.Storage("test")
    content = "test"
    wfs = utils.filestorage("test.txt", content)

    app.configure(storage)

    backend = mock_backend.return_value
    backend.exists.return_value = False

    filename = storage.save(wfs)

    assert filename == "test.txt"
    backend.save.assert_called_with(wfs, "test.txt")


def test_save_encrypted(app, utils, tmp_path):
    storage = fs.Storage("test")
    wfs = utils.filestorage("test.txt", "It's an encrypted file.")

    app.configure(
        storage,
        FS_ROOT=str(tmp_path),
        TEST_FS_AES256_ENCRYPTED=True,
        TEST_FS_AES256_KEY=ENCRYPTION_KEY,
    )

    assert storage.save(wfs) == "test.txt"

    assert storage.read("test.txt") == b"It's an encrypted file."
    stored = (tmp_path / "test" / "test.txt").read_bytes()
    assert b"encrypted file" not in stored


def test_write_encrypted_file_storage(app, utils, tmp_path):
    storage = fs.Storage("test")
    wfs = utils.filestorage("test.txt", "It's an encrypted file.")

    app.configure(
        storage,
        FS_ROOT=str(tmp_path),
        TEST_FS_AES256_ENCRYPTED=True,
        TEST_FS_AES256_KEY=ENCRYPTION_KEY,
    )

    storage.write("test.txt", wfs)

    assert storage.read("test.txt") == b"It's an encrypted file."


@pytest.mark.parametrize("filename", [None, "other.exe"])
def test_save_unauthorized_file_type(app, mock_backend, utils, filename):
    storage = fs.Storage("test")
    wfs = utils.filestorage("test.exe", "content")

    app.configure(storage)

    backend = mock_backend.return_value
    backend.exists.return_value = False

    with pytest.raises(fs.UnauthorizedFileType):
        storage.save(wfs, filename)

    backend.save.assert_not_called()


def test_save_without_filename(app, mock_backend, utils):
    storage = fs.Storage("test")
    app.configure(storage)

    with pytest.raises(ValueError):
        storage.save(utils.file("content"))

    mock_backend.return_value.save.assert_not_called()


def test_save_with_filename(app, mock_backend, utils):
    storage = fs.Storage("test")
    content = "test"
    wfs = utils.filestorage("test.txt", content)

    app.configure(storage)

    backend = mock_backend.return_value
    backend.exists.return_value = False

    filename = storage.save(wfs, "other.gif")

    assert filename == "other.gif"
    backend.save.assert_called_with(wfs, "other.gif")


def test_save_with_prefix(app, mock_backend, utils):
    storage = fs.Storage("test")
    content = "test"
    wfs = utils.filestorage("test.txt", content)

    app.configure(storage)

    backend = mock_backend.return_value
    backend.exists.return_value = False

    filename = storage.save(wfs, prefix="prefix")

    assert filename == "prefix/test.txt"
    backend.save.assert_called_with(wfs, "prefix/test.txt")


def test_save_with_callable_prefix(app, mock_backend, utils):
    storage = fs.Storage("test")
    content = "test"
    wfs = utils.filestorage("test.txt", content)

    app.configure(storage)

    backend = mock_backend.return_value
    backend.exists.return_value = False

    filename = storage.save(wfs, prefix=lambda: "prefix")

    assert filename == "prefix/test.txt"
    backend.save.assert_called_with(wfs, "prefix/test.txt")


def test_save_with_upload_to(app, mock_backend, utils):
    storage = fs.Storage("test", upload_to="upload_to")
    content = "test"
    wfs = utils.filestorage("test.txt", content)

    app.configure(storage)

    backend = mock_backend.return_value
    backend.exists.return_value = False

    filename = storage.save(wfs)

    assert filename == "upload_to/test.txt"
    backend.save.assert_called_with(wfs, "upload_to/test.txt")


def test_save_with_callable_upload_to(app, mock_backend, utils):
    storage = fs.Storage("test", upload_to=lambda: "upload_to")
    content = "test"
    wfs = utils.filestorage("test.txt", content)

    app.configure(storage)

    backend = mock_backend.return_value
    backend.exists.return_value = False

    filename = storage.save(wfs)

    assert filename == "upload_to/test.txt"
    backend.save.assert_called_with(wfs, "upload_to/test.txt")


def test_save_with_upload_to_and_prefix(app, mock_backend, utils):
    storage = fs.Storage("test", upload_to="upload_to")
    content = "test"
    wfs = utils.filestorage("test.txt", content)

    app.configure(storage)

    backend = mock_backend.return_value
    backend.exists.return_value = False

    filename = storage.save(wfs, prefix="prefix")

    assert filename == "upload_to/prefix/test.txt"
    backend.save.assert_called_with(wfs, "upload_to/prefix/test.txt")


def test_delete(app, mock_backend):
    storage = fs.Storage("test")

    app.configure(storage)

    backend = mock_backend.return_value

    storage.delete("test.txt")

    backend.delete.assert_called_with("test.txt")


def test_url(app):
    storage = fs.Storage("test")

    app.configure(storage)

    params = {"fs": storage.name, "filename": "test.txt"}
    expected_url = url_for("fs.get_file", **params)
    assert storage.url("test.txt") == expected_url

    params["_external"] = True
    expected_url = url_for("fs.get_file", **params)
    assert storage.url("test.txt", external=True) == expected_url


def test_url_of_a_storage_that_is_not_configured(app):
    storage = fs.Storage("test")

    app.configure()

    expected_url = url_for("fs.get_file", fs="test", filename="test.txt")
    assert storage.url("test.txt") == expected_url


def test_url_of_a_filename_with_a_leading_slash(app):
    storage = fs.Storage("test")

    app.configure(storage, TEST_FS_URL="http://somewhere.com/static")

    assert storage.url("/test.txt") == "http://somewhere.com/static/test.txt"


def test_url_from_config_without_scheme(app):
    storage = fs.Storage("test")

    app.configure(storage, TEST_FS_URL="somewhere.com/static")

    assert storage.url("test.txt") == "http://somewhere.com/static/test.txt"

    with app.test_request_context(
        environ_overrides={"wsgi.url_scheme": "http"}
    ):
        assert (
            storage.url("test.txt") == "http://somewhere.com/static/test.txt"
        )

    with app.test_request_context(
        environ_overrides={"wsgi.url_scheme": "https"}
    ):
        assert (
            storage.url("test.txt") == "https://somewhere.com/static/test.txt"
        )


def test_url_from_backend_config(app):
    storage = fs.Storage("test")

    app.configure(storage, FS_LOCAL_URL="http://somewhere.com/static/")

    assert (
        storage.url("test.txt") == "http://somewhere.com/static/test/test.txt"
    )


def test_url_from_config_with_scheme(app):
    http = fs.Storage("http")
    https = fs.Storage("https")

    app.configure(
        http,
        https,
        HTTP_FS_URL="http://somewhere.com/static",
        HTTPS_FS_URL="https://somewhere.com/static",
    )

    assert http.url("test.txt") == "http://somewhere.com/static/test.txt"
    assert https.url("test.txt") == "https://somewhere.com/static/test.txt"

    with app.test_request_context(
        environ_overrides={"wsgi.url_scheme": "http"}
    ):
        assert http.url("test.txt") == "http://somewhere.com/static/test.txt"
        assert https.url("test.txt") == "https://somewhere.com/static/test.txt"

    with app.test_request_context(
        environ_overrides={"wsgi.url_scheme": "https"}
    ):
        assert http.url("test.txt") == "http://somewhere.com/static/test.txt"
        assert https.url("test.txt") == "https://somewhere.com/static/test.txt"


def test_root(app, mock_backend):
    storage = fs.Storage("test")
    backend = mock_backend.return_value
    backend.root = "/root"

    app.configure(storage, SERVER_NAME="somewhere")

    assert storage.root == "/root"


def test_no_root(app, mock_backend):
    storage = fs.Storage("test")
    backend = mock_backend.return_value
    backend.root = None

    app.configure(storage, SERVER_NAME="somewhere")

    assert storage.root is None


def test_path(app, mock_backend):
    storage = fs.Storage("test")
    backend = mock_backend.return_value
    backend.root = "/root"

    app.configure(storage)
    assert storage.path("file.test") == "/root/file.test"


def test_path_not_supported(app, mock_backend):
    storage = fs.Storage("test")
    backend = mock_backend.return_value
    backend.root = None

    app.configure(storage)

    with pytest.raises(fs.OperationNotSupported):
        storage.path("file.test")


def test_list_files(app, mock_backend):
    storage = fs.Storage("test")
    backend = mock_backend.return_value
    backend.list_files.return_value = ["one.txt"]

    app.configure(storage)

    assert storage.list_files() == ["one.txt"]


def test_metadata(app, mock_backend):
    storage = fs.Storage("test")
    app.configure(storage)

    backend = mock_backend.return_value
    backend.metadata.return_value = {}

    url = url_for(
        "fs.get_file", filename="file.test", fs=storage.name, _external=True
    )

    metadata = storage.metadata("file.test")
    assert metadata["filename"] == "file.test"
    assert metadata["url"] == url
    backend.metadata.assert_called_with("file.test")


def test_copy(app, mock_backend):
    storage = fs.Storage("test")
    app.configure(storage)

    backend = mock_backend.return_value

    storage.copy("file.test", "other.test")

    backend.copy.assert_called_with("file.test", "other.test")
    backend.exists.assert_not_called()


def test_copy_not_found(app, mock_backend):
    storage = fs.Storage("test")
    app.configure(storage)

    backend = mock_backend.return_value
    backend.copy.side_effect = OSError("no such file")
    backend.is_missing.return_value = True

    with pytest.raises(fs.FileNotFound):
        storage.copy("file.test", "other.test")


def test_missing_file_on_a_real_backend(app, tmp_path):
    storage = fs.Storage("test")
    app.configure(storage, FS_ROOT=str(tmp_path))

    with pytest.raises(fs.FileNotFound):
        storage.read("missing.txt")
    with pytest.raises(fs.FileNotFound):
        storage.read_chunks("missing.txt")
    with pytest.raises(fs.FileNotFound):
        storage.copy("missing.txt", "other.txt")
