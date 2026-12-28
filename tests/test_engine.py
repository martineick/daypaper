import io
import json
import os
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stdout
from datetime import datetime, timezone
from unittest import mock
from zoneinfo import ZoneInfo

_DATA = tempfile.TemporaryDirectory()
os.environ['XDG_DATA_HOME'] = _DATA.name
sys.path.insert(0, os.environ.get('DAYPAPER_PATH', ''))

from daypaper import convert, library, metadata, slideshow, solar  # noqa: E402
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


def shown(xml, when):
    """Follow slideshow XML the way GNOME does; return the image at `when`."""
    root = ET.fromstring(xml.encode())
    parts = [int(root.find('starttime')[i].text) for i in range(6)]
    start = time.mktime((*parts, 0, 0, -1))
    slides = [s for s in root if s.tag != 'starttime']
    total = sum(float(s.find('duration').text) for s in slides)
    position = (when - start) % total
    for slide in slides:
        duration = float(slide.find('duration').text)
        if position < duration:
            return (slide.find('file') if slide.tag == 'static' else slide.find('from')).text
        position -= duration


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
            day = solar.day_entries(entries, 59.92, 10.75,
                                    datetime(2026, month, 21, tzinfo=ZoneInfo('Europe/Oslo')))
            self.assertEqual(slideshow.image_at(day, 12 * 3600 + 1800), 2)
            self.assertEqual(slideshow.image_at(day, 1800), 0)
            night = sum(duration for kind, duration, image, *_ in
                        slideshow.slides(day, slideshow.INSTANT) if image == 0)
            lengths[month] = night
        self.assertLess(lengths[6], lengths[12])


class Slideshow(unittest.TestCase):
    paths = {0: '/a&b/0.jpg', 1: '/a&b/1.jpg', 2: '/a&b/2.jpg'}

    def test_lasts_exactly_a_day(self):
        cases = [[[0, 2], [21600, 0], [43200, 1]], [[100, 0], [200, 1]], [[5, 1]],
                 [[3600 * h, h] for h in range(24)]]
        for entries in cases:
            for transition in ('instant', 'short', 'continuous'):
                slides = slideshow.slides(entries, transition)
                self.assertEqual(sum(s[1] for s in slides), 86400)
                self.assertTrue(all(s[1] > 0 for s in slides))

    def test_merge(self):
        self.assertEqual(slideshow.merge([[9, 1], [0, 0], [5, 0]]), [[9, 1], [0, 0]][::-1])
        self.assertEqual(slideshow.merge([[0, 0], [5, 1], [9, 0]]), [[5, 1], [9, 0]])

    def test_right_image_all_year(self):
        entries = [[0, 2], [21600, 0], [43200, 1]]
        with TimeZone('Europe/Oslo'):
            # Ordinary days, and both days the clocks change, after the change.
            for date in ((2026, 1, 15), (2026, 7, 1), (2026, 3, 29), (2026, 10, 25)):
                now = time.mktime((*date, 4, 5, 0, 0, 0, -1))
                for transition in ('instant', 'short'):
                    xml = slideshow.render(entries, transition, self.paths, now)
                    for hour, image in ((5, 2), (6, 0), (11, 0), (12, 1), (20, 1)):
                        when = time.mktime((*date, hour, 1, 0, 0, 0, -1))
                        self.assertEqual(shown(xml, when), self.paths[image], (date, hour))

    def test_start_in_a_repeated_hour(self):
        with TimeZone('Europe/Oslo'):
            for minute in range(0, 24 * 60, 10):
                now = time.mktime((2026, 10, 25, 0, minute, 0, 0, 0, -1))
                start = slideshow.start_epoch(9000, now)
                self.assertEqual(time.mktime(time.localtime(start)[:8] + (-1,)), start)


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
            metadata.Schedule.from_dict(events[-1]['schedule']), events[-1]['images'], 'short')
        from PIL import Image
        with Image.open(wallpaper.image_path(0)) as image:
            self.assertEqual(image.size, (160, 90))
        self.assertEqual([w.id for w in library.wallpapers()], [wallpaper.id])
        self.assertFalse(library.wallpapers()[0].refresh())
        # A new schedule needs a new path, switched to while both files exist.
        previous, switched = wallpaper.slideshow_path, []
        wallpaper.transition = 'instant'
        self.assertTrue(wallpaper.refresh(
            lambda w: switched.append(os.path.exists(previous) and w.slideshow_path)))
        self.assertEqual(switched, [wallpaper.slideshow_path])
        self.assertNotEqual(wallpaper.slideshow_path, previous)
        self.assertFalse(os.path.exists(previous))
        self.assertEqual(library.wallpapers()[0].slideshow_path, wallpaper.slideshow_path)
        with open(wallpaper._properties_path, encoding='utf-8') as file:
            self.assertIn(wallpaper.slideshow_path, file.read())
        ET.parse(wallpaper.slideshow_path)
        ET.parse(wallpaper._properties_path)
        wallpaper.delete()
        self.assertEqual(library.wallpapers(), [])
        self.assertEqual(os.listdir(library._properties_folder()), [])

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
