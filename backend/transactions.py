"""Serialize in-process writes and join nested mutations to the same SQL transaction."""

from functools import wraps
from backend import database
from threading import RLock

commerce_lock = RLock()


def serialized(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        with commerce_lock, database.transaction():
            return function(*args, **kwargs)
    return wrapper
