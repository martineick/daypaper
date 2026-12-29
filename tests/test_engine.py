import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from unittest import mock
from zoneinfo import ZoneInfo

_DATA = tempfile.TemporaryDirectory()
os.environ['XDG_DATA_HOME'] = _DATA.name
sys.path.insert(0, os.environ.get('DAYPAPER_PATH', ''))

from daypaper import convert, day, library, metadata, solar  # noqa: E402
from daypaper.heif import HeifError, HeifFile  # noqa: E402

from fixtures import make_heic, xmp  # noqa: E402

CLOCK = {'ti': [{'t': 0.25, 'i': 0}, {'t': 0.5, 'i': 1}, {'t': 0.0, 'i': 2}]}
SOLAR = {'si': [{'a': -40.0, 'z': 0.0, 'i': 0}, {'a': 0.0, 'z': 90.0, 'i': 1},
                {'a': 50.0, 'z': 180.0, 'i': 2}, {'a': 0.0, 'z': 270.0, 'i': 3}],
         'ap': {'l': 2, 'd': 0}}


class TimeZone:
    def __init__(self, name):
        self.name = name

    def __enter__(self):
        self.old = os.environ.get('TZ')
        os.environ['TZ'] = self.name
        time.tzset()

    def __exit__(self, *_):
        if self.old is None:
            del os.environ['TZ']
        else:
            os.environ['TZ'] = self.old
        time.tzset()


class Metadata(unittest.TestCase):
    def test_clock_in_both_forms(self):
        for element in (False, True):
            schedule = metadata.read_schedule(xmp('h24', CLOCK, element), 3)
            self.assertEqual(schedule.kind, metadata.CLOCK)
            self.assertEqual(schedule.entries, [[0, 2], [21600, 0], [43200, 1]])

    def test_solar_and_appearance(self):
        self.assertEqual(metadata.read_schedule(xmp('solar', SOLAR), 4).images, [0, 1, 2, 3])
        schedule = metadata.read_schedule(xmp('apr', {'l': 1, 'd': 0}), 2)
        self.assertEqual((schedule.kind, schedule.light, schedule.dark), ('appearance', 1, 0))

    def test_fallbacks(self):
        self.assertEqual(metadata.read_schedule(b'', 1).kind, metadata.SINGLE)
        self.assertEqual(metadata.read_schedule(b'', 4).entries[1], [21600, 1])
        for broken in (b'apple_desktop:h24="!!!!"', xmp('h24', {'ti': [{'t': 'x'}]}),
                       xmp('h24', {}), xmp('apr', {'l': 0, 'd': 9})):
            self.assertEqual(metadata.read_schedule(broken, 3).kind, metadata.EVEN)

    def test_round_trip(self):
        schedule = metadata.read_schedule(xmp('solar', SOLAR), 4)
        data = json.loads(json.dumps(schedule.to_dict()))
        self.assertEqual(metadata.Schedule.from_dict(data), schedule)


class Solar(unittest.TestCase):
    def test_known_positions(self):
        # At local noon on the equinox the sun stands at 90 minus latitude, due south.
        altitude, azimuth = solar.sun_position(
            datetime(2026, 3, 20, 11, 24, tzinfo=timezone.utc), 59.92, 10.75)
        self.assertAlmostEqual(altitude, 30.1, delta=0.4)
        self.assertAlmostEqual(azimuth, 180, delta=1)
        # Midsummer sunrise in Oslo is 03:54 CEST (altitude -0.83 at the horizon).
        altitude, azimuth = solar.sun_position(
            datetime(2026, 6, 21, 1, 54, tzinfo=timezone.utc), 59.92, 10.75)
        self.assertAlmostEqual(altitude, -0.83, delta=0.4)
        self.assertLess(azimuth, 90)
        # Southern hemisphere: the noon sun is due north.
        altitude, azimuth = solar.sun_position(
            datetime(2026, 12, 21, 1, 54, tzinfo=timezone.utc), -33.87, 151.2)
        self.assertGreater(altitude, 78)
        self.assertLess(min(azimuth, 360 - azimuth), 8)

    def test_coordinates(self):
        latitude, longitude = solar.coordinates('Europe/Oslo')
        self.assertAlmostEqual(latitude, 59.92, places=1)
        self.assertAlmostEqual(longitude, 10.75, places=1)
        self.assertAlmostEqual(solar.coordinates('America/New_York')[1], -74.0, places=1)
        self.assertAlmostEqual(solar.coordinates('Asia/Calcutta')[0], 22.5, places=1)
        self.assertEqual(solar.coordinates('Etc/UTC')[0], 40.0)

    def test_oslo_seasons(self):
        entries = [[s['a'], s['z'], s['i']] for s in SOLAR['si']]
        lengths = {}
        for month in (6, 12):
            entries_today = solar.day_entries(entries, 59.92, 10.75,
                                              datetime(2026, month, 21, tzinfo=ZoneInfo('Europe/Oslo')))
            self.assertEqual(day.image_at(entries_today, 12 * 3600 + 1800), 2)
            self.assertEqual(day.image_at(entries_today, 1800), 0)
            lengths[month] = sum(day.image_at(entries_today, minute * 60) == 0
                                 for minute in range(24 * 60))
        self.assertLess(lengths[6], lengths[12])


class Day(unittest.TestCase):
    clock = metadata.read_schedule(xmp('h24', CLOCK), 3)

    def test_merge(self):
        self.assertEqual(day.merge([[9, 1], [0, 0], [5, 0]]), [[0, 0], [9, 1]])
        self.assertEqual(day.merge([[0, 0], [5, 1], [9, 0]]), [[5, 1], [9, 0]])

    def test_through_the_day(self):
        for hour, image in ((0, 2), (5, 2), (6, 0), (11, 0), (12, 1), (23, 1)):
            self.assertEqual(day.image_now(self.clock, datetime(2026, 1, 15, hour)), image)
        # Before the first entry, yesterday's last image is still showing.
        late = metadata.Schedule(metadata.CLOCK, [[3600, 0], [7200, 1]])
        self.assertEqual(day.image_now(late, datetime(2026, 1, 15, 0, 30)), 1)

    def test_follows_the_clock_when_it_changes(self):
        with TimeZone('Europe/Oslo'):
            for date in ((2026, 3, 29), (2026, 10, 25)):
                start = datetime(*date).timestamp()
                for minute in range(0, 23 * 60, 10):
                    now = datetime.fromtimestamp(start + minute * 60)
                    expected = 2 if now.hour < 6 else 0 if now.hour < 12 else 1
                    self.assertEqual(day.image_now(self.clock, now), expected, now)

    def test_follows_the_sun_when_the_clock_changes(self):
        schedule = metadata.read_schedule(xmp('solar', SOLAR), 4)
        with TimeZone('Europe/Oslo'), \
                mock.patch.object(solar, 'coordinates', return_value=(59.92, 10.75)):
            for date in ((2026, 3, 29), (2026, 10, 25)):
                noon = datetime(*date, 12, 30)
                self.assertEqual(day.image_now(schedule, noon), 2)
                self.assertEqual(day.image_now(schedule, noon - timedelta(hours=12)), 0)

    def test_new_time_zone(self):
        moment = datetime(2026, 1, 15, 11, 30, tzinfo=timezone.utc).timestamp()
        for zone, image in (('Europe/London', 0), ('Europe/Oslo', 1), ('America/New_York', 0),
                            ('America/Los_Angeles', 2)):
            with TimeZone(zone):
                self.assertEqual(
                    day.image_now(self.clock, datetime.fromtimestamp(moment)), image, zone)

    def test_light_and_dark(self):
        schedule = metadata.read_schedule(xmp('apr', {'l': 1, 'd': 0}), 2)
        self.assertEqual(day.image_now(schedule), 1)
        self.assertEqual(day.image_now(schedule, dark=True), 0)
        self.assertEqual(day.image_now(metadata.Schedule(metadata.SINGLE), dark=True), 0)


class Files(unittest.TestCase):
    colours = [(200, 40, 40), (40, 200, 40), (40, 40, 200)]

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.path = os.path.join(self.folder, 'æ test.heic')

    def make(self, *args, **kwargs):
        if not make_heic(self.path, *args, **kwargs):
            self.skipTest('libheif has no HEVC encoder')

    def run_worker(self, *arguments):
        output = io.StringIO()
        with redirect_stdout(output):
            code = convert.main(arguments)
        return code, [json.loads(line) for line in output.getvalue().splitlines()]

    def test_decodes_in_order(self):
        for depth in (8, 10):
            self.make(self.colours, xmp('h24', CLOCK), depth=depth)
            with HeifFile(self.path) as heif:
                self.assertEqual(len(heif), 3)
                self.assertEqual(
                    metadata.read_schedule(heif.xmp(), 3).kind, metadata.CLOCK)
                for index, colour in enumerate(self.colours):
                    pixel = heif.decode(index).getpixel((100, 100))
                    for got, expected in zip(pixel, colour):
                        self.assertAlmostEqual(got, expected, delta=6)

    def test_not_heic(self):
        with open(self.path, 'w') as file:
            file.write('not an image at all, just text')
        with self.assertRaises(HeifError) as caught:
            HeifFile(self.path)
        self.assertEqual(caught.exception.code, 'not-heic')

    def test_convert_and_store(self):
        self.make(self.colours, xmp('h24', CLOCK))
        folder = library.partial_folder()
        code, events = self.run_worker('convert', self.path, folder, '160x90,100x50')
        self.assertEqual(code, 0)
        self.assertEqual(events[-1]['event'], 'done')
        wallpaper = library.add(
            folder, 'Æ <test> & co', ['x.heic', 1],
            metadata.Schedule.from_dict(events[-1]['schedule']), events[-1]['images'])
        from PIL import Image
        with Image.open(wallpaper.image_path(0)) as image:
            self.assertEqual(image.size, (160, 90))
        self.assertEqual([w.id for w in library.wallpapers()], [wallpaper.id])
        self.assertEqual(library.find(wallpaper.id), wallpaper)
        self.assertEqual(wallpaper.path_now(datetime(2026, 1, 1, 13)), wallpaper.image_path(1))
        wallpaper.delete()
        self.assertEqual(library.wallpapers(), [])
        self.assertIsNone(library.find(wallpaper.id))
        self.assertIsNone(library.find(''))

    def test_loads_files_from_version_1_0(self):
        folder = os.path.join(library._root(), 'old')
        os.makedirs(folder)
        self.addCleanup(shutil.rmtree, folder)
        with open(os.path.join(folder, 'info.json'), 'w', encoding='utf-8') as file:
            json.dump({'name': 'Old', 'source': ['old.heic', 1],
                       'schedule': Day.clock.to_dict(),
                       'images': {'0': '01.jpg', '1': '02.jpg', '2': '03.jpg'},
                       'transition': 'short', 'signature': '[]',
                       'slideshow': 'wallpaper-0.xml'}, file)
        self.assertEqual(library.find('old').images[2], '03.jpg')

    def test_disk_full(self):
        self.make(self.colours)
        with mock.patch('PIL.Image.Image.save', side_effect=OSError(28, 'full')):
            code, events = self.run_worker('preview', self.path, self.folder)
        self.assertEqual((code, events[-1]['code']), (1, 'disk-full'))

    def test_scale(self):
        self.assertEqual(convert.cover_scale((5428, 3840), [(2560, 1440)]), 2560 / 5428)
        self.assertEqual(convert.cover_scale((1000, 1000), [(2560, 1440)]), 1)
        self.assertEqual(convert.cover_scale((1000, 1000), []), 1)


if __name__ == '__main__':
    unittest.main()
