"""Sun position, and choosing images by it.

macOS places sun-based wallpapers using the user's location. The system time
zone gives a good enough position without asking for location access.
"""

import math
import os
import re
import time
from datetime import datetime, timedelta, timezone

_ZONEINFO = '/usr/share/zoneinfo'
# Flatpak keeps this up to date, unlike /etc/localtime in the sandbox.
_HOST_ZONE = '/run/host/monitor/timezone'
_STEP = 5  # minutes


def sun_position(when, latitude, longitude):
    """Return (altitude, azimuth) in degrees; azimuth is clockwise from north."""
    days = (when - datetime(2000, 1, 1, 12, tzinfo=timezone.utc)).total_seconds() / 86400
    mean_longitude = 280.460 + 0.9856474 * days
    anomaly = math.radians(357.528 + 0.9856003 * days)
    ecliptic = math.radians(
        mean_longitude + 1.915 * math.sin(anomaly) + 0.020 * math.sin(2 * anomaly))
    obliquity = math.radians(23.439 - 0.0000004 * days)

    ascension = math.atan2(math.cos(obliquity) * math.sin(ecliptic), math.cos(ecliptic))
    declination = math.asin(math.sin(obliquity) * math.sin(ecliptic))
    sidereal = math.radians(280.46061837 + 360.98564736629 * days + longitude)
    hour_angle = sidereal - ascension
    phi = math.radians(latitude)

    altitude = math.asin(
        math.sin(phi) * math.sin(declination) +
        math.cos(phi) * math.cos(declination) * math.cos(hour_angle))
    azimuth = math.atan2(
        -math.sin(hour_angle) * math.cos(declination),
        math.cos(phi) * math.sin(declination) -
        math.sin(phi) * math.cos(declination) * math.cos(hour_angle))
    return math.degrees(altitude), math.degrees(azimuth) % 360


def vector(altitude, azimuth):
    """Return the direction as x, y, z. Works for latitude and longitude too."""
    a, z = math.radians(altitude), math.radians(azimuth)
    return math.cos(a) * math.cos(z), math.cos(a) * math.sin(z), math.sin(a)


def day_entries(entries, latitude, longitude, midnight):
    """Turn [altitude, azimuth, image] into [seconds, image] for one day.

    `midnight` is when the day starts: a naive local time, or one with a ZoneInfo.
    """
    targets = [(vector(a, z), image) for a, z, image in entries]
    result = []
    for minute in range(0, 24 * 60, _STEP):
        # Wall-clock arithmetic, so times are right on days clocks change.
        when = (midnight + timedelta(minutes=minute)).astimezone(timezone.utc)
        sun = vector(*sun_position(when, latitude, longitude))
        image = max(targets, key=lambda t: sum(x * y for x, y in zip(sun, t[0])))[1]
        if not result or result[-1][1] != image:
            result.append([minute * 60, image])
    if len(result) > 1 and result[0][1] == result[-1][1]:
        result.pop(0)  # the last image simply carries on past midnight
    return result


def _host_zone():
    """Return the time zone outside the Flatpak sandbox, or None."""
    try:
        with open(_HOST_ZONE, encoding='utf-8') as file:
            zone = file.read().strip()
    except (OSError, ValueError):
        return None
    known = re.fullmatch(r'\w[\w+-]*(/\w[\w+-]*)*', zone, re.ASCII) and \
        os.path.isfile(os.path.join(_ZONEINFO, zone))
    return zone if known else None


def follow_zone():
    """Make local times follow the system's time zone, which may have changed."""
    zone = _host_zone()
    if zone:
        os.environ['TZ'] = zone
    time.tzset()


def zone_name():
    """Return the system time zone, such as Europe/Oslo, or None."""
    zone = _host_zone()
    if zone:
        return zone
    path = os.path.realpath('/etc/localtime')
    return path.split('/zoneinfo/', 1)[1] if '/zoneinfo/' in path else None


def _parse_coordinates(text):
    def degrees(part, width):
        sign = -1 if part[0] == '-' else 1
        digits = part[1:].ljust(width + 4, '0')
        return sign * (int(digits[:width]) + int(digits[width:width + 2]) / 60 +
                       int(digits[width + 2:width + 4]) / 3600)

    latitude, longitude = re.fullmatch(r'([+-]\d+)([+-]\d+)', text).groups()
    return degrees(latitude, 2), degrees(longitude, 3)


def _zone_table():
    table = {}
    for name in ('zone1970.tab', 'zone.tab'):  # zone.tab is the more specific
        try:
            with open(os.path.join(_ZONEINFO, name), encoding='utf-8') as file:
                for line in file:
                    if not line.startswith('#'):
                        parts = line.rstrip('\n').split('\t')
                        table[parts[2]] = parts[1]
        except OSError:
            pass
    return table


def resolve_alias(zone):
    """Return the current name of a time zone that has an old one, or None."""
    try:
        with open(os.path.join(_ZONEINFO, 'tzdata.zi'), encoding='utf-8') as file:
            for line in file:
                parts = line.split()
                if len(parts) == 3 and parts[0] == 'L' and parts[2] == zone:
                    return parts[1]
    except OSError:
        pass
    return None


def chosen_place(settings):
    """Return the (latitude, longitude) from the settings, or None for the time zone's."""
    if settings.get_string('location-source') == 'time-zone':
        return None
    latitude, longitude = settings.get_value('location').unpack()
    # Also false for values that aren't numbers.
    valid = -90 <= latitude <= 90 and -180 <= longitude <= 180
    return (latitude, longitude) if valid else None


def coordinates(zone=None):
    """Return the (latitude, longitude) of a time zone's main city."""
    zone = zone or zone_name()
    table = _zone_table()
    text = table.get(zone) or table.get(resolve_alias(zone))
    if text:
        return _parse_coordinates(text)
    # Zones such as UTC have no city. Match the clock at a middling latitude.
    offset = datetime.now().astimezone().utcoffset()
    return 40.0, offset.total_seconds() / 240
