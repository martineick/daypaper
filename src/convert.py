"""Decodes wallpapers in a separate process.

Decoding needs a lot of memory and handles files from the internet, so it is
kept out of the interface's process. Progress is reported as JSON lines.

    python3 -m daypaper.convert preview FILE FOLDER
    python3 -m daypaper.convert convert FILE FOLDER WIDTHxHEIGHT[,...]|original
    python3 -m daypaper.convert blend FIRST SECOND FRACTION TARGET
"""

import ctypes
import errno
import json
import os
import signal
import sys
import tempfile

from PIL import Image

from . import day, metadata
from .heif import HeifError, HeifFile

_PREVIEW_WIDTH = 1280
_THUMBNAIL_WIDTH = 320
_PR_SET_PDEATHSIG = 1


def _report(event, **values):
    print(json.dumps({'event': event, **values}), flush=True)


def _shrink(image, scale):
    if scale >= 1:
        return image
    size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
    return image.resize(size, Image.Resampling.LANCZOS, reducing_gap=3.0)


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


def preview(source, folder):
    with HeifFile(source) as heif:
        schedule = metadata.read_schedule(heif.xmp(), len(heif))
        _report('info', schedule=schedule.to_dict(), size=heif.size())
        for index in _preview_order(schedule):
            image = heif.decode(index)
            path = os.path.join(folder, f'{index}.jpg')
            _shrink(image, _PREVIEW_WIDTH / image.width).save(path, quality=85)
            _report('image', index=index, path=path)
    _report('done')


def convert(source, folder, displays):
    with HeifFile(source) as heif:
        schedule = metadata.read_schedule(heif.xmp(), len(heif))
        images = schedule.images
        names = {}
        for position, index in enumerate(images):
            image = heif.decode(index)
            image = _shrink(image, cover_scale(image.size, displays))
            names[index] = f'{index + 1:02}.jpg'
            image.save(os.path.join(folder, names[index]), quality=95, subsampling=0)
            if position == len(images) // 2:
                _shrink(image, _THUMBNAIL_WIDTH / image.width).save(
                    os.path.join(folder, 'thumbnail.jpg'), quality=85)
            _report('progress', done=position + 1, total=len(images))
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
        elif arguments[0] == 'blend':
            blend(arguments[1], arguments[2], float(arguments[3]), arguments[4])
        else:
            convert(arguments[1], arguments[2], _parse_displays(arguments[3]))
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
