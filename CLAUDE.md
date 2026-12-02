# Flask-FS2 - Project Guidelines

Flask-FS2 is the file storage library used by **Zou** (Kitsu's API). It gives
a Flask app named storages backed by pluggable backends: local, S3, Swift,
GridFS, mock.

## Quick Reference

```bash
pip install -e '.[dev]'           # dev dependencies
pre-commit install                # once after cloning
pre-commit run --all-files        # isort + black + autoflake
docker compose up -d              # mongo, s3 (moto), swift for the tests
inv test qa                       # pytest + flake8
inv cover                         # pytest with coverage
```

## Architecture

```
flask_fs/
├── __init__.py        # init_app(), FS_* defaults, facade re-exports
├── storage.py         # Storage: config resolution, backend loading, URLs
├── backends/
│   ├── __init__.py    # BaseBackend interface
│   └── local.py, s3.py, swift.py, gridfs.py, mock.py
├── files.py           # Extension sets / allow-deny helpers
├── images.py          # Pillow helpers (resize, thumbnails, optimize)
├── crypto.py          # AES256FileEncryptor
├── mongo.py           # MongoEngine FileField / ImageField
├── views.py           # Blueprint serving files when FS_SERVE is on
└── errors.py
tests/
├── conftest.py               # TestFlask app, fixtures, sample files
├── test_backend_mixin.py     # BackendTestCase: shared contract for backends
└── test_<backend>_backend.py # One file per backend
```

- Backends are registered as `fs.backend` entry points in `setup.py`.
- Config lookup order for a storage: `{STORAGE}_FS_{KEY}`, then
  `FS_{BACKEND}_{KEY}`, then the backend defaults.

## Code Conventions

### Formatting
- **isort** (profile black, `combine_as_imports`) + **Black**, line length 79
  (`pyproject.toml`)
- **Autoflake** removes unused imports/variables
- Pre-commit hooks enforce all three; `inv qa` runs flake8

### Python style
- Python 3.10+ (see `python_requires`); also runs on PyPy
- **String formatting: f-strings only** for new or edited lines. Do not
  introduce `%` or `.format(...)`. Pre-existing lines can stay; don't
  scope-creep.
- **Imports sorted alphabetically** inside a parenthesized
  `from x import (...)` block (isort does it).
- **No leading underscore on a name another module uses**: make it public.
- **One module, one test file**: tests of `flask_fs/backends/x.py` live in
  `tests/test_x_backend.py`.
- **No parentheses around tuple literals** where they add nothing:
  `return a, b`. Don't refactor untouched code for this.
- **Docstrings: opening and closing `"""` each on their own line**, even for
  one-liners:

  ```python
  # Wrong
  """Return the file content."""

  # Right
  """
  Return the file content.
  """
  ```

### Backends
- A new backend subclasses `BaseBackend` and implements its interface
  (`exists`, `open`, `read`, `read_chunks`, `write`, `delete`, `copy`,
  `move`, `save`, `get_metadata`, `serve`).
- Register it in `setup.py` `entry_points["fs.backend"]`, with an extra
  (`requirements/<name>.pip`) if it needs a third-party client.
- Its test class inherits `BackendTestCase` so it passes the same contract
  as the other backends.
- Optional dependencies (boto3, swiftclient, pymongo, gevent) are imported
  only in their backend module, never from the package root.

### Security
- **File paths derive from the storage, never from raw client input.**
  `os.path.join` does not normalize `..` and drops the prefix when the second
  argument is absolute. Use `secure_filename` / the storage helpers.
- Don't import private names from third-party libraries (see the
  `cryptography` fix): use their public API.

## Commit messages
- Prefix with the **domain** in brackets, not the change type: `[swift]`,
  `[s3]`, `[local]`, `[gridfs]`, `[storage]`, `[crypto]`, `[images]`.
- Use `[tests]`, `[qa]`, `[docs]`, `[ci]` only for changes with no domain.
- Example: `[swift] Recycle abandoned pool slots`

## Pull request descriptions
Strict two-paragraph format, no `## Summary` / `## Test plan` headers:

```markdown
**Problem**
- Concise bullet describing the issue

**Solution**
- Concise bullet describing what changed
```

- Short factual bullets, one logical change per PR.
- Reference issues on a final line (`Fix #12`) if applicable.

## Release
See `RELEASE.md`: bump `flask_fs/__version__.py`, update
`CHANGELOG.rst`, push to `main`, tag; GitHub Actions publishes to PyPI.
