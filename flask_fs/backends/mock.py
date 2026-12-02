import logging

from . import BaseBackend

log = logging.getLogger(__name__)


class MockBackend(BaseBackend):
    """
    A backend that does nothing. The tests replace it with a mock.
    """
