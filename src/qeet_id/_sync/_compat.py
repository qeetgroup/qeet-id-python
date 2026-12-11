"""The concurrency primitives of the synchronous client: a thread lock and a blocking sleep."""

from collections.abc import Callable
from threading import Lock
from time import sleep
from typing import TypeVar

__all__ = ["Lock", "run_sync", "sleep"]

_T = TypeVar("_T")


def run_sync(function: Callable[[], _T]) -> _T:
    """Call ``function``: the synchronous twin of running it in a worker thread."""
    return function()
