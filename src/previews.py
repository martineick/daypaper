"""Keeps the small previews of recently opened files, so they open at once."""

import hashlib
import os
import shutil
import tempfile

from gi.repository import GLib

_FORMAT = 1  # raise when older previews can't be used any more
_KEEP = 8    # files


def _root():
    return os.path.join(GLib.get_user_cache_dir(), 'daypaper', 'previews')


def folder(path):
    """Return the folder for a file's previews, which may hold some already."""
    try:
        status = os.stat(path)
        # Not the whole path, as it can differ each time inside Flatpak.
        key = f'{_FORMAT}/{status.st_size}/{status.st_mtime_ns}/{os.path.basename(path)}'
        name = hashlib.sha256(key.encode('utf-8', 'surrogateescape')).hexdigest()[:32]
        result = os.path.join(_root(), name)
        os.makedirs(result, mode=0o700, exist_ok=True)
        os.utime(result)
        _clean_up()
        return result
    except OSError:
        return tempfile.mkdtemp(prefix='daypaper-')


def _clean_up():
    with os.scandir(_root()) as entries:
        found = sorted(entries, key=lambda entry: entry.stat().st_mtime, reverse=True)
    for entry in found[_KEEP:]:
        shutil.rmtree(entry.path, ignore_errors=True)
