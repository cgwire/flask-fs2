import io

from flask_fs import files
from flask_fs.crypto import AES256FileEncryptor

__all__ = ["BaseBackend", "DEFAULT_BACKEND"]


DEFAULT_BACKEND = "local"


class BaseBackend(object):
    """
    The base class of the backends. Each backend overrides its methods.
    """

    root = None
    DEFAULT_MIME = "application/octet-stream"

    def __init__(self, name, config):
        self.name = name
        self.config = config

        if getattr(config, "aes256_encrypted", False):
            self.encryptor = AES256FileEncryptor(config.aes256_key)
        else:
            self.encryptor = None

    def exists(self, filename):
        """
        Return True if the given file exists in the storage.
        """
        raise NotImplementedError("Existance checking is not implemented")

    def is_missing(self, filename, error):
        """
        Return True if the given error of an operation on the given file
        comes from a file that does not exist.

        The default implementation asks the backend if the file exists.
        Override this method if the error itself gives the answer: then the
        storage makes no second request after a failure.
        """
        return not self.exists(filename)

    def open(self, filename, *args, **kwargs):
        """
        Open the given file and return a file-like object. The filename is
        relative to the root of the storage.
        """
        raise NotImplementedError("Open operation is not implemented")

    def read(self, filename):
        """
        Return the content of the given file.
        """
        raise NotImplementedError("Read operation is not implemented")

    def read_chunks(self, filename, chunk_size=1024 * 1024):
        """
        Return an iterator on the content of the given file, chunk by chunk.
        """
        raise NotImplementedError("Read chunks operation is not implemented")

    def write(self, filename, content):
        """
        Write the given content into the given file.
        """
        raise NotImplementedError("Write operation is not implemented")

    def delete(self, filename):
        """
        Delete the given file. If the filename is a directory, delete all the
        files in it.
        """
        raise NotImplementedError("Delete operation is not implemented")

    def copy(self, filename, target):
        """
        Copy the given file to a different filename in the same storage.
        """
        raise NotImplementedError("Copy operation is not implemented")

    def move(self, filename, target):
        """
        Move the given file to a different filename in the same storage.

        The default implementation copies the file, then deletes the source.
        Override this method if the backend has a better operation.
        """
        self.copy(filename, target)
        self.delete(filename)

    def save(self, file_or_wfs, filename, overwrite=False):
        """
        Save a file-like object or a `werkzeug.datastructures.FileStorage`
        with the given filename and return the filename.

        :param file_or_wfs: The file or the `FileStorage` to save.
        :param filename: The filename of the destination in the storage.
        :param overwrite: Not used. `Storage.save()` examines the overwrite.
        """
        stream = getattr(file_or_wfs, "stream", file_or_wfs)
        if (
            isinstance(stream, io.TextIOBase)
            or not hasattr(stream, "seek")
            or not getattr(stream, "seekable", lambda: True)()
        ):
            # Not all the backends can send this stream by parts.
            stream = file_or_wfs.read()
        # With a stream, the backend does not hold the full file in memory.
        self.write(filename, stream)
        return filename

    def metadata(self, filename):
        """
        Return all the available metadata of the given file. If the backend
        gives no MIME type, find one from the filename.
        """
        meta = self.get_metadata(filename)
        meta["mime"] = meta.get("mime") or files.mime(
            filename, self.DEFAULT_MIME
        )
        return meta

    def get_metadata(self, filename):
        """
        Return the metadata of the given file. Each backend implements this
        method.
        """
        raise NotImplementedError("Metadata operation is not implemented")

    def serve(self, filename):
        """
        Return the response that serves the given file.
        """
        raise NotImplementedError("serve operation is not implemented")

    def as_binary(self, content, encoding="utf8"):
        """
        Return the given content as bytes. If the content is a str, encode it
        with the given encoding.
        """
        if isinstance(content, str):
            return content.encode(encoding)
        else:
            return content
