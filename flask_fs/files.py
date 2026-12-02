import mimetypes
import os.path

__all__ = (
    "TEXT",
    "DOCUMENTS",
    "IMAGES",
    "AUDIO",
    "DATA",
    "SCRIPTS",
    "ARCHIVES",
    "EXECUTABLES",
    "DEFAULTS",
    "ALL",
    "NONE",
    "All",
    "AllExcept",
    "DisallowAll",
)

#: This list contains the extension of plain text files (.txt).
TEXT = ["txt"]

#: This list contains the extensions of office documents
#: (.rtf, .odf, .ods, .gnumeric, .abw, .doc, .docx, .xls and .xlsx).
#: It does not include the macro-enabled files of Microsoft Office 2007.
DOCUMENTS = "rtf odf ods gnumeric abw doc docx xls xlsx".split()

#: This list contains the extensions of the images that most browsers can show
#: (.jpg, .jpe, .jpeg, .png, .gif, .svg and .bmp).
IMAGES = "jpg jpe jpeg png gif svg bmp".split()

#: This list contains the extensions of audio files
#: (.wav, .mp3, .aac, .ogg, .oga and .flac).
AUDIO = "wav mp3 aac ogg oga flac".split()

#: This list contains the extensions of structured data files
#: (.csv, .ini, .json, .plist, .xml, .yaml and .yml).
DATA = "csv ini json plist xml yaml yml".split()

#: This list contains the extensions of scripts
#: (.js, .php, .pl, .py, .rb, .sh and .bat).
#: If your Web server runs the PHP files automatically,
#: add ``php`` to the DENY setting.
SCRIPTS = "js php pl py rb sh bat".split()

#: This list contains the extensions of archives and compressed files
#: (.gz, .bz2, .zip, .tar, .tgz, .txz and .7z).
ARCHIVES = "gz bz2 zip tar tgz txz 7z".split()

#: This list contains the extensions of shared libraries and executable files
#: (.so, .exe and .dll). Usually, do not allow these extensions: use this list
#: with `AllExcept`.
EXECUTABLES = "so exe dll".split()

#: The extensions that a storage accepts by default: `TEXT`, `DOCUMENTS`,
#: `IMAGES` and `DATA`.
DEFAULTS = TEXT + DOCUMENTS + IMAGES + DATA


def extension(filename):
    """
    Return the extension of the given filename, in lowercase and without
    the dot.
    """
    ext = os.path.splitext(filename)[1]
    if ext.startswith("."):
        # os.path.splitext() keeps the dot.
        ext = ext[1:]
    return ext.lower()


def lower_extension(filename):
    """
    Return the given filename with its extension in lowercase.

    `Storage.save()` uses this helper to compare the extension of a file
    with the configured extensions, which are in lowercase.

    :param str filename: The filename to change.
    """
    if "." in filename:
        main, ext = os.path.splitext(filename)
        return main + ext.lower()
    # A filename without a dot has no extension: do not change it.
    return filename


def mime(filename, default=None):
    """
    Return the MIME type that matches the given filename or URL. If no type
    matches, return the given default value.
    """
    return mimetypes.guess_type(filename)[0] or default


class All(object):
    """
    A container that contains all the extensions. Use it to allow all the
    extensions. `ALL` is an instance of this class.
    """

    def __contains__(self, item):
        return True


class DisallowAll(object):
    """
    A container that contains no extension. Use it to refuse all the
    extensions. `NONE` is an instance of this class.
    """

    def __contains__(self, item):
        return False


#: This instance contains all the items. Use it to allow the upload of all the
#: extensions.
ALL = All()

#: This instance contains no item. Use it to accept only the extensions of the
#: `{NAME}_FS_ALLOW` setting.
NONE = DisallowAll()


class AllExcept(object):
    """
    A container that contains all the extensions but the given ones.

    For example, to refuse the .exe and .iso files, give this value as the
    `extensions` argument of :class:`~flask_fs.Storage`::

        AllExcept(('exe', 'iso'))

    The given items can be any container, for example::

        AllExcept(SCRIPTS + EXECUTABLES)
    """

    def __init__(self, items):
        self.items = items

    def __contains__(self, item):
        return item not in self.items
