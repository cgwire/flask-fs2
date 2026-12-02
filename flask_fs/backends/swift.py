import hashlib
import io
import logging
import queue
import threading
import weakref
from contextlib import contextmanager
from email.utils import parsedate_to_datetime

import swiftclient

try:
    from gevent import monkey as _monkey, queue as _gevent_queue
except ImportError:
    _monkey = None

from . import BaseBackend

log = logging.getLogger(__name__)

DEFAULT_POOL_SIZE = 20
DEFAULT_TIMEOUT = 60
DEFAULT_RETRIES = 5
DEFAULT_POOL_TIMEOUT = 30
_READ_CHUNK = 1024 * 1024

ETAG_POLICY_LOG = "log"
ETAG_POLICY_RAISE = "raise"
ETAG_POLICY_RAISE_AND_DELETE = "raise_and_delete"
_ETAG_POLICIES = (
    ETAG_POLICY_LOG,
    ETAG_POLICY_RAISE,
    ETAG_POLICY_RAISE_AND_DELETE,
)
DEFAULT_ETAG_MISMATCH_POLICY = ETAG_POLICY_LOG


def _md5(data):
    try:
        return hashlib.md5(data, usedforsecurity=False)
    except TypeError:
        return hashlib.md5(data)


class _ThreadPoolQueue(queue.LifoQueue):
    """
    A LifoQueue with a lock that its own thread can take again.

    The garbage collector can run the finalizer of a dropped stream at any
    moment, also when the thread is in ``put()`` or ``get()`` and holds the
    lock. With the usual lock, the ``put()`` of the finalizer then waits
    for ever.
    """

    def __init__(self, maxsize=0):
        super().__init__(maxsize)
        self.mutex = threading.RLock()
        self.not_empty = threading.Condition(self.mutex)
        self.not_full = threading.Condition(self.mutex)
        self.all_tasks_done = threading.Condition(self.mutex)


def _new_pool(size):
    """
    Return the queue that holds the slots of a pool. The pool gives the
    slot that it got last: a sequence of calls uses one Connection again
    and does not open one Connection for each slot.
    """
    # A gevent queue does not wake a caller that waits in a different OS
    # thread. Use it only when gevent replaced the threads with greenlets.
    if _monkey is not None and _monkey.is_module_patched("threading"):
        return _gevent_queue.LifoQueue(maxsize=size)
    return _ThreadPoolQueue(maxsize=size)


class PoolExhaustedError(Exception):
    """
    No Connection became available in the pool before the end of
    `pool_timeout`.
    """


class ETagMismatchError(swiftclient.ClientException):
    """
    The ETag that Swift returned is different from the MD5 that the backend
    calculated. It is a subclass of ``swiftclient.ClientException``, thus
    the code that catches this exception also catches the mismatch.
    """


class SwiftBackend(BaseBackend):
    """
    A backend for OpenStack Swift, with one pool of Connections for each
    process.

    A ``swiftclient.Connection`` is not safe when several greenlets or
    threads share it: they corrupt its HTTP socket and its auth token. The
    pool gives each of them its own Connection.

    It uses these settings:

    - `authurl`: The URL of the Swift authentication.
    - `user`: The Swift user.
    - `key`: The API key of the user.
    - `auth_version`: The version of the OpenStack authentication
      (optional, default: '3').
    - `tenant_name`: The OpenStack tenant or project (optional).
    - `region_name`: The OpenStack region (optional).
    - `create_container`: If True, create the container if it does not
      exist (optional, default: False).
    - `pool_size`: The number of Connections in the pool of each process
      (optional, default: 20).
    - `timeout`: The socket timeout of each request, in seconds (optional,
      default: 60).
    - `retries`: The number of times swiftclient tries again after a
      temporary error (optional, default: 5).
    - `pool_timeout`: The time to wait for a free Connection, in seconds
      (optional, default: 30). After this time, the backend raises
      ``PoolExhaustedError``.
    - `os_options`: A dict of more OpenStack options. Its values replace
      ``tenant_name`` and ``region_name``. Keystone v3 needs it
      (``user_domain_name``, ``project_domain_name``, ...).
    - `etag_mismatch_policy`: What the backend does when the ETag that
      Swift returns is different from the MD5 that the backend calculated
      (optional, default: ``"log"``). The backend always logs an error.
      Then:

      * ``"log"``: it keeps the object.
      * ``"raise"``: it keeps the object and raises ``ETagMismatchError``.
      * ``"raise_and_delete"``: it deletes the object and raises
        ``ETagMismatchError``.
    """

    def __init__(self, name, config):
        super().__init__(name, config)

        self._auth_version = getattr(config, "auth_version", "3")
        self._user = config.user
        self._key = config.key
        self._authurl = config.authurl
        os_options = {
            "tenant_name": getattr(config, "tenant_name", None),
            "region_name": getattr(config, "region_name", None),
        }
        extra_os_options = getattr(config, "os_options", None)
        if extra_os_options:
            os_options.update(extra_os_options)
        self._os_options = os_options
        self._timeout = int(getattr(config, "timeout", DEFAULT_TIMEOUT))
        self._retries = int(getattr(config, "retries", DEFAULT_RETRIES))
        self._pool_size = int(getattr(config, "pool_size", DEFAULT_POOL_SIZE))
        self._pool_timeout = float(
            getattr(config, "pool_timeout", DEFAULT_POOL_TIMEOUT)
        )
        policy = getattr(
            config, "etag_mismatch_policy", DEFAULT_ETAG_MISMATCH_POLICY
        )
        if policy not in _ETAG_POLICIES:
            raise ValueError(
                "Invalid etag_mismatch_policy {0!r}, expected one of {1}".format(
                    policy, _ETAG_POLICIES
                )
            )
        self._etag_mismatch_policy = policy

        self._pool = _new_pool(self._pool_size)
        for _ in range(self._pool_size):
            self._pool.put(None)

        if getattr(config, "create_container", False):
            with self._borrow() as conn:
                try:
                    conn.head_container(self.name)
                except swiftclient.exceptions.ClientException:
                    conn.put_container(self.name)

    def _new_connection(self):
        return swiftclient.Connection(
            user=self._user,
            key=self._key,
            authurl=self._authurl,
            auth_version=self._auth_version,
            os_options=dict(self._os_options),
            timeout=self._timeout,
            retries=self._retries,
        )

    def _acquire_slot(self):
        try:
            return self._pool.get(timeout=self._pool_timeout)
        except queue.Empty:
            raise PoolExhaustedError(
                "Swift connection pool exhausted after %.1fs "
                "(pool_size=%d) — likely slot leak from an unclosed "
                "read_chunks() stream." % (self._pool_timeout, self._pool_size)
            )

    @contextmanager
    def _borrow(self):
        slot = self._acquire_slot()
        conn = slot if slot is not None else self._new_connection()
        keep = True
        try:
            yield conn
        except swiftclient.ClientException as e:
            status = getattr(e, "http_status", None)
            if status is None or status >= 500 or status in (401, 403):
                keep = False
            raise
        except (OSError, IOError):
            keep = False
            raise
        finally:
            self._release(conn, keep)

    def _release(self, conn, healthy):
        """
        Give the slot of a Connection back to the pool. If the Connection is
        not healthy, close it. Its slot then gets a new Connection at the next
        use.
        """
        # Do not change the signature: zou calls this method for its
        # Range reads.
        if not healthy:
            try:
                conn.close()
            except Exception:
                pass
            self._pool.put(None)
        else:
            self._pool.put(conn)

    def exists(self, filename):
        """
        Return True if the given file exists, and False if Swift answers that
        it does not. If Swift cannot tell, raise its error: a failure is not
        an absent file.
        """
        with self._borrow() as conn:
            try:
                conn.head_object(self.name, filename)
                return True
            except swiftclient.ClientException as error:
                if error.http_status != 404:
                    raise
                return False

    def is_missing(self, filename, error):
        return getattr(error, "http_status", None) == 404

    @contextmanager
    def open(self, filename, mode="r", encoding="utf8"):
        if "r" in mode:
            obj = self.read(filename)
            yield (
                io.BytesIO(obj)
                if "b" in mode
                else io.StringIO(obj.decode(encoding))
            )
        else:
            f = io.BytesIO() if "b" in mode else io.StringIO()
            yield f
            self.write(filename, f.getvalue())

    def read(self, filename):
        with self._borrow() as conn:
            _, data = conn.get_object(self.name, filename)
            return data

    def read_chunks(self, filename, chunks_size=_READ_CHUNK):
        """
        Return a stream of the chunks of the given file. The stream keeps one
        Connection of the pool until its end.

        Read the stream to its end or call its `close()` method. If not, the
        pool gets the slot back only when the garbage collector deletes the
        stream.
        """
        slot = self._acquire_slot()
        conn = slot if slot is not None else self._new_connection()
        try:
            _, data = conn.get_object(
                self.name, filename, resp_chunk_size=chunks_size
            )
        except Exception as error:
            # After a 404, the Connection is ready for the next request.
            missing = getattr(error, "http_status", None) == 404
            self._release(conn, healthy=missing)
            raise
        return _PoolReleasingStream(data, self._pool, conn)

    def write(self, filename, content):
        binary = self.as_binary(content)
        if isinstance(binary, (bytes, bytearray)):
            # swiftclient sends again only a content that it can rewind.
            binary = io.BytesIO(binary)
        content_length, etag = self._precompute(binary)

        with self._borrow() as conn:
            returned_etag = conn.put_object(
                self.name,
                filename,
                contents=binary,
                content_length=content_length,
                etag=etag,
            )
            if (
                etag
                and returned_etag
                and returned_etag.lower() != etag.lower()
            ):
                self._handle_etag_mismatch(conn, filename, etag, returned_etag)

    def _handle_etag_mismatch(self, conn, filename, etag, returned_etag):
        message = "ETag mismatch for {0} in {1}: local={2} remote={3}".format(
            filename, self.name, etag, returned_etag
        )
        log.error(message)
        policy = self._etag_mismatch_policy
        if policy == ETAG_POLICY_LOG:
            return
        if policy == ETAG_POLICY_RAISE_AND_DELETE:
            try:
                conn.delete_object(self.name, filename)
            except swiftclient.ClientException:
                log.exception(
                    "Failed to delete corrupted object %s in %s",
                    filename,
                    self.name,
                )
        raise ETagMismatchError(message)

    def delete(self, filename):
        """
        Delete the given file. If no object has this name, delete the objects
        in the directory of this name.
        """
        with self._borrow() as conn:
            if self._head(conn, filename):
                conn.delete_object(self.name, filename)
                return
            _, items = conn.get_container(self.name, path=filename)
            for i in items:
                conn.delete_object(self.name, i["name"])

    def _head(self, conn, filename):
        try:
            conn.head_object(self.name, filename)
            return True
        except swiftclient.ClientException as error:
            if error.http_status != 404:
                raise
            return False

    def copy(self, filename, target):
        dest = "/".join((self.name, target))
        with self._borrow() as conn:
            src_meta = conn.head_object(self.name, filename)
            response_headers = {}
            conn.copy_object(
                self.name,
                filename,
                destination=dest,
                response_dict=response_headers,
            )
            src_etag = (src_meta.get("etag") or "").lower()
            headers = response_headers.get("headers") or {}
            dst_etag = (headers.get("etag") or "").lower()
            if src_etag and dst_etag and src_etag != dst_etag:
                log.error(
                    "ETag mismatch on copy %s -> %s in %s: src=%s dst=%s",
                    filename,
                    target,
                    self.name,
                    src_etag,
                    dst_etag,
                )

    def list_files(self):
        with self._borrow() as conn:
            _, items = conn.get_container(self.name, full_listing=True)
        for i in items:
            yield i["name"]

    def get_metadata(self, filename):
        with self._borrow() as conn:
            data = conn.head_object(self.name, filename)
        return {
            "checksum": "md5:{0}".format(data["etag"]),
            "size": int(data["content-length"]),
            "mime": data["content-type"],
            "modified": parsedate_to_datetime(data["last-modified"]),
        }

    def _precompute(self, binary):
        """
        Return (content_length, etag) for an upload.

        The method hashes bytes and bytearray in memory. For a seekable
        file-like object, it reads the content from the current position, then
        restores the position. With this local read, Swift can make sure that
        the content is complete (Content-Length and ETag).

        For a stream that is not seekable, the method returns (None, None).
        Then the upload uses the chunked transfer encoding, and Swift cannot
        examine the content.
        """
        if isinstance(binary, (bytes, bytearray)):
            return len(binary), _md5(binary).hexdigest()
        if not (
            hasattr(binary, "read")
            and hasattr(binary, "seek")
            and hasattr(binary, "tell")
        ):
            return None, None
        try:
            position = binary.tell()
        except (OSError, ValueError, io.UnsupportedOperation):
            return None, None
        try:
            digest = _md5(b"")
            size = 0
            chunk = binary.read(_READ_CHUNK)
            while chunk:
                digest.update(chunk)
                size += len(chunk)
                chunk = binary.read(_READ_CHUNK)
            binary.seek(position)
            return size, digest.hexdigest()
        except (OSError, ValueError, TypeError, io.UnsupportedOperation):
            try:
                binary.seek(position)
            except Exception:
                log.exception(
                    "Could not restore stream position after a failed "
                    "ETag precomputation"
                )
                raise
            return None, None


def _release_abandoned_slot(pool, conn):
    """
    The ``weakref.finalize`` callback of a ``_PoolReleasingStream`` that
    the caller dropped before its end and did not close.

    It returns the slot to the pool. If not, the pool becomes smaller until
    ``PoolExhaustedError``. The state of the Connection is unknown, thus the
    callback closes it and returns an empty slot. The next use of the slot
    creates a new Connection.

    The garbage collector calls it from any greenlet or thread. Use only
    calls that do not block here.
    """
    log.warning(
        "read_chunks() stream was dropped without close(); "
        "recycling its Swift connection pool slot"
    )
    try:
        conn.close()
    except Exception:
        pass
    try:
        pool.put(None)
    except Exception:
        log.exception("Failed to recycle abandoned Swift pool slot")


class _PoolReleasingStream:
    """
    An iterator on the chunks from swiftclient. It returns its Connection to
    the pool when the iteration ends or when the caller calls ``close()``.

    Read the stream to its end or call ``close()``. Then the pool uses the
    Connection again. The caller can drop the stream, for example when an
    HTTP client disconnects during a download. Then a ``weakref.finalize``
    callback closes the Connection and returns the slot to the pool. Thus a
    dropped stream cannot make the pool empty.
    """

    def __init__(self, inner, pool, conn):
        self._inner = inner
        self._iter = iter(inner)
        self._pool = pool
        self._conn = conn
        self._released = False
        self._healthy = True
        self._finalizer = weakref.finalize(
            self, _release_abandoned_slot, pool, conn
        )

    def __iter__(self):
        return self

    def __next__(self):
        if self._released:
            raise StopIteration
        try:
            return next(self._iter)
        except StopIteration:
            self.close()
            raise
        except BaseException:
            self._healthy = False
            self.close()
            raise

    def close(self):
        """
        Return the Connection to the pool. A second call does nothing.
        """
        if self._released:
            return
        self._released = True
        self._finalizer.detach()
        try:
            inner_close = getattr(self._inner, "close", None)
            if inner_close is not None:
                try:
                    inner_close()
                except Exception:
                    self._healthy = False
        finally:
            try:
                if self._healthy:
                    self._pool.put(self._conn)
                else:
                    try:
                        self._conn.close()
                    except Exception:
                        pass
                    self._pool.put(None)
            except Exception:
                log.exception(
                    "Failed to release Swift connection back to pool"
                )

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is not None:
            self._healthy = False
        self.close()
        return False
