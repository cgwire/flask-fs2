from os.path import join

from .__about__ import __description__  # noqa: Facade pattern
from .__version__ import __version__  # noqa: Facade pattern

# setup.py imports this package for its version, before Flask is installed.
try:
    from flask import current_app

    from .backends import DEFAULT_BACKEND, BaseBackend  # noqa: Facade pattern
    from .errors import *  # noqa: Facade pattern
    from .files import *  # noqa: Facade pattern
    from .storage import Storage  # noqa: Facade pattern

except ImportError as e:
    print(e)


def by_name(name):
    """Get a storage by its name, or None if it is not registered"""
    with current_app.app_context():
        return current_app.extensions["fs"].get(name)


def init_app(app, *storages):
    """
    Initialize Storages configuration.
    Register the blueprint that serves files if `FS_SERVE` is on.

    :param app: The `~flask.Flask` instance to get the configuration from.
    :param storages: A  `Storage` instance list to register and configure.
    """

    # Set default configuration
    app.config.setdefault("FS_SERVE", app.config.get("DEBUG", False))
    app.config.setdefault("FS_ROOT", join(app.instance_path, "fs"))
    app.config.setdefault("FS_PREFIX", None)
    app.config.setdefault("FS_URL", None)
    app.config.setdefault("FS_BACKEND", DEFAULT_BACKEND)
    app.config.setdefault("FS_IMAGES_OPTIMIZE", False)
    app.config.setdefault("FS_CREATE_STORAGE", False)

    state = app.extensions["fs"] = app.extensions.get("fs", {})
    for storage in storages:
        storage.configure(app)
        state[storage.name] = storage

    from .views import bp

    if app.config["FS_SERVE"]:
        app.register_blueprint(bp, url_prefix=app.config["FS_PREFIX"])
