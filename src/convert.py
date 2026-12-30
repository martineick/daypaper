"""Decodes wallpapers in a separate process.

Decoding needs a lot of memory and handles files from the internet, so it is
kept out of the interface's process. Progress is reported as JSON lines.

    python3 -m daypaper.convert preview FILE FOLDER
    python3 -m daypaper.convert preview-stored WALLPAPER-FOLDER FOLDER
    python3 -m daypaper.convert convert FILE FOLDER WIDTHxHEIGHT[,...]|original [IMAGE]
    python3 -m daypaper.convert thumbnails IMAGE TARGET [IMAGE TARGET ...]
    python3 -m daypaper.convert blend FIRST SECOND FRACTION TARGET
"""

import ctypes
import errno
import json
import os
import signal
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

from . import day, library, metadata
from .heif import HeifError, HeifFile

_PREVIEW_WIDTH = 1280
_THUMBNAIL_WIDTH = 320
_AT_ONCE = 2
_NICE = 5
_PR_SET_PDEATHSIG = 1


def _report(event, **values):
    print(json.dumps({'event': event, **values}), flush=True)


def _shrink(image, scale, gap=3.0):
    if scale >= 1:
        return image
    size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
    return image.resize(size, Image.Resampling.LANCZOS, reducing_gap=gap)


def cover_scale(size, displays):
    """Return the smallest scale at which an image still fills every display."""
    if not displays:
        return 1
    return min(1, max(max(w / size[0], h / size[1]) for w, h in displays))


def _parse_displays(text):
    if text == 'original':
        return []
    return [tuple(int(n) for n in part.split('x')) for part in text.split(',')]


def _preview_order(schedule):
    """Start with the image for the current time, then spread over the rest."""
    images = schedule.images
    if schedule.is_dynamic:
        first = images.index(day.image_now(schedule))
        images = images[first:] + images[:first]
    order = []
    step = len(images)
    while len(order) < len(images):
        order += [image for image in images[::step] if image not in order]
        step = max(1, step // 2)
    return order


def _decode_all(source, indexes, work):
    """Yield (index, result of `work`) for images, in order.

    `work` receives an open file and the index. The first image is decoded alone,
    to have it as soon as possible, and the rest two at a time. More would take a
    lot of memory for little gain, as decoding one image already uses several cores.
    """
    local, files = threading.local(), []

    def run(index):
        if not hasattr(local, 'heif'):  # an open file can't be shared by threads
            local.heif = HeifFile(source)
            files.append(local.heif)
        return index, work(local.heif, index)

    try:
        with ThreadPoolExecutor(_AT_ONCE) as pool:
            yield pool.submit(run, indexes[0]).result()
            waiting = [pool.submit(run, index) for index in indexes[1:]]
            try:
                for future in waiting:
                    yield future.result()
            finally:
                for future in waiting:
                    future.cancel()
    finally:
        for file in files:
            file.close()


def _save(image, path, **options):
    """Save in one step, as this process can be stopped at any time."""
    folder, name = os.path.split(path)
    temporary = os.path.join(folder, f'.{name}')
    image.save(temporary, 'JPEG', **options)
    os.replace(temporary, path)


def _read_info(source, folder):
    """Return the schedule and size, from an earlier preview if there is one."""
    path = os.path.join(folder, 'info.json')
    try:
        with open(path, encoding='utf-8') as file:
            info = json.load(file)
        return metadata.Schedule.from_dict(info['schedule']), info['size']
    except (OSError, ValueError, KeyError, TypeError):
        pass
    with HeifFile(source) as heif:
        schedule, size = metadata.read_schedule(heif.xmp(), len(heif)), heif.size()
    temporary = os.path.join(folder, '.info.json')
    with open(temporary, 'w', encoding='utf-8') as file:
        json.dump({'schedule': schedule.to_dict(), 'size': size}, file)
    os.replace(temporary, path)
    return schedule, size


def _open_small(path, width):
    """Read a converted image, shrunk to a width unless it is smaller."""
    with Image.open(path) as image:
        width = min(image.width, width)
        # Lets the JPEG decoder do most of the shrinking.
        image.draft('RGB', (width, round(image.height * width / image.width)))
        return _shrink(image.convert('RGB'), width / image.width, 2.0)


def _preview_path(folder, index):
    return os.path.join(folder, f'{index}.jpg')


def _report_previews(schedule, folder, make):
    """Report the images in `folder`, after `make` has made those that are missing."""
    def path(index):
        return _preview_path(folder, index)

    missing = []
    for index in _preview_order(schedule):
        if os.path.exists(path(index)):
            _report('image', index=index, path=path(index))
        else:
            missing.append(index)
    if missing:
        for index, _result in make(missing):
            _report('image', index=index, path=path(index))
    _report('done')


def preview(source, folder):
    """Make small images, except those that `folder` has already."""
    schedule, size = _read_info(source, folder)
    _report('info', schedule=schedule.to_dict(), size=size)

    def work(heif, index):
        image = heif.decode(index, lambda image: _shrink(image, _PREVIEW_WIDTH / image.width, 2.0))
        _save(image, _preview_path(folder, index), quality=85)

    _report_previews(schedule, folder, lambda missing: _decode_all(source, missing, work))


def preview_stored(wallpaper, folder):
    """The same for a wallpaper that was converted earlier."""
    try:
        with open(os.path.join(wallpaper, 'info.json'), encoding='utf-8') as file:
            info = json.load(file)
        schedule = metadata.Schedule.from_dict(info['schedule'])
        names = {index: info['images'][str(index)] for index in schedule.images}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise HeifError('damaged', str(error)) from error
    _report('info', schedule=schedule.to_dict())

    def make(missing):
        for index in missing:
            try:
                small = _open_small(os.path.join(wallpaper, names[index]), _PREVIEW_WIDTH)
            except OSError as error:
                raise HeifError('damaged', str(error)) from error
            _save(small, _preview_path(folder, index), quality=85)
            yield index, None

    _report_previews(schedule, folder, make)


def thumbnails(paths):
    """Make small versions of converted images, for wallpapers that lack them."""
    for source, target in zip(paths[::2], paths[1::2]):
        try:
            _save(_open_small(source, _THUMBNAIL_WIDTH), target, quality=85)
        except OSError:
            pass  # the others may still work, and the list can do without
    _report('done')


def convert(source, folder, displays, first=None):
    """Make the images for the desktop, from `first` on through the day."""
    with HeifFile(source) as heif:
        schedule = metadata.read_schedule(heif.xmp(), len(heif))
    images = schedule.images
    names = {index: f'{index + 1:02}.jpg' for index in images}
    start = images.index(first) if first in images else 0
    order = images[start:] + images[:start]
    polite = threading.local()

    def work(heif, index):
        if index != order[0] and not hasattr(polite, 'done'):
            os.nice(_NICE)  # nobody waits for the rest; applies to this thread
            polite.done = True
        image = heif.decode(
            index, lambda image: _shrink(image, cover_scale(image.size, displays)))
        image.save(os.path.join(folder, names[index]), quality=95, subsampling=0)
        small = _shrink(image, _THUMBNAIL_WIDTH / image.width)
        small.save(os.path.join(folder, library.thumbnail_name(index)), quality=85)
        if index == images[len(images) // 2]:
            small.save(os.path.join(folder, 'thumbnail.jpg'), quality=85)

    for done, (index, _result) in enumerate(_decode_all(source, order, work), 1):
        _report('progress', done=done, total=len(images), index=index,
                path=os.path.join(folder, names[index]))
    _report('done', schedule=schedule.to_dict(), images=names)


def blend(first, second, fraction, target):
    """Mix two converted images. Nothing ever sees a half-written result."""
    with Image.open(first) as one, Image.open(second) as two:
        if one.size != two.size:
            _report('error', code='size', message='The images differ in size')
            return
        mixed = Image.blend(one.convert('RGB'), two.convert('RGB'), fraction)
    descriptor, temporary = tempfile.mkstemp(dir=os.path.dirname(target), prefix='.',
                                             suffix='.jpg')
    try:
        with os.fdopen(descriptor, 'wb') as file:
            mixed.save(file, 'JPEG', quality=95, subsampling=0)
        os.chmod(temporary, 0o644)
        os.replace(temporary, target)
    except BaseException:
        os.unlink(temporary)
        raise
    _report('done')


def main(arguments):
    try:
        if arguments[0] == 'preview':
            preview(arguments[1], arguments[2])
        elif arguments[0] == 'preview-stored':
            preview_stored(arguments[1], arguments[2])
        elif arguments[0] == 'thumbnails':
            thumbnails(arguments[1:])
        elif arguments[0] == 'blend':
            blend(arguments[1], arguments[2], float(arguments[3]), arguments[4])
        else:
            convert(arguments[1], arguments[2], _parse_displays(arguments[3]),
                    *map(int, arguments[4:]))
    except HeifError as error:
        _report('error', code=error.code, message=str(error))
        return 1
    except OSError as error:
        full = error.errno in (errno.ENOSPC, errno.EDQUOT)
        _report('error', code='disk-full' if full else 'write', message=str(error))
        return 1
    except MemoryError:
        _report('error', code='memory', message='Out of memory')
        return 1
    return 0


if __name__ == '__main__':
    # Stop when the app does, even if it crashes.
    ctypes.CDLL(None).prctl(_PR_SET_PDEATHSIG, signal.SIGKILL)
    sys.exit(main(sys.argv[1:]))
