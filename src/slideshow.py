"""Turns a day of images into the slideshow XML GNOME understands."""

import time
from datetime import datetime
from xml.sax.saxutils import escape

from . import metadata, solar

DAY = 86400
INSTANT = 'instant'
SHORT = 'short'
CONTINUOUS = 'continuous'
_FADES = {INSTANT: 0, SHORT: 300, CONTINUOUS: DAY}


def day_entries(schedule, now=None):
    """Return today's sorted [seconds since midnight, image] list."""
    if schedule.kind == metadata.SOLAR:
        now = now or datetime.now()
        # Keep the zone rather than a fixed offset, so DST days come out right.
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        return solar.day_entries(schedule.entries, *solar.coordinates(), midnight)
    return merge(schedule.entries)


def merge(entries):
    """Sort entries and drop those that repeat the image already showing."""
    result = []
    for seconds, image in sorted(entries):
        if not result or result[-1][1] != image:
            result.append([seconds, image])
    if len(result) > 1 and result[0][1] == result[-1][1]:
        result.pop(0)
    return result


def image_at(entries, seconds):
    """Return the image showing at a time of day."""
    current = entries[-1][1]
    for start, image in entries:
        if start <= seconds:
            current = image
    return current


def slides(entries, transition):
    """Return ('static', duration, image) and ('fade', duration, image, next).

    Fades end at the scheduled time, so each image is fully visible from then.
    """
    if len(entries) == 1:
        return [('static', DAY, entries[0][1])]
    result = []
    for position, (start, image) in enumerate(entries):
        following, next_image = entries[(position + 1) % len(entries)]
        gap = (following - start) % DAY
        fade = min(_FADES[transition], gap)
        if gap > fade:
            result.append(('static', gap - fade, image))
        if fade:
            result.append(('fade', fade, image, next_image))
    return result


def start_epoch(first, now=None):
    """Return when the cycle beginning `first` seconds into the day last began.

    GNOME counts elapsed seconds from the start time, so an hour gained or lost
    to daylight saving would shift the day. Counting back from the current
    wall-clock time keeps today's schedule right.
    """
    now = int(time.time() if now is None else now)
    local = time.localtime(now)
    seconds = local.tm_hour * 3600 + local.tm_min * 60 + local.tm_sec
    start = now - (seconds - first) % DAY
    # Skip start times GNOME would read differently, when an hour repeats.
    while time.mktime(time.localtime(start)[:8] + (-1,)) != start:
        start -= DAY
    return start


def render(entries, transition, paths, now=None):
    """Return slideshow XML. `paths` maps an image to its absolute path."""
    start = time.localtime(start_epoch(entries[0][0], now))
    names = ('year', 'month', 'day', 'hour', 'minute', 'second')
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<background>', '  <starttime>']
    lines += [f'    <{name}>{value}</{name}>' for name, value in zip(names, start)]
    lines.append('  </starttime>')
    for slide in slides(entries, transition):
        if slide[0] == 'static':
            lines += ['  <static>',
                      f'    <duration>{slide[1]}.0</duration>',
                      f'    <file>{escape(paths[slide[2]])}</file>',
                      '  </static>']
        else:
            lines += ['  <transition type="overlay">',
                      f'    <duration>{slide[1]}.0</duration>',
                      f'    <from>{escape(paths[slide[2]])}</from>',
                      f'    <to>{escape(paths[slide[3]])}</to>',
                      '  </transition>']
    lines += ['</background>', '']
    return '\n'.join(lines)
