from flask import Blueprint, abort

from . import by_name

bp = Blueprint("fs", __name__)


@bp.route("/<string:fs>/<path:filename>")
def get_file(fs, filename):
    """
    Serve the given file of the given storage. If the storage or the file
    does not exist, abort with a 404 error.
    """
    storage = by_name(fs)
    if storage is None:
        abort(404)
    return storage.serve(filename)
