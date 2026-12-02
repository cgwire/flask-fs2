__all__ = (
    "FSError",
    "FileExists",
    "FileNotFound",
    "UnauthorizedFileType",
    "UploadNotAllowed",
    "OperationNotSupported",
)


class FSError(Exception):
    """
    The base class of all the Flask-FS exceptions.
    """


class UnauthorizedFileType(FSError):
    """
    A storage does not accept the type of the file to upload.
    """


class UploadNotAllowed(FSError):
    """
    Flask-FS does not raise this exception. It stays for the applications
    that use it.
    """


class FileExists(FSError):
    """
    A file exists and the operation cannot replace it.
    """


class FileNotFound(FSError):
    """
    The file does not exist.
    """


class OperationNotSupported(FSError):
    """
    The backend does not support the operation.
    """
