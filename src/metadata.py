"""Reads the schedule Apple stores in dynamic wallpapers."""

import base64
import math
import plistlib
import re
from dataclasses import asdict, dataclass, field

CLOCK = 'clock'            # images tied to a time of day
SOLAR = 'solar'            # images tied to a position of the sun
APPEARANCE = 'appearance'  # one light and one dark image
EVEN = 'even'              # several images without a schedule
SINGLE = 'single'          # an ordinary picture
KINDS = (CLOCK, SOLAR, APPEARANCE, EVEN, SINGLE)


@dataclass
class Schedule:
    kind: str
    # CLOCK and EVEN: [seconds since midnight, image]
    # SOLAR: [altitude, azimuth, image]
    entries: list = field(default_factory=list)
    light: int = 0
    dark: int = 0

    @property
    def images(self):
        """Every image the schedule needs, in file order."""
        if self.kind == APPEARANCE:
            return sorted({self.light, self.dark})
        if self.kind == SINGLE:
            return [0]
        return sorted({entry[-1] for entry in self.entries})

    @property
    def is_dynamic(self):
        """Whether the wallpaper changes during the day."""
        return self.kind in (CLOCK, SOLAR, EVEN)

    @property
    def changes(self):
        """Whether the desktop picture has to be changed now and then."""
        return self.kind != SINGLE

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        return cls(data['kind'], [list(e) for e in data['entries']],
                   data['light'], data['dark'])


def _plists(xmp):
    """Yield (name, plist) for each apple_desktop value, attribute or element."""
    pattern = (rb'apple_desktop:(\w+)\s*=\s*["\']([^"\']+)["\']'
               rb'|<apple_desktop:(\w+)[^>]*>([^<]+)<')
    for match in re.finditer(pattern, xmp):
        name = (match[1] or match[3]).decode()
        try:
            data = plistlib.loads(base64.b64decode(match[2] or match[4]))
        except Exception:  # plistlib lets through whatever its parsers raise
            continue
        if isinstance(data, dict):
            yield name, data


def _parse_clock(data, count):
    entries = {}
    for item in data['ti']:
        index = int(item['i'])
        if 0 <= index < count:
            entries[round(float(item['t']) * 86400) % 86400] = index
    return Schedule(CLOCK, [[t, i] for t, i in sorted(entries.items())])


def _parse_solar(data, count):
    entries = [[float(item['a']), float(item['z']), int(item['i'])]
               for item in data['si'] if 0 <= int(item['i']) < count]
    if not all(math.isfinite(angle) for entry in entries for angle in entry[:2]):
        raise ValueError('not an angle')
    return Schedule(SOLAR, entries)


def _parse_appearance(data, count):
    light, dark = int(data['l']), int(data['d'])
    if not (0 <= light < count and 0 <= dark < count):
        raise ValueError('image out of range')
    return Schedule(APPEARANCE, [], light, dark)


_PARSERS = {'solar': _parse_solar, 'h24': _parse_clock, 'apr': _parse_appearance}


def read_schedule(xmp, count):
    """Return the Schedule for a file with `count` images."""
    if count < 2:
        return Schedule(SINGLE)

    found = {}
    for name, data in _plists(xmp):
        if name not in _PARSERS or name in found:
            continue
        try:
            schedule = _PARSERS[name](data, count)
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if len(schedule.images) > 1:
            found[name] = schedule

    for name in _PARSERS:
        if name in found:
            return found[name]
    return Schedule(EVEN, [[86400 * i // count, i] for i in range(count)])
