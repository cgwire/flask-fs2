from flask import url_for

import flask_fs as fs


def test_get_file(app, mock_backend):
    storage = fs.Storage("test")
    backend = mock_backend.return_value
    backend.serve.return_value = "content".encode("utf-8")

    app.configure(storage)

    file_url = url_for("fs.get_file", fs="test", filename="test.txt")

    response = app.test_client().get(file_url)
    assert response.status_code == 200
    assert response.data == "content".encode("utf-8")


def test_get_file_not_found(app, mock_backend):
    storage = fs.Storage("test")
    backend = mock_backend.return_value
    backend.exists.return_value = False

    app.configure(storage)

    file_url = url_for("fs.get_file", fs="test", filename="test.txt")

    response = app.test_client().get(file_url)
    assert response.status_code == 404


def test_get_file_no_storage(app):
    app.configure()

    file_url = url_for("fs.get_file", fs="fake", filename="test.txt")

    response = app.test_client().get(file_url)
    assert response.status_code == 404


def test_get_file_from_the_local_backend(app, tmp_path):
    storage = fs.Storage("test")
    app.configure(storage, FS_ROOT=str(tmp_path))
    storage.write("some/test.txt", b"content")

    file_url = url_for("fs.get_file", fs="test", filename="some/test.txt")

    response = app.test_client().get(file_url)
    assert response.status_code == 200
    assert response.data == b"content"


def test_get_file_refuses_a_path_outside_of_the_storage(app, tmp_path):
    storage = fs.Storage("test")
    app.configure(storage, FS_ROOT=str(tmp_path))
    storage.write("test.txt", b"content")
    (tmp_path / "secret.txt").write_bytes(b"secret")
    assert storage.exists("../secret.txt")

    response = app.test_client().get("/test/../secret.txt")
    assert response.status_code == 404
    assert b"secret" not in response.data
