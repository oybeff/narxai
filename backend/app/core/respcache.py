"""Response cache for heavy read-only endpoints.

The data changes only when an import runs, so a computed answer is reused until then (or for TTL_S as a
safety net). backend.app.scheduler calls clear() after every import, together with the data caches.
The key is the endpoint + its arguments with defaults resolved (a direct call with Query(...) defaults and
an HTTP call with the same values share one entry, so the start-up warm-up serves the first visitor).
"""
from __future__ import annotations

import functools
import inspect
import threading
import time

from pydantic.fields import FieldInfo

TTL_S = 6 * 3600
_store: dict = {}
_locks: dict = {}
_guard = threading.Lock()



def _value(v):
    """A Query(...) default (direct Python call) -> its real default value."""
    return v.default if isinstance(v, FieldInfo) else v


def _plain(v):
    return v if isinstance(v, (str, int, float, bool, type(None))) else repr(v)


def cached(fn):
    sig = inspect.signature(fn)

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        b = sig.bind(*args, **kwargs)
        b.apply_defaults()
        kw = {k: _value(v) for k, v in b.arguments.items()}
        key = (fn.__module__, fn.__qualname__, tuple((k, _plain(v)) for k, v in kw.items()))
        hit = _store.get(key)
        if hit and time.time() - hit[1] < TTL_S:
            return hit[0]
        with _guard:
            lock = _locks.setdefault(key, threading.Lock())
        with lock:  # concurrent first requests compute once
            hit = _store.get(key)
            if hit and time.time() - hit[1] < TTL_S:
                return hit[0]
            res = fn(**kw)
            _store[key] = (res, time.time())
            return res

    return wrapper


def clear() -> None:
    _store.clear()
