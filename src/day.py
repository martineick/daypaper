"""Works out which image belongs to which time of day."""

from datetime import datetime

from . import metadata, solar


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


def image_now(schedule, now=None, dark=False):
    """Return the image a schedule calls for at a local time."""
    if schedule.kind == metadata.APPEARANCE:
        return schedule.dark if dark else schedule.light
    if schedule.kind == metadata.SINGLE:
        return 0
    now = now or datetime.now()
    return image_at(day_entries(schedule, now),
                    now.hour * 3600 + now.minute * 60 + now.second)
