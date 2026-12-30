"""Works out which image belongs to which time of day."""

from datetime import datetime

from . import metadata, solar

BLEND = 15 * 60  # seconds before a change in which the next image fades in
STEP = 3 * 60  # seconds between steps of the fade, each of which starts a process


def day_entries(schedule, now=None, place=None):
    """Return today's sorted [seconds since midnight, image] list.

    `place` is a (latitude, longitude), by default that of the time zone.
    """
    if schedule.kind == metadata.SOLAR:
        now = now or datetime.now()
        # Keep the zone rather than a fixed offset, so DST days come out right.
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        return solar.day_entries(schedule.entries, *(place or solar.coordinates()), midnight)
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


def mix_at(entries, seconds, blend=BLEND, step=STEP):
    """Return (image, next image, how much of the next one shows, from 0 to 1).

    `blend` is how many seconds before a change it starts, at most half the time
    between two changes. It moves in whole steps of `step` seconds from there, as
    the desktop picture does.
    """
    if len(entries) < 2:
        return entries[0][1], entries[0][1], 0
    position = max((i for i, entry in enumerate(entries) if entry[0] <= seconds), default=-1)
    start, image = entries[position]
    end, following = entries[(position + 1) % len(entries)]
    duration = min(blend, (end - start) % 86400 / 2)
    elapsed = (duration - (end - seconds) % 86400) // step * step
    return image, following, max(0, elapsed / duration)


def mix_now(schedule, now=None, dark=False, place=None):
    """Return what mix_at does, for a schedule at a local time."""
    # Images without a schedule may have nothing in common, so they aren't mixed.
    if schedule.kind not in (metadata.CLOCK, metadata.SOLAR):
        image = image_now(schedule, now, dark)
        return image, image, 0
    now = now or datetime.now()
    return mix_at(day_entries(schedule, now, place), _seconds(now))


def _seconds(now):
    return now.hour * 3600 + now.minute * 60 + now.second


def image_now(schedule, now=None, dark=False):
    """Return the image a schedule calls for at a local time."""
    if schedule.kind == metadata.APPEARANCE:
        return schedule.dark if dark else schedule.light
    if schedule.kind == metadata.SINGLE:
        return 0
    now = now or datetime.now()
    return image_at(day_entries(schedule, now), _seconds(now))
