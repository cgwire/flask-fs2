import gc
import io
import queue
import threading
import time

import pytest

try:
    import gevent
    import gevent.monkey
    import gevent.queue

    HAS_GEVENT = True
except ImportError:
    HAS_GEVENT = False

pytestmark = pytest.mark.skipif(
    not HAS_GEVENT, reason="gevent is required for pool concurrency tests"
)

import swiftclient  # noqa: E402

from flask_fs.backends.swift import (  # noqa: E402
    ETagMismatchError,
    PoolExhaustedError,
    SwiftBackend,
    _PoolReleasingStream,
)
from flask_fs.storage import Config  # noqa: E402

USER = "test:tester"
KEY = "testing"
AUTHURL = "http://127.0.0.1:8085/auth/v1.0"


def _config(**overrides):
    cfg = {
        "user": USER,
        "key": KEY,
        "authurl": AUTHURL,
        "tenant_name": "",
        "region_name": "",
        "auth_version": 1,
        "create_container": True,
        "pool_size": 5,
    }
    cfg.update(overrides)
    return Config(cfg)


def _container_name(request):
    raw = "pooltest-{0}".format(request.function.__name__)
    return raw.replace("_", "-")


def _admin_conn():
    return swiftclient.Connection(
        user=USER, key=KEY, authurl=AUTHURL, auth_version=1
    )


def _drop_container(conn, name):
    try:
        _, items = conn.get_container(name, full_listing=True)
        for i in items:
            try:
                conn.delete_object(name, i["name"])
            except swiftclient.ClientException:
                pass
        conn.delete_container(name)
    except swiftclient.ClientException:
        pass


@pytest.fixture
def admin_conn():
    return _admin_conn()


@pytest.fixture
def container_name(request, admin_conn):
    name = _container_name(request)
    _drop_container(admin_conn, name)
    yield name
    _drop_container(admin_conn, name)


@pytest.fixture
def gevent_patched_threads(monkeypatch):
    """
    Make the backend see a process where gevent replaced the threads, as in
    a gevent worker. The pool then waits for a slot without blocking the
    other greenlets.
    """
    monkeypatch.setattr(gevent.monkey, "is_module_patched", lambda name: True)


@pytest.fixture
def backend(container_name):
    return SwiftBackend(container_name, _config())


def _payload(i):
    return ("payload-{0}-".format(i) * 200).encode("utf-8")


def test_concurrent_writes(backend):
    keys = ["obj-{0}".format(i) for i in range(50)]
    payloads = [_payload(i) for i in range(50)]

    jobs = [gevent.spawn(backend.write, k, p) for k, p in zip(keys, payloads)]
    gevent.joinall(jobs, timeout=120)

    for j in jobs:
        assert j.successful(), "greenlet raised: {0}".format(j.exception)

    listed = set(backend.list_files())
    assert set(keys).issubset(listed), "missing keys: {0}".format(
        set(keys) - listed
    )

    for k, p in zip(keys, payloads):
        assert backend.read(k) == p, "content mismatch for {0}".format(k)


def test_concurrent_writes_then_reads(backend):
    keys = ["dual-{0}".format(i) for i in range(50)]
    payloads = [_payload(i) for i in range(50)]

    writes = [
        gevent.spawn(backend.write, k, p) for k, p in zip(keys, payloads)
    ]
    gevent.joinall(writes, timeout=120)
    for j in writes:
        assert j.successful(), "write failed: {0}".format(j.exception)

    reads = [gevent.spawn(backend.read, k) for k in keys]
    gevent.joinall(reads, timeout=120)

    for j, expected in zip(reads, payloads):
        assert j.successful(), "read failed: {0}".format(j.exception)
        assert j.value == expected, "content mix-up detected"


def test_etag_mismatch_raises_and_deletes(container_name, monkeypatch):
    backend = SwiftBackend(
        container_name, _config(etag_mismatch_policy="raise_and_delete")
    )
    original = swiftclient.Connection.put_object

    def liar(self, container, name, contents, **kwargs):
        original(self, container, name, contents, **kwargs)
        return "0" * 32

    monkeypatch.setattr(swiftclient.Connection, "put_object", liar)

    from flask_fs.backends.swift import ETagMismatchError

    with pytest.raises(ETagMismatchError) as exc:
        backend.write("bad-etag", b"hello world")
    assert "ETag mismatch" in str(exc.value)
    assert isinstance(exc.value, swiftclient.ClientException)

    assert not backend.exists("bad-etag")


def test_pool_size_respected(container_name, gevent_patched_threads):
    created = []

    class CountingBackend(SwiftBackend):
        def _new_connection(self):
            conn = super()._new_connection()
            created.append(id(conn))
            return conn

    backend = CountingBackend(container_name, _config(pool_size=2))

    def borrow_and_yield(i):
        with backend._borrow() as conn:
            gevent.sleep(0.05)
            conn.put_object(container_name, "k-{0}".format(i), contents=b"x")

    jobs = [gevent.spawn(borrow_and_yield, i) for i in range(10)]
    gevent.joinall(jobs, timeout=60)

    for j in jobs:
        assert j.successful(), "borrow failed: {0}".format(j.exception)

    assert (
        len(created) <= 2
    ), "pool created {0} connections, expected <= 2".format(len(created))
    assert len(set(created)) == len(
        created
    ), "_new_connection returned duplicates"


def test_precompute_file_like_returns_size_and_md5(backend):
    import hashlib

    payload = b"hello swift world"
    stream = io.BytesIO(payload)
    stream.read(6)  # advance position: only the rest gets uploaded

    content_length, etag = backend._precompute(stream)

    assert content_length == len(payload) - 6
    assert etag == hashlib.md5(payload[6:]).hexdigest()
    assert stream.tell() == 6, "stream position must be restored"


def test_precompute_non_seekable_returns_none(backend):
    class NonSeekable:
        def read(self, size=-1):
            return b""

    content_length, etag = backend._precompute(NonSeekable())
    assert content_length is None
    assert etag is None


def test_write_file_like_verifies_etag(container_name, monkeypatch):
    backend = SwiftBackend(
        container_name, _config(etag_mismatch_policy="raise_and_delete")
    )
    original = swiftclient.Connection.put_object

    def liar(self, container, name, contents, **kwargs):
        original(self, container, name, contents, **kwargs)
        return "0" * 32

    monkeypatch.setattr(swiftclient.Connection, "put_object", liar)

    from flask_fs.backends.swift import ETagMismatchError

    with pytest.raises(ETagMismatchError):
        backend.write("bad-etag-file-like", io.BytesIO(b"hello world"))

    assert not backend.exists("bad-etag-file-like")


def test_write_file_like_roundtrip(backend):
    payload = b"\x00\x01\x02" * 5000
    backend.write("roundtrip-file-like", io.BytesIO(payload))
    assert backend.read("roundtrip-file-like") == payload


def test_abandoned_stream_releases_slot(container_name):
    backend = SwiftBackend(
        container_name, _config(pool_size=1, pool_timeout=2)
    )
    backend.write("leak-check", b"x" * 8192)

    stream = backend.read_chunks("leak-check", chunks_size=1024)
    next(iter(stream))  # partially consume, then abandon without close()
    del stream
    gc.collect()

    # The only pool slot must have been recycled by the finalizer,
    # otherwise this raises PoolExhaustedError after pool_timeout.
    assert backend.exists("leak-check")


def test_release_recycles_the_slot_of_a_broken_connection(container_name):
    backend = SwiftBackend(
        container_name, _config(pool_size=1, pool_timeout=2)
    )
    conn = backend._acquire_slot() or backend._new_connection()

    backend._release(conn, healthy=False)

    assert backend._pool.qsize() == 1
    assert backend._pool.get_nowait() is None


def test_closed_stream_does_not_release_twice(container_name):
    backend = SwiftBackend(
        container_name, _config(pool_size=1, pool_timeout=2)
    )
    backend.write("close-check", b"x" * 8192)

    stream = backend.read_chunks("close-check", chunks_size=1024)
    for _ in stream:
        pass
    del stream
    gc.collect()

    assert backend._pool.qsize() == 1, "slot must be released exactly once"
    assert backend.exists("close-check")


@pytest.mark.parametrize(
    "error, kept",
    [
        (swiftclient.ClientException("not found", http_status=404), True),
        (swiftclient.ClientException("server error", http_status=500), False),
        (swiftclient.ClientException("denied", http_status=401), False),
        (swiftclient.ClientException("no status"), False),
        (OSError("connection reset"), False),
    ],
)
def test_borrow_keeps_the_connection_after_a_client_error_only(
    container_name, error, kept
):
    backend = SwiftBackend(container_name, _config(pool_size=1))

    with pytest.raises(type(error)):
        with backend._borrow() as conn:
            raise error

    assert backend._pool.qsize() == 1
    assert backend._pool.get_nowait() is (conn if kept else None)


def test_pool_exhausted(container_name):
    backend = SwiftBackend(
        container_name, _config(pool_size=1, pool_timeout=0.2)
    )
    backend._acquire_slot()

    with pytest.raises(PoolExhaustedError):
        backend.exists("any")


def test_read_chunks_of_a_missing_file_gives_the_slot_back(container_name):
    backend = SwiftBackend(
        container_name, _config(pool_size=1, pool_timeout=2)
    )

    with pytest.raises(swiftclient.ClientException):
        backend.read_chunks("missing")

    assert backend._pool.qsize() == 1
    assert not backend.exists("missing")


class _BrokenChunks:
    def __iter__(self):
        return self

    def __next__(self):
        raise OSError("connection reset")


class _FakeConnection:
    closed = False

    def close(self):
        self.closed = True


def test_stream_drops_the_connection_when_a_read_fails():
    pool = queue.Queue()
    conn = _FakeConnection()
    stream = _PoolReleasingStream(_BrokenChunks(), pool, conn)

    with pytest.raises(OSError):
        next(stream)

    assert conn.closed
    assert pool.get_nowait() is None
    assert pool.empty()


def test_stream_as_context_manager_gives_the_connection_back():
    pool = queue.Queue()
    conn = _FakeConnection()

    with _PoolReleasingStream(iter([b"a", b"b"]), pool, conn) as stream:
        assert next(stream) == b"a"

    assert not conn.closed
    assert pool.get_nowait() is conn
    assert list(stream) == []


def _make_swift_lie_about_the_etag(monkeypatch):
    original = swiftclient.Connection.put_object

    def liar(self, container, name, contents, **kwargs):
        original(self, container, name, contents, **kwargs)
        return "0" * 32

    monkeypatch.setattr(swiftclient.Connection, "put_object", liar)


def test_etag_mismatch_is_only_logged_by_default(container_name, monkeypatch):
    backend = SwiftBackend(container_name, _config())
    _make_swift_lie_about_the_etag(monkeypatch)

    backend.write("bad-etag", b"hello world")

    assert backend.exists("bad-etag")


def test_etag_mismatch_raises_and_keeps_the_object(
    container_name, monkeypatch
):
    backend = SwiftBackend(
        container_name, _config(etag_mismatch_policy="raise")
    )
    _make_swift_lie_about_the_etag(monkeypatch)

    with pytest.raises(ETagMismatchError):
        backend.write("bad-etag", b"hello world")

    assert backend.exists("bad-etag")


def test_invalid_etag_mismatch_policy(container_name):
    with pytest.raises(ValueError):
        SwiftBackend(container_name, _config(etag_mismatch_policy="ignore"))


def test_write_sends_bytes_again_after_a_server_error(
    container_name, monkeypatch
):
    backend = SwiftBackend(container_name, _config())
    original = swiftclient.client.put_object
    calls = []

    def fail_once(*args, **kwargs):
        calls.append(args)
        if len(calls) == 1:
            # The first try reads the content, then fails: the second try
            # must start from the first byte again.
            args[4].read()
            raise swiftclient.ClientException("busy", http_status=503)
        return original(*args, **kwargs)

    monkeypatch.setattr(swiftclient.client, "put_object", fail_once)
    monkeypatch.setattr(swiftclient.client, "sleep", lambda seconds: None)

    backend.write("retried", b"hello world")

    assert len(calls) == 2
    assert backend.read("retried") == b"hello world"


def test_pool_gives_slots_to_plain_threads(container_name):
    backend = SwiftBackend(
        container_name, _config(pool_size=2, pool_timeout=2)
    )
    errors = []

    def borrow():
        try:
            for _ in range(5):
                with backend._borrow():
                    time.sleep(0.01)
        except Exception as error:
            errors.append(error)

    threads = [threading.Thread(target=borrow) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []


def test_pool_uses_the_gevent_queue_when_gevent_patches_the_threads(
    container_name, gevent_patched_threads
):
    backend = SwiftBackend(container_name, _config())

    assert isinstance(backend._pool, gevent.queue.LifoQueue)


def test_pool_uses_the_last_connection_again(container_name):
    backend = SwiftBackend(container_name, _config(pool_size=3))

    with backend._borrow() as first:
        pass
    with backend._borrow() as second:
        pass

    assert second is first


def test_read_chunks_of_a_missing_file_keeps_the_connection(container_name):
    backend = SwiftBackend(container_name, _config(pool_size=1))
    with backend._borrow() as conn:
        pass

    with pytest.raises(swiftclient.ClientException):
        backend.read_chunks("missing")

    assert backend._pool.get_nowait() is conn


def test_delete_fails_when_swift_cannot_tell_if_the_file_exists(
    container_name, monkeypatch
):
    backend = SwiftBackend(container_name, _config(retries=0))
    backend.write("kept", b"hello world")

    def busy(*args, **kwargs):
        raise swiftclient.ClientException("busy", http_status=503)

    with monkeypatch.context() as patch:
        patch.setattr(swiftclient.client, "head_object", busy)
        with pytest.raises(swiftclient.ClientException):
            backend.delete("kept")

    assert backend.exists("kept")


def test_exists_fails_when_swift_cannot_tell_if_the_file_exists(
    container_name, monkeypatch
):
    backend = SwiftBackend(container_name, _config(retries=0, pool_size=1))
    backend.write("kept", b"hello world")

    def busy(*args, **kwargs):
        raise swiftclient.ClientException("busy", http_status=503)

    with monkeypatch.context() as patch:
        patch.setattr(swiftclient.client, "head_object", busy)
        with pytest.raises(swiftclient.ClientException):
            backend.exists("kept")

    assert backend._pool.qsize() == 1
    assert backend.exists("kept")
    assert not backend.exists("missing")


def test_is_missing_makes_no_request_and_refuses_a_failure(
    container_name, monkeypatch
):
    backend = SwiftBackend(container_name, _config())
    backend.write("kept", b"hello world")
    busy = swiftclient.ClientException("busy", http_status=503)
    missing = swiftclient.ClientException("not found", http_status=404)
    monkeypatch.setattr(backend, "_acquire_slot", None)

    assert not backend.is_missing("kept", busy)
    assert not backend.is_missing("kept", OSError("connection reset"))
    assert backend.is_missing("missing", missing)


def test_finalizer_of_a_dropped_stream_can_use_the_pool_in_its_own_thread(
    container_name,
):
    from flask_fs.backends.swift import _release_abandoned_slot

    backend = SwiftBackend(container_name, _config(pool_size=1))
    backend._acquire_slot()

    # The garbage collector can run the finalizer while the thread holds
    # the lock of the queue.
    with backend._pool.mutex:
        assert backend._pool.mutex.acquire(blocking=False)
        backend._pool.mutex.release()
        _release_abandoned_slot(backend._pool, _FakeConnection())

    assert backend._pool.get_nowait() is None
