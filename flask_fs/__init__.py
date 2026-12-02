from os.path import join

from .__about__ import __description__  # noqa: Facade pattern
from .__version__ import __version__  # noqa: Facade pattern

# setup.py imports this package to get its version, before the
# installation of Flask.
try:
    from flask import current_app

    from .backends import DEFAULT_BACKEND, BaseBackend  # noqa: Facade pattern
    from .errors import *  # noqa: Facade pattern
    from .files import *  # noqa: Facade pattern
    from .storage import Storage  # noqa: Facade pattern

except ImportError as e:
    print(e)


def by_name(name):
    """
    Return the storage that has the given name. If no storage has this name,
    return None.
    """
    with current_app.app_context():
        return current_app.extensions["fs"].get(name)


def init_app(app, *storages):
    """
    Configure the given storages for the application.

    Set the default values of the global `FS_*` settings and register each
    storage in `app.extensions["fs"]`. If `FS_SERVE` is on, register the
    blueprint that serves the files.

    :param app: The `flask.Flask` instance that holds the configuration.
    :param storages: The `Storage` instances to configure and register.
    """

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
