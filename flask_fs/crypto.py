import base64
import binascii
import contextlib
import io
import os
import tempfile
import time
import typing
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.fernet import InvalidToken
from cryptography.hazmat.primitives import hashes, padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.hmac import HMAC

# The clock skew that Fernet accepts, in seconds. cryptography 51 removed its
# private constant, thus the value is here.
_MAX_CLOCK_SKEW = 60


class AES256FileEncryptor:
    """
    Encrypt and decrypt files chunk by chunk.

    A token has the layout of a Fernet token, but in raw bytes: it is not
    base64-encoded. It contains, in this order:

    - the version byte 0x80
    - a timestamp of 8 bytes
    - an IV of 16 bytes
    - the ciphertext
    - an HMAC of 32 bytes

    The key is 32 bytes, in url-safe base64. The first 16 bytes sign the
    token with HMAC-SHA256. The last 16 bytes encrypt it with AES-CBC. Thus
    the cipher is AES-128, not AES-256 as the class name says.
    """

    def __init__(
        self,
        key: typing.Union[bytes, str],
    ) -> None:
        try:
            key = base64.urlsafe_b64decode(key)
        except binascii.Error as exc:
            raise ValueError(
                "Fernet key must be 32 url-safe base64-encoded bytes."
            ) from exc
        if len(key) != 32:
            raise ValueError(
                "Fernet key must be 32 url-safe base64-encoded bytes."
            )

        self._signing_key = key[:16]
        self._encryption_key = key[16:]

    @classmethod
    def generate_key(cls) -> bytes:
        """
        Return a new random key, in url-safe base64.
        """
        return base64.urlsafe_b64encode(os.urandom(32))

    def encrypt_content(
        self,
        content: bytes,
    ) -> bytes:
        """
        Encrypt the given bytes in memory and return the token.

        :raises TypeError: If the content is not bytes.
        """
        if not isinstance(content, bytes):
            raise TypeError("data must be bytes")

        current_time = int(time.time())
        iv = os.urandom(16)
        padder = padding.PKCS7(algorithms.AES.block_size).padder()
        padded_data = padder.update(content) + padder.finalize()
        encryptor = Cipher(
            algorithms.AES(self._encryption_key),
            modes.CBC(iv),
        ).encryptor()
        ciphertext = encryptor.update(padded_data) + encryptor.finalize()

        basic_parts = (
            b"\x80"
            + current_time.to_bytes(length=8, byteorder="big")
            + iv
            + ciphertext
        )

        h = HMAC(self._signing_key, hashes.SHA256())
        h.update(basic_parts)
        hmac = h.finalize()
        return basic_parts + hmac

    def encrypt_file(
        self,
        src_content: typing.Union[Path, str, io.TextIOBase],
        dest_file_path: typing.Union[Path, str] = None,
        chunk_size: int = 1024 * algorithms.AES.block_size,
    ) -> typing.Union[Path, str]:
        """
        Encrypt a binary stream or a file into a file, chunk by chunk, and
        return the path of the encrypted file.

        The method reads a stream to its end and does not close it. If
        `dest_file_path` is None, the method writes to a new temporary file.
        The caller must delete this file.

        :raises TypeError: If the source is not a stream and not the path of an
            existing file.
        """
        if hasattr(src_content, "read"):
            # The stream belongs to the caller: do not close it.
            src_stream = contextlib.nullcontext(src_content)
        elif os.path.isfile(src_content):
            src_stream = open(src_content, "rb")
        else:
            raise TypeError(
                "src_content must be a file stream or a pathlike object."
            )

        if dest_file_path is not None:
            dest_stream = open(dest_file_path, "wb")
        else:
            dest_stream = tempfile.NamedTemporaryFile(delete=False)
            dest_file_path = dest_stream.name

        current_time = int(time.time())
        iv = os.urandom(16)
        padder = padding.PKCS7(algorithms.AES.block_size).padder()
        encryptor = Cipher(
            algorithms.AES(self._encryption_key), modes.CBC(iv)
        ).encryptor()
        h = HMAC(self._signing_key, hashes.SHA256())

        with src_stream as src_file, dest_stream as dest_file:
            basic_parts = (
                b"\x80"
                + int(current_time).to_bytes(length=8, byteorder="big")
                + iv
            )
            h.update(basic_parts)
            dest_file.write(basic_parts)

            while chunk := src_file.read(chunk_size):
                padded_data = padder.update(chunk)
                ciphertext = encryptor.update(padded_data)
                h.update(ciphertext)
                dest_file.write(ciphertext)

            last_chunk = (
                encryptor.update(padder.finalize()) + encryptor.finalize()
            )
            h.update(last_chunk)
            hmac = h.finalize()
            dest_file.write(last_chunk + hmac)

        return dest_file_path

    def decrypt_file(
        self,
        src_file_path: typing.Union[Path, str],
        dest_file_path: typing.Union[Path, str],
        ttl: typing.Optional[int] = None,
        chunk_size: int = 1024 * algorithms.AES.block_size,
    ) -> typing.Union[Path, str]:
        """
        Decrypt the file at `src_file_path` into the file at `dest_file_path`
        and return `dest_file_path`.

        :raises InvalidToken: If the file is not a valid token. With `ttl`,
            also if the token is older than `ttl` seconds.
        """

        def create_generator() -> typing.Generator:
            with open(src_file_path, "rb") as src_file:
                while data := src_file.read(chunk_size):
                    yield data

        with open(dest_file_path, "wb") as dest_file:
            for chunk in self.decrypt_file_from_generator(
                create_generator(), ttl
            ):
                dest_file.write(chunk)

        return dest_file_path

    def decrypt_file_from_generator(
        self,
        file_generator: typing.Generator,
        ttl: typing.Optional[int] = None,
    ) -> typing.Generator[bytes, None, None]:
        """
        Decrypt a token that comes in chunks. Yield the plain content in
        chunks.

        Warning: do not trust the chunks until the iteration ends without an
        error. The method examines the HMAC after the last chunk only.

        :raises InvalidToken: If the token is not valid. With `ttl`, also if
            the token is older than `ttl` seconds.
        """
        h = HMAC(self._signing_key, hashes.SHA256())

        # The 25-byte header can span several chunks.
        file_generator = iter(file_generator)
        chunk = b""
        for data in file_generator:
            chunk += data
            if len(chunk) >= 25:
                break

        if len(chunk) < 25 or chunk[0] != 0x80:
            raise InvalidToken

        header, chunk = chunk[:25], chunk[25:]
        h.update(header)

        timestamp = int.from_bytes(header[1:9], byteorder="big")

        if ttl is not None:
            current_time = int(time.time())
            if timestamp + ttl < current_time:
                raise InvalidToken

            if current_time + _MAX_CLOCK_SKEW < timestamp:
                raise InvalidToken

        iv = header[9:25]
        decryptor = Cipher(
            algorithms.AES(self._encryption_key), modes.CBC(iv)
        ).decryptor()
        unpadder = padding.PKCS7(algorithms.AES.block_size).unpadder()

        def decrypt(data):
            h.update(data)
            try:
                return unpadder.update(decryptor.update(data))
            except ValueError:
                raise InvalidToken

        # Do not decrypt the last 32 bytes yet: the HMAC can span two chunks.
        pending = chunk
        for chunk in file_generator:
            pending += chunk
            if len(pending) > 32:
                decrypted_data = decrypt(pending[:-32])
                pending = pending[-32:]
                if decrypted_data:
                    yield decrypted_data

        if len(pending) < 32:
            raise InvalidToken
        hmac = pending[-32:]
        decrypted_data = decrypt(pending[:-32])
        if decrypted_data:
            yield decrypted_data

        try:
            decrypted_data = (
                unpadder.update(decryptor.finalize()) + unpadder.finalize()
            )
        except ValueError:
            raise InvalidToken

        try:
            h.verify(hmac)
        except InvalidSignature:
            raise InvalidToken

        yield decrypted_data

    def decrypt_entire_file(
        self, file_data: bytes, ttl: typing.Optional[int] = None
    ):
        """
        Decrypt a token that is in memory and return the plain bytes.
        """
        return b"".join(
            self.decrypt_file_from_generator(iter([file_data]), ttl)
        )
