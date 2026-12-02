import os
import sys
from importlib.metadata import entry_points

from flask import abort, current_app, request, url_for
from werkzeug.datastructures import FileStorage
from werkzeug.utils import cached_property, secure_filename

from .errors import (
    FileExists,
    FileNotFound,
    OperationNotSupported,
    UnauthorizedFileType,
)
from .files import DEFAULTS, extension, lower_extension

DEFAULT_CONFIG = {
    "allow": tuple(),
    "deny": tuple(),
}

CONF_PREFIX = "FS_"
PREFIX = "{0}_FS_"
BACKEND_PREFIX = "FS_{0}_"

# configure() does not copy these backend level keys into the
# configuration of the storage.
BACKEND_EXCLUDED_CONFIG = ("BACKEND", "URL", "ROOT")

# The backends are the entry points of the fs.backend group.
if sys.version_info >= (3, 10):
    backends_eps = entry_points().select(group="fs.backend")
else:
    backends_eps = entry_points().get("fs.backend", [])
BACKENDS = {ep.name: ep for ep in backends_eps}


class Config(dict):
    """
    The configuration of one :class:`Storage`: a dict that also gives its
    keys as attributes.
    """

    def __getattr__(self, name):
        if name in self:
            return self[name]
        else:
            raise AttributeError("Unknown attribute: " + name)

    def __setattr__(self, name, value):
        self[name] = value

    def __delattr__(self, name):
        if name in self:
            del self[name]
        else:
            raise AttributeError("Unknown attribute: " + name)


class Storage(object):
    """
    A set of files in one backend. Each storage is independent of the others.

    `configure()` keeps the configuration and the backend on the storage. If
    two applications configure the same storage, the last configuration
    replaces the first one. Only the `FS_URL`, `FS_{BACKEND_NAME}_URL` and
    local root settings come from `flask.current_app`.

    :param str name:
        The name of the storage. The default name is ``files``. You can use
        any alphanumeric name.
    :param tuple extensions:
        The file extensions that the storage accepts, without the dot. The
        default value is `DEFAULTS`. You can add extension presets together
        (for example, ``TEXT + DOCUMENTS + IMAGES``).
        The `{NAME}_FS_DENY` setting refuses some of these extensions.
        The `{NAME}_FS_ALLOW` setting accepts more extensions. It also
        accepts the extensions that `{NAME}_FS_DENY` refuses.
    :param str|callable upload_to:
        A path, or a callable without arguments that returns a path.
        `save()` puts this path before the filename.
    :param bool overwrite:
        If True, `save()` and `write()` replace an existing file by default.
    """

    def __init__(
        self,
        name="files",
        extensions=DEFAULTS,
        upload_to=None,
        overwrite=False,
    ):
        self.name = name
        self.extensions = extensions
        self.config = Config()
        self.upload_to = upload_to
        self.backend = None
        self.backend_prefix = None
        self.overwrite = overwrite

    def configure(self, app):
        """
        Read the configuration of the storage from the application and create
        the backend.

        The backend name is `{STORAGE_NAME}_FS_BACKEND`. If this setting is
        absent, it is `FS_BACKEND`. Each configuration key gets its value from
        these sources. The last source that has the key wins::

            DEFAULT_CONFIG
            FS_{BACKEND_NAME}_{KEY} (but not BACKEND, URL and ROOT)
            {STORAGE_NAME}_FS_{KEY}

        :param app: The `flask.Flask` instance that holds the configuration.
        :raises ValueError: If no entry point registers the backend name.
        """
        config = Config()

        prefix = PREFIX.format(self.name.upper())
        backend_key = "{0}BACKEND".format(prefix)
        self.backend_name = app.config.get(
            backend_key, app.config["FS_BACKEND"]
        )
        self.backend_prefix = BACKEND_PREFIX.format(self.backend_name.upper())
        backend_excluded_keys = [
            "".join((self.backend_prefix, k)) for k in BACKEND_EXCLUDED_CONFIG
        ]

        # Set default values
        for key, value in DEFAULT_CONFIG.items():
            config.setdefault(key, value)

        # Set backend level values
        for key, value in app.config.items():
            if (
                key.startswith(self.backend_prefix)
                and key not in backend_excluded_keys
            ):
                config[key.replace(self.backend_prefix, "").lower()] = value

        # Set storage level values
        for key, value in app.config.items():
            if key.startswith(prefix):
                config[key.replace(prefix, "").lower()] = value

        if self.backend_name not in BACKENDS:
            raise ValueError('Unknown backend "{0}"'.format(self.backend_name))
        backend_class = BACKENDS[self.backend_name].load()
        backend_class.backend_name = self.backend_name
        self.backend = backend_class(self.name, config)
        self.config = config

    @cached_property
    def root(self):
        """
        The root of the backend, or None if the backend has no root.
        """
        return self.backend.root

    @property
    def base_url(self):
        """
        The public URL of the storage. It always ends with a slash.

        It comes from the first of these settings that has a value:

        - the `url` setting of the storage, as it is
        - `FS_{BACKEND_NAME}_URL`, followed by the name of the storage
        - `FS_URL`, followed by the name of the storage

        If no setting has a value, it is the URL of the `fs.get_file` view.
        """
        config_value = self.config.get("url")
        if config_value:
            return self._clean_url(config_value)
        with current_app.app_context():
            default_url = current_app.config.get("FS_URL")
            default_url = current_app.config.get(
                "{0}URL".format(self.backend_prefix), default_url
            )
        if default_url:
            url = "/".join((default_url.rstrip("/"), self.name))
            return self._clean_url(url)
        return url_for(
            "fs.get_file", fs=self.name, filename="", _external=True
        )

    def _clean_url(self, url):
        if not url.startswith("http://") and not url.startswith("https://"):
            url = ("https://" if request.is_secure else "http://") + url
        if not url.endswith("/"):
            url += "/"
        return url

    @property
    def has_url(self):
        """
        True if the storage has a public URL: the `url` setting of the storage,
        `FS_{BACKEND_NAME}_URL` or `FS_URL`.
        """
        with current_app.app_context():
            return bool(
                self.config.get("url")
                or (
                    self.backend_prefix
                    and current_app.config.get(f"{self.backend_prefix}URL")
                )
                or current_app.config.get("FS_URL")
            )

    def url(self, filename, external=False):
        """
        Return the URL of the given file. This method does not make sure that
        the file exists.

        If the storage has a public URL, the result is this URL followed by the
        filename. If not, the result is the URL of the `fs.get_file` view.

        :param string filename: The filename in the storage.
        :param bool external: If True, the URL of the view is absolute. A
            public URL is always absolute.
        """
        if filename.startswith("/"):
            filename = filename[1:]
        if self.has_url:
            return self.base_url + filename
        else:
            return url_for(
                "fs.get_file",
                fs=self.name,
                filename=filename,
                _external=external,
            )

    def path(self, filename):
        """
        Return the path of the given file: the root of the backend followed by
        the filename. This method does not make sure that the file exists.

        :param filename: The filename in the storage.
        :raises OperationNotSupported: If the backend has no root, thus no
            direct access to the files.
        """
        if not self.backend.root:
            raise OperationNotSupported(
                "Direct file access is not supported by "
                + self.backend.__class__.__name__
            )
        return os.path.join(self.backend.root, filename)

    def exists(self, filename):
        """
        Return True if the given file exists in the storage.
        """
        return self.backend.exists(filename)

    def file_allowed(self, storage, basename):
        """
        Return True if the storage accepts the given file with the given
        basename.

        The default implementation examines only the extension. Override this
        method to add other checks.

        :param storage: The file or the `werkzeug.datastructures.FileStorage`
            to examine. The default implementation does not use it.
        :param basename: The basename that the file gets in the storage.
        """
        return self.extension_allowed(extension(basename))

    def extension_allowed(self, ext):
        """
        Return True if the storage accepts the given extension.

        The storage accepts an extension that is in its `allow` setting. It
        also accepts an extension of its `extensions` that is not in its `deny`
        setting. `file_allowed()` calls this method.

        :param str ext: The extension to examine, without the dot.
        """
        return (ext in self.config.allow) or (
            ext in self.extensions and ext not in self.config.deny
        )

    def read(self, filename):
        """
        Return the content of the given file. If the storage is encrypted,
        decrypt the content first.

        :param string filename: The filename, relative to the root of the
            storage.
        :raises FileNotFound: If the file does not exist.
        """
        try:
            readed_content = self.backend.read(filename)
        except Exception as error:
            self._raise_if_missing(filename, error)
            raise

        if self.backend.encryptor is not None:
            return self.backend.encryptor.decrypt_entire_file(readed_content)
        else:
            return readed_content

    def read_chunks(self, filename, chunk_size=1024 * 1024):
        """
        Return an iterator on the content of the given file, chunk by chunk.
        If the storage is encrypted, the iterator decrypts the chunks.

        :param string filename: The filename, relative to the root of the
            storage.
        :param int chunk_size: The size of the chunks that the backend reads.
        :raises FileNotFound: If the file does not exist.
        """
        try:
            generator = self.backend.read_chunks(filename, chunk_size)
        except Exception as error:
            self._raise_if_missing(filename, error)
            raise
        if self.backend.encryptor is not None:
            return self.backend.encryptor.decrypt_file_from_generator(
                generator
            )
        else:
            return generator

    def open(self, filename, mode="r", **kwargs):
        """
        Open the given file and return a file-like object. This method does not
        encrypt and does not decrypt the content.

        :param str filename: The filename, relative to the root of the
            storage.
        :param str mode: The open mode (``(r|w)b?``).
        :param kwargs: The other arguments of the `open()` method of the
            backend.
        :raises FileNotFound: If the mode is a read mode and the file does not
            exist.
        """
        if "r" in mode and not self.backend.exists(filename):
            raise FileNotFound(filename)
        return self.backend.open(filename, mode, **kwargs)

    def write(self, filename, content, overwrite=False):
        """
        Write the given content to a file. If the storage is encrypted, encrypt
        the content first.

        :param str filename: The filename, relative to the root of the
            storage.
        :param content: The content to write: bytes, str or a file-like object.
            On an encrypted storage, the content can also be the str or
            `os.PathLike` path of an existing file. Then the method writes the
            content of this file.
        :param bool overwrite: If True, replace an existing file.
        :raises FileExists: If the file exists, and `overwrite` and the
            `overwrite` of the storage are False.
        """
        if (
            not self.overwrite
            and not overwrite
            and self.backend.exists(filename)
        ):
            raise FileExists()

        if self.backend.encryptor is not None:
            if hasattr(content, "read") or (
                isinstance(content, (str, os.PathLike))
                and os.path.isfile(content)
            ):
                encrypted_content_path = self.backend.encryptor.encrypt_file(
                    content
                )
                try:
                    with open(encrypted_content_path, "rb") as read_stream:
                        return self.backend.write(filename, read_stream)
                finally:
                    os.remove(encrypted_content_path)
            else:
                return self.backend.write(
                    filename,
                    self.backend.encryptor.encrypt_content(
                        content.encode()
                        if isinstance(content, str)
                        else content
                    ),
                )
        else:
            return self.backend.write(filename, content)

    def delete(self, filename):
        """
        Delete the given file. If the filename is a directory, delete all the
        files in it.

        :param str filename: The filename, relative to the root of the
            storage.
        """
        return self.backend.delete(filename)

    def save(self, file_or_wfs, filename=None, prefix=None, overwrite=None):
        """
        Save a file or a :class:`~werkzeug.datastructures.FileStorage` in the
        storage and return its filename.

        The filename that the method returns includes the prefix and the
        `upload_to` path. If the storage is encrypted, the method encrypts the
        content first.

        :param file_or_wfs: The file or the
            :class:`~werkzeug.datastructures.FileStorage` to save.
        :param string filename: The filename in the storage. It is optional
            with a :class:`~werkzeug.datastructures.FileStorage`. The default
            value is the filename from the client, made safe, with a lowercase
            extension.
        :param string prefix: A path, or a callable that returns a path. The
            method puts it before the filename.
        :param bool overwrite: If it is not None, it replaces the `overwrite`
            value of the storage.
        :raises ValueError: If there is no filename.
        :raises UnauthorizedFileType: If the storage does not accept the type
            of the file.
        :raises FileExists: If the file exists and the overwrite is off.
        """
        if not filename and isinstance(file_or_wfs, FileStorage):
            filename = lower_extension(secure_filename(file_or_wfs.filename))

        if not filename:
            raise ValueError("filename is required")

        if not self.file_allowed(file_or_wfs, filename):
            raise UnauthorizedFileType()

        if prefix:
            filename = "/".join(
                (prefix() if callable(prefix) else prefix, filename)
            )

        if self.upload_to:
            upload_to = (
                self.upload_to()
                if callable(self.upload_to)
                else self.upload_to
            )
            filename = "/".join((upload_to, filename))

        overwrite = self.overwrite if overwrite is None else overwrite
        if not overwrite and self.exists(filename):
            raise FileExists(filename)

        if self.backend.encryptor is not None:
            self.write(filename, file_or_wfs, overwrite=True)
        else:
            self.backend.save(file_or_wfs, filename)

        return filename

    def list_files(self):
        """
        Return an iterator on the filenames of all the files in the storage.
        """
        return self.backend.list_files()

    def metadata(self, filename):
        """
        Return the metadata of the given file.

        The backends can add other keys, but these keys are always present:

        - `filename`: the basename of the file, without the path
        - `url`: the public URL of the file
        - `checksum`: a checksum in the form `algo:hash`
        - `size`: the size in bytes
        - `mime`: the MIME type
        - `modified`: the date of the last modification
        """
        metadata = self.backend.metadata(filename)
        metadata["filename"] = os.path.basename(filename)
        metadata["url"] = self.url(filename, external=True)
        return metadata

    def __contains__(self, value):
        return self.exists(value)

    def resolve_conflict(self, target_folder, basename):
        """
        Return a new basename for a file whose name exists in the target
        folder.

        The default implementation adds an underscore and a number to the name,
        before the extension. It increases the number until no file has the
        new name. It examines the local file system only, for all backends.

        :param str target_folder: The absolute path of the target folder.
        :param str basename: The initial basename of the file.
        """
        name, ext = os.path.splitext(basename)
        count = 0
        while True:
            count = count + 1
            newname = "%s_%d%s" % (name, count, ext)
            if not os.path.exists(os.path.join(target_folder, newname)):
                return newname

    def serve(self, filename):
        """
        Return the response that serves the given file. If the file does not
        exist, abort with a 404 error.
        """
        if not self.exists(filename):
            abort(404)
        return self.backend.serve(filename)

    def copy(self, src, dst):
        """
        Copy a file to a different filename in the same storage.

        :param str src: The filename of the source.
        :param str dst: The filename of the destination.
        :raises FileNotFound: If the source file does not exist.
        """
        try:
            return self.backend.copy(src, dst)
        except Exception as error:
            self._raise_if_missing(src, error)
            raise

    def _raise_if_missing(self, filename, error):
        """
        Raise `FileNotFound` if the given error of the backend comes from a
        file that does not exist.

        The storage calls this method only after a failure. Thus a successful
        operation does not make a request to find if the file exists.
        """
        if self.backend.is_missing(filename, error):
            raise FileNotFound(filename) from error
