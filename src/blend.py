"""Finds the picture to show, and mixes two images shortly before a change.

Used by the window and the background process, so that both arrive at the same
picture. It must not import GTK.
"""

import os
import shutil
import time
import uuid

from gi.repository import GLib

from . import day, library, solar
from .worker import Worker

_KEEP = 2
_COPY = 'first-'


def _folder():
    return os.path.join(GLib.get_user_data_dir(), 'daypaper', 'blends')


def _shown_path():
    return os.path.join(GLib.get_user_data_dir(), 'daypaper', 'shown')


def last_shown():
    """Return the picture last given to the desktop, or '' if that isn't known."""
    try:
        with open(_shown_path(), encoding='utf-8', errors='surrogateescape') as file:
            return file.read()
    except OSError:
        return ''


def save_shown(path):
    """Remember what the desktop shows. Return whether that worked.

    Not in the settings: both processes write this, and saving one setting can
    undo a change the other process just made to another.
    """
    try:
        os.makedirs(os.path.dirname(_shown_path()), exist_ok=True)
        library.write(_shown_path(), path)
        return True
    except OSError:
        return False


def _clean_up(new):
    """Remove old pictures, but not a new one.

    KDE uses the picture in place, so keep the one in use as well.
    """
    shown = last_shown()
    found = []
    with os.scandir(_folder()) as files:
        for file in files:
            try:
                found.append((file.stat().st_mtime, file.path))
            except FileNotFoundError:
                pass  # removed by the other process
    finished = sorted((f for f in found if not os.path.basename(f[1]).startswith('.')),
                      reverse=True)
    interrupted = [f for f in found if os.path.basename(f[1]).startswith('.') and
                   f[0] < time.time() - 60]
    for _modified, path in finished[_KEEP:] + interrupted:
        # If it isn't known what is in use, it can be any of the copies.
        unsure = not shown and os.path.basename(path).startswith(_COPY)
        if path not in (new, shown) and not unsure:
            try:
                os.unlink(path)
            except FileNotFoundError:
                pass


def keep(path):
    """Copy a picture to where it stays for as long as the desktop needs it."""
    os.makedirs(_folder(), exist_ok=True)
    copy = shutil.copyfile(path, os.path.join(_folder(), f'{_COPY}{uuid.uuid4().hex}.jpg'))
    try:
        _clean_up(copy)
    except OSError:
        pass
    return copy


def prepare(wallpaper, settings, now, dark, callback):
    """Call `callback` with the path of the picture to show at a local time.

    If mixing isn't possible, that is simply the current image.
    """
    image, following, fraction = day.mix_now(
        wallpaper.schedule, now, dark, solar.chosen_place(settings))
    plain = wallpaper.image_path(image)
    if not fraction or not settings.get_boolean('blend'):
        callback(plain)
        return

    step = round(fraction * 1000)
    path = os.path.join(_folder(), f'{wallpaper.id}-{image}-{following}-{step:03}.jpg')
    if os.path.exists(path):
        callback(path)
        return

    def on_event(event):
        if event['event'] != 'done':
            callback(plain)
            return
        try:
            _clean_up(path)
        except OSError:
            pass
        callback(path)

    try:
        os.makedirs(_folder(), exist_ok=True)
        Worker(['blend', plain, wallpaper.image_path(following), str(fraction), path], on_event)
    except (OSError, GLib.Error):
        callback(plain)
