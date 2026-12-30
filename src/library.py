"""Converted wallpapers, stored in the user's data folder."""

import json
import os
import re
import shutil
import tempfile
import time
from dataclasses import dataclass

from gi.repository import GLib

from . import metadata

_PARTIAL = '.partial-'
# What reading a damaged info.json can raise.
_DAMAGED = (OSError, ValueError, KeyError, TypeError, AttributeError)


def _root():
    return os.path.join(GLib.get_user_data_dir(), 'daypaper', 'wallpapers')


def thumbnail_name(index):
    return f'thumbnail-{index + 1:02}.jpg'


def write(path, text):
    """Replace a file in one step, so nothing ever reads half of it."""
    descriptor, temporary = tempfile.mkstemp(dir=os.path.dirname(path), prefix='.')
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8',
                       errors='surrogateescape') as file:
            file.write(text)
        os.chmod(temporary, 0o644)
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise


@dataclass
class Wallpaper:
    id: str
    name: str
    source: list  # file name and size, to recognise the same file again
    schedule: metadata.Schedule
    images: dict

    @property
    def folder(self):
        return os.path.join(_root(), self.id)

    @property
    def thumbnail(self):
        return os.path.join(self.folder, 'thumbnail.jpg')

    def thumbnail_path(self, index):
        """Where the small version of one image is, once it was made."""
        return os.path.join(self.folder, thumbnail_name(index))

    def image_path(self, index):
        return os.path.join(self.folder, self.images[index])

    @property
    def disk_size(self):
        with os.scandir(self.folder) as files:
            return sum(file.stat().st_size for file in files)

    @property
    def info_path(self):
        return os.path.join(self.folder, 'info.json')

    def delete(self):
        shutil.rmtree(self.folder, ignore_errors=True)


def _load(identifier):
    with open(os.path.join(_root(), identifier, 'info.json'), encoding='utf-8') as file:
        data = json.load(file)
    wallpaper = Wallpaper(
        identifier, data['name'], data['source'],
        metadata.Schedule.from_dict(data['schedule']),
        {int(index): name for index, name in data['images'].items()})
    # Everything else relies on these.
    needed = wallpaper.schedule.images
    if not (isinstance(wallpaper.name, str) and wallpaper.schedule.kind in metadata.KINDS
            and needed and all(os.path.basename(wallpaper.images[i]) == wallpaper.images[i]
                               for i in needed)):
        raise ValueError('damaged')
    return wallpaper


def find(identifier):
    """Return one wallpaper, or None if it is gone."""
    if not identifier:
        return None
    try:
        return _load(identifier)
    except _DAMAGED:
        return None


def wallpapers():
    """Return all converted wallpapers, newest first."""
    found = []
    try:
        names = os.listdir(_root())
    except FileNotFoundError:
        return []
    for name in names:
        if name.startswith('.'):
            continue
        try:
            modified = os.path.getmtime(os.path.join(_root(), name, 'thumbnail.jpg'))
            found.append((modified, _load(name)))
        except _DAMAGED:
            continue
    return [wallpaper for _, wallpaper in sorted(found, key=lambda f: f[0], reverse=True)]


def partial_folder():
    """Create a folder to convert into."""
    os.makedirs(_root(), exist_ok=True)
    return tempfile.mkdtemp(prefix=_PARTIAL, dir=_root())


def clean_up():
    """Remove what an interrupted conversion left behind."""
    if os.path.isdir(_root()):
        for name in os.listdir(_root()):
            if name.startswith(_PARTIAL):
                shutil.rmtree(os.path.join(_root(), name), ignore_errors=True)


def add(folder, name, source, schedule, images):
    """Turn a finished conversion into a library entry."""
    slug = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')[:40] or 'wallpaper'
    base = identifier = f'{slug}-{time.strftime("%Y%m%d%H%M%S")}'
    number = 1
    while os.path.exists(os.path.join(_root(), identifier)):
        number += 1
        identifier = f'{base}-{number}'
    write(os.path.join(folder, 'info.json'), json.dumps(
        {'name': name, 'source': source, 'schedule': schedule.to_dict(), 'images': images},
        indent=2))
    os.chmod(folder, 0o755)
    # Last, so that an interrupted conversion is never more than a partial folder.
    os.rename(folder, os.path.join(_root(), identifier))
    return Wallpaper(identifier, name, source, schedule,
                     {int(index): file for index, file in images.items()})
