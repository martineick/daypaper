"""Loads small previews, and keeps those of recently opened files to open at once."""

import hashlib
import os
import shutil
import tempfile

from gi.repository import GLib

from .worker import Worker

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


class Loader:
    """Has previews made and loads them. A damaged one is made again, once.

    `load` turns a path into a picture, or raises GLib.Error. `callback` receives the
    converter's events, with a `picture` in those for images.
    """

    def __init__(self, arguments, load, callback):
        self._arguments, self._load, self._callback = arguments, load, callback
        self._loaded = set()
        self._damaged = self._again = False
        self._worker = Worker(arguments, self._on_event)

    def cancel(self):
        self._worker.cancel()

    def _on_event(self, event):
        if event['event'] == 'image':
            self._on_image(event)
        elif event['event'] == 'done' and self._damaged and not self._again:
            self._again = True
            self._worker = Worker(self._arguments, self._on_event)
        elif event['event'] == 'done' and not self._loaded:
            self._callback({'event': 'error', 'code': 'damaged'})
        elif event['event'] != 'info' or not self._again:
            self._callback(event)

    def _on_image(self, event):
        if event['index'] in self._loaded:
            return
        try:
            picture = self._load(event['path'])
        except GLib.Error:
            self._damaged = True
            try:
                os.unlink(event['path'])  # the converter only makes missing ones
            except OSError:
                pass
            return
        self._loaded.add(event['index'])
        self._callback(event | {'picture': picture})
