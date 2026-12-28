"""Converted wallpapers, stored in the user's data folder."""

import hashlib
import json
import os
import re
import shutil
import tempfile
import time
from dataclasses import dataclass
from xml.sax.saxutils import escape

from gi.repository import GLib

from . import metadata, slideshow

_PARTIAL = '.partial-'


def _root():
    return os.path.join(GLib.get_user_data_dir(), 'daypaper', 'wallpapers')


def _properties_folder():
    # GNOME Settings lists the wallpapers described here.
    return os.path.join(GLib.get_user_data_dir(), 'gnome-background-properties')


def _write(path, text):
    """Replace a file in one step, so GNOME never reads half of it."""
    descriptor, temporary = tempfile.mkstemp(dir=os.path.dirname(path), prefix='.')
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8') as file:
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
    transition: str
    signature: str = ''
    slideshow_name: str = ''

    @property
    def folder(self):
        return os.path.join(_root(), self.id)

    @property
    def thumbnail(self):
        return os.path.join(self.folder, 'thumbnail.jpg')

    @property
    def slideshow_path(self):
        return os.path.join(self.folder, self.slideshow_name)

    @property
    def _properties_path(self):
        return os.path.join(_properties_folder(), f'daypaper-{self.id}.xml')

    @property
    def paths(self):
        """The files for light and dark style."""
        if self.schedule.is_dynamic:
            return self.slideshow_path, self.slideshow_path
        if self.schedule.kind == metadata.SINGLE:
            return self.image_path(0), self.image_path(0)
        return self.image_path(self.schedule.light), self.image_path(self.schedule.dark)

    def image_path(self, index):
        return os.path.join(self.folder, self.images[index])

    @property
    def disk_size(self):
        with os.scandir(self.folder) as files:
            return sum(file.stat().st_size for file in files)

    def refresh(self, activate=None):
        """Recalculate the slideshow. Return whether it had to be rewritten.

        GNOME Shell remembers slideshows by path and never reads a file again,
        so each version gets a new name. `activate` is called to switch to it
        before the previous one is removed.
        """
        if not self.schedule.is_dynamic:
            return False
        entries = slideshow.day_entries(self.schedule)
        # The same day starting at the same moment, whatever the date, is the
        # same slideshow. Leaving it alone avoids a needless reload.
        phase = slideshow.start_epoch(entries[0][0]) % slideshow.DAY
        signature = json.dumps([entries, self.transition, phase])
        if signature == self.signature and os.path.isfile(self.slideshow_path):
            return False
        previous = self.slideshow_name
        digest = hashlib.sha256(signature.encode()).hexdigest()[:12]
        self.slideshow_name = f'wallpaper-{digest}.xml'
        paths = {index: self.image_path(index) for index in self.images}
        _write(self.slideshow_path, slideshow.render(entries, self.transition, paths))
        self.signature = signature
        if activate:
            activate(self)
        self.save()
        self.register()
        if previous and previous != self.slideshow_name:
            try:
                os.unlink(os.path.join(self.folder, previous))
            except FileNotFoundError:
                pass
        return True

    def save(self):
        data = {'name': self.name, 'source': self.source,
                'schedule': self.schedule.to_dict(),
                'images': self.images, 'transition': self.transition,
                'signature': self.signature, 'slideshow': self.slideshow_name}
        _write(os.path.join(self.folder, 'info.json'), json.dumps(data, indent=2))

    def register(self):
        """List the wallpaper in GNOME Settings."""
        os.makedirs(_properties_folder(), exist_ok=True)
        light, dark = self.paths
        _write(self._properties_path, f'''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE wallpapers SYSTEM "gnome-wp-list.dtd">
<wallpapers>
  <wallpaper deleted="false">
    <name>{escape(self.name)}</name>
    <filename>{escape(light)}</filename>
    <filename-dark>{escape(dark)}</filename-dark>
    <options>zoom</options>
    <shade_type>solid</shade_type>
    <pcolor>#000000</pcolor>
    <scolor>#000000</scolor>
  </wallpaper>
</wallpapers>
''')

    def delete(self):
        if os.path.exists(self._properties_path):
            os.unlink(self._properties_path)
        shutil.rmtree(self.folder, ignore_errors=True)


def _load(identifier):
    with open(os.path.join(_root(), identifier, 'info.json'), encoding='utf-8') as file:
        data = json.load(file)
    return Wallpaper(
        identifier, data['name'], data['source'],
        metadata.Schedule.from_dict(data['schedule']),
        {int(index): name for index, name in data['images'].items()},
        data['transition'], data['signature'], data['slideshow'])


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
        except (OSError, ValueError, KeyError):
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


def add(folder, name, source, schedule, images, transition):
    """Turn a finished conversion into a library entry."""
    slug = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')[:40] or 'wallpaper'
    base = identifier = f'{slug}-{time.strftime("%Y%m%d%H%M%S")}'
    number = 1
    while os.path.exists(os.path.join(_root(), identifier)):
        number += 1
        identifier = f'{base}-{number}'
    os.chmod(folder, 0o755)
    os.rename(folder, os.path.join(_root(), identifier))
    wallpaper = Wallpaper(identifier, name, source, schedule,
                          {int(index): file for index, file in images.items()}, transition)
    try:
        wallpaper.save()
        wallpaper.refresh()
        wallpaper.register()
    except BaseException:
        wallpaper.delete()
        raise
    return wallpaper
