import base64
import io
import os
import tempfile
import time

import pytest
from cryptography.fernet import InvalidToken

from flask_fs.crypto import AES256FileEncryptor

NOW = 1_800_000_000


@pytest.fixture
def encryptor():
    key = AES256FileEncryptor.generate_key()
    return AES256FileEncryptor(key)


@pytest.fixture
def plaintext_file():
    with tempfile.NamedTemporaryFile(delete=False) as file:
        file.write(b"Hello, World!")
        file.close()
        yield file.name
        os.unlink(file.name)


@pytest.fixture
def encrypted_file(encryptor, plaintext_file):
    with tempfile.NamedTemporaryFile(delete=False) as file:
        encryptor.encrypt_file(plaintext_file, file.name)
        file.close()
        yield file.name
        os.unlink(file.name)


@pytest.mark.parametrize(
    "key",
    [
        "not base64",
        base64.urlsafe_b64encode(b"x" * 16),
    ],
)
def test_invalid_key(key):
    with pytest.raises(ValueError):
        AES256FileEncryptor(key)


def test_encrypt_content(encryptor):
    content = b"Hello, World!"
    encrypted_content = encryptor.encrypt_content(content)
    assert content not in encrypted_content
    assert encryptor.decrypt_entire_file(encrypted_content) == content


def test_encrypt_file(encryptor, plaintext_file, tmp_path):
    encrypted_file_path = encryptor.encrypt_file(
        plaintext_file, str(tmp_path / "encrypted.bin")
    )
    with open(encrypted_file_path, "rb") as file:
        encrypted_content = file.read()
    assert b"Hello, World!" not in encrypted_content
    assert encryptor.decrypt_entire_file(encrypted_content) == b"Hello, World!"


def test_encrypt_file_to_a_temporary_file(encryptor, plaintext_file):
    encrypted_file_path = encryptor.encrypt_file(plaintext_file)
    try:
        with open(encrypted_file_path, "rb") as file:
            content = encryptor.decrypt_entire_file(file.read())
    finally:
        os.unlink(encrypted_file_path)
    assert content == b"Hello, World!"


def test_encrypt_file_refuses_a_missing_file(encryptor, tmp_path):
    with pytest.raises(TypeError):
        encryptor.encrypt_file(str(tmp_path / "missing.txt"))


def test_encrypt_file_keeps_the_stream_of_the_caller_open(encryptor, tmp_path):
    stream = io.BytesIO(b"Hello, World!")

    encrypted = encryptor.encrypt_file(stream, str(tmp_path / "encrypted"))

    assert not stream.closed
    with open(encrypted, "rb") as file:
        assert encryptor.decrypt_entire_file(file.read()) == b"Hello, World!"


def test_decrypt_file(encryptor, encrypted_file, tmp_path):
    decrypted_file_path = encryptor.decrypt_file(
        encrypted_file, str(tmp_path / "decrypted.txt")
    )
    assert os.path.exists(decrypted_file_path)
    assert os.path.getsize(decrypted_file_path) > 0

    with open(decrypted_file_path, "rb") as file:
        decrypted_content = file.read()

    assert decrypted_content == b"Hello, World!"


def test_decrypt_entire_file(encryptor, encrypted_file):
    with open(encrypted_file, "rb") as file:
        encrypted_content = file.read()

    decrypted_content = encryptor.decrypt_entire_file(encrypted_content)
    assert decrypted_content == b"Hello, World!"


def test_decrypt_file_invalid_token(encryptor, plaintext_file, tmp_path):
    encrypted_file_path = encryptor.encrypt_file(
        plaintext_file, str(tmp_path / "encrypted.bin")
    )

    with open(encrypted_file_path, "r+b") as file:
        file.seek(10)
        byte = file.read(1)[0]
        file.seek(10)
        # Flip one bit of the IV. A fixed value sometimes changes nothing.
        file.write(bytes([byte ^ 1]))

    with pytest.raises(InvalidToken):
        encryptor.decrypt_file(
            encrypted_file_path, str(tmp_path / "decrypted.txt")
        )


def test_already_encrypted_file():
    key = b"jHEyo0GjTZDCUEnCkMcaF-LIxmnOix8b3JH633I7dls="
    encryptor = AES256FileEncryptor(key)

    with open(
        os.path.join(os.path.dirname(__file__), "test.encrypted"), "rb"
    ) as encrypted_file:
        encrypted_content = encrypted_file.read()

    assert b"It's an encrypted file." == encryptor.decrypt_entire_file(
        encrypted_content
    )


@pytest.mark.parametrize(
    "content", ["Hello, World!", bytearray(b"Hello, World!")]
)
def test_encrypt_content_refuses_anything_but_bytes(encryptor, content):
    with pytest.raises(TypeError, match="^data must be bytes$"):
        encryptor.encrypt_content(content)


def encrypt_at(encryptor, monkeypatch, timestamp):
    monkeypatch.setattr(time, "time", lambda: timestamp)
    return encryptor.encrypt_content(b"Hello, World!")


def decrypt_at(encryptor, monkeypatch, timestamp, content):
    monkeypatch.setattr(time, "time", lambda: timestamp)
    return encryptor.decrypt_entire_file(content, ttl=3600)


def test_decrypt_accepts_a_clock_skew_up_to_60_seconds(encryptor, monkeypatch):
    content = encrypt_at(encryptor, monkeypatch, NOW + 60)
    decrypted = decrypt_at(encryptor, monkeypatch, NOW, content)
    assert decrypted == b"Hello, World!"


def test_decrypt_refuses_a_clock_skew_over_60_seconds(encryptor, monkeypatch):
    content = encrypt_at(encryptor, monkeypatch, NOW + 61)
    with pytest.raises(InvalidToken):
        decrypt_at(encryptor, monkeypatch, NOW, content)


def test_decrypt_accepts_a_token_as_old_as_the_ttl(encryptor, monkeypatch):
    content = encrypt_at(encryptor, monkeypatch, NOW - 3600)
    decrypted = decrypt_at(encryptor, monkeypatch, NOW, content)
    assert decrypted == b"Hello, World!"


def test_decrypt_refuses_a_token_older_than_the_ttl(encryptor, monkeypatch):
    content = encrypt_at(encryptor, monkeypatch, NOW - 3601)
    with pytest.raises(InvalidToken):
        decrypt_at(encryptor, monkeypatch, NOW, content)


def test_decrypt_ignores_the_age_of_a_token_without_ttl(
    encryptor, monkeypatch
):
    content = encrypt_at(encryptor, monkeypatch, NOW - 10**8)
    monkeypatch.setattr(time, "time", lambda: NOW)
    assert encryptor.decrypt_entire_file(content) == b"Hello, World!"


def tampered(token, index):
    token = bytearray(token)
    token[index] ^= 1
    return bytes(token)


@pytest.mark.parametrize(
    "damage",
    [
        lambda token: tampered(token, 0),  # version byte
        lambda token: tampered(token, 30),  # ciphertext
        lambda token: tampered(token, -1),  # HMAC
        lambda token: token[:20],  # no full header
        lambda token: token[:40],  # no full HMAC
        lambda token: token[:-16],  # ciphertext cut on a block
        lambda token: b"",
    ],
)
def test_decrypt_refuses_a_damaged_token(encryptor, damage):
    token = damage(encryptor.encrypt_content(b"Hello, World!"))
    with pytest.raises(InvalidToken):
        encryptor.decrypt_entire_file(token)


def test_decrypt_when_the_header_spans_two_chunks(encryptor):
    content = b"Hello, World!"
    token = encryptor.encrypt_content(content)
    chunks = iter([token[:10], token[10:]])

    assert b"".join(encryptor.decrypt_file_from_generator(chunks)) == content


def test_decrypt_when_the_hmac_spans_two_chunks(encryptor):
    content = b"x" * 1000
    token = encryptor.encrypt_content(content)
    # The last chunk holds 10 bytes: the HMAC starts in the chunk before.
    chunk_size = len(token) - 10
    chunks = iter([token[:chunk_size], token[chunk_size:]])

    assert b"".join(encryptor.decrypt_file_from_generator(chunks)) == content
