import hashlib
import logging
import os
import shutil
from datetime import datetime

from flask import current_app, send_from_directory
from werkzeug.datastructures import FileStorage
from werkzeug.utils import cached_property

from flask_fs import files

from . import BaseBackend

log = logging.getLogger(__name__)


CHUNK_SIZE = 2**16


def sha1(file):
    hasher = hashlib.sha1()
    blk_size_to_read = hasher.block_size * CHUNK_SIZE
    while read_data := file.read(blk_size_to_read):
        hasher.update(read_data)
    return hasher.hexdigest()


class LocalBackend(BaseBackend):
    """
    A backend that stores the files in the local file system.

    It uses this setting:

    - `root`: The root directory of the files. It is optional. The default
      value is the directory with the name of the storage in
      `FS_LOCAL_ROOT`, or in `FS_ROOT` if `FS_LOCAL_ROOT` is absent.
    """

    @cached_property
    def root(self):
        return self.config.get("root") or os.path.join(
            self.default_root, self.name
        )

    @cached_property
    def default_root(self):
        with current_app.app_context():
            default_root = current_app.config.get("FS_ROOT")
            return current_app.config.get("FS_LOCAL_ROOT", default_root)

    def exists(self, filename):
        dest = self.path(filename)
        return os.path.exists(dest)

    def ensure_path(self, filename):
        os.makedirs(os.path.dirname(self.path(filename)), exist_ok=True)

    def open(self, filename, mode="r", encoding="utf8"):
        dest = self.path(filename)
        if "w" in mode:
            self.ensure_path(filename)
        kwargs = {}
        if "b" not in mode:
            kwargs["encoding"] = encoding
        return open(dest, mode, **kwargs)

    def read(self, filename):
        with self.open(filename, "rb") as f:
            return f.read()

    def read_chunks(self, filename, chunk_size=1024 * 1024):
        # Open the file one time at the call: a missing file fails here, and
        # not at the first chunk. Close it immediately: a caller that does
        # not read the chunks leaves no open file.
        self.open(filename, "rb").close()

        def chunks():
            with self.open(filename, "rb") as file:
                while data := file.read(chunk_size):
                    yield data

        return chunks()

    def write(self, filename, content):
        self.ensure_path(filename)
        with self.open(filename, "wb") as f:
            if hasattr(content, "read"):
                shutil.copyfileobj(content, f)
                return f.tell()
            else:
                return f.write(self.as_binary(content))

    def delete(self, filename):
        """
        Delete the given file. If the filename is a directory, delete the
        directory and all its content.
        """
        dest = self.path(filename)
        if os.path.isdir(dest):
            shutil.rmtree(dest, ignore_errors=True)
        else:
            os.remove(dest)

    def save(self, file_or_wfs, filename):
        self.ensure_path(filename)
        dest = self.path(filename)

        if isinstance(file_or_wfs, FileStorage):
            file_or_wfs.save(dest)
        else:
            with open(dest, "wb") as out:
                shutil.copyfileobj(file_or_wfs, out)
        return filename

    def copy(self, filename, target):
        src = self.path(filename)
        dest = self.path(target)
        self.ensure_path(target)
        shutil.copy2(src, dest)

    def move(self, filename, target):
        src = self.path(filename)
        dest = self.path(target)
        self.ensure_path(target)
        shutil.move(src, dest)

    def list_files(self):
        for dirpath, dirnames, filenames in os.walk(self.root):
            prefix = os.path.relpath(dirpath, self.root)
            for f in filenames:
                yield os.path.join(prefix, f) if prefix != "." else f

    def path(self, filename):
        """
        Return the full path of the given file: the root followed by the
        filename.
        """
        return os.path.join(self.root, filename)

    def serve(self, filename):
        """
        Return the response that sends the given file from the root directory.
        """
        return send_from_directory(self.root, filename)

    def get_metadata(self, filename):
        """
        Return the SHA-1 checksum, the size, the MIME type and the modification
        date of the given file.
        """
        dest = self.path(filename)
        with open(dest, "rb", buffering=0) as f:
            checksum = "sha1:{0}".format(sha1(f))
        return {
            "checksum": checksum,
            "size": os.path.getsize(dest),
            "mime": files.mime(filename),
            "modified": datetime.fromtimestamp(os.path.getmtime(dest)),
        }
