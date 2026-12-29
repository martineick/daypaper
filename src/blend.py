"""Finds the picture to show, and mixes two images shortly before a change.

Used by the window and the background process, so that both arrive at the same
picture. It must not import GTK.
"""

import os
import shutil
import time
import uuid

from gi.repository import GLib

from . import day, solar
from .worker import Worker

_KEEP = 2


def _folder():
    return os.path.join(GLib.get_user_data_dir(), 'daypaper', 'blends')


def _clean_up(shown):
    """Remove old mixes. KDE uses the picture in place, so keep the one in use."""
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
        if path != shown:
            try:
                os.unlink(path)
            except FileNotFoundError:
                pass


def keep(path):
    """Copy a picture to where it stays for as long as the desktop needs it."""
    os.makedirs(_folder(), exist_ok=True)
    return shutil.copyfile(path, os.path.join(_folder(), f'first-{uuid.uuid4().hex}.jpg'))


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
            _clean_up(settings.get_string('shown'))
        except OSError:
            pass
        callback(path)

    try:
        os.makedirs(_folder(), exist_ok=True)
        Worker(['blend', plain, wallpaper.image_path(following), str(fraction), path], on_event)
    except (OSError, GLib.Error):
        callback(plain)
