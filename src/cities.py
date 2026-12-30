"""The cities to choose a location from. Not used by the background process.

They are sorted by time zone in data/cities, so that those nearby are there at once.
"""

import math
import zipfile

from . import solar


def _read(path, name):
    """Return (label, latitude, longitude, name in plain letters, zone)s."""
    found = []
    try:
        with zipfile.ZipFile(path) as archive:
            for line in archive.read(name).decode().splitlines():
                label, plain, latitude, longitude, *zone = line.split('\t')
                found.append((label, float(latitude), float(longitude), plain, *zone))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return []
    return found


def in_zone(path, zone):
    """Return every city in a time zone, and what that zone is called in the list."""
    for name in (zone, solar.resolve_alias(zone)):
        found = _read(path, name) if name else []
        if found:
            return found, name
    return [], None


def elsewhere(path, zone):
    """Return the larger cities in all other time zones."""
    return [city[:4] for city in _read(path, 'world') if city[4] != zone]


def find(path, place):
    """Return the city at exactly this place in any time zone, or None."""
    wanted = '\t{:.2f}\t{:.2f}\n'.format(*place)
    try:
        with zipfile.ZipFile(path) as archive:
            # Reading all of them as cities would take much longer.
            zones = [name for name in archive.namelist()
                     if wanted.encode() in archive.read(name)]
    except (OSError, zipfile.BadZipFile):
        return None
    return next((city for zone in zones for city in _read(path, zone)
                 if city[1:3] == place), None)


def _closeness(place, city):
    """Return the cosine of the angle between a place and a city, seen from the centre."""
    return sum(x * y for x, y in zip(solar.vector(*place), solar.vector(*city[1:3])))


def nearest(place, cities):
    """Return the city closest to a place, or None."""
    return max(cities, default=None, key=lambda city: _closeness(place, city))


def is_near(place, city):
    """Whether they are within one degree, or about 110 km."""
    return _closeness(place, city) > math.cos(math.radians(1))
