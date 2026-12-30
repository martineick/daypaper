import base64
import ctypes
import io
import json
import os
import plistlib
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

from gi.repository import GLib  # noqa: E402

from daypaper import convert, day, heif, library, metadata, previews, solar, worker  # noqa: E402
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

    def test_malformed_plists(self):
        for plist in (b'<?xml version="1.0"?><plist><dict>', b'<?xml version="1.0"?><plist></x>',
                      b'<?xml version="1.0"?><plist version="1.0"><date>x</date></plist>',
                      b'<?xml version="1.0" encoding="none"?><plist/>'):
            packet = b'apple_desktop:solar="' + base64.b64encode(plist) + b'"'
            self.assertEqual(metadata.read_schedule(packet, 3).kind, metadata.EVEN)
            # What can be read is still used.
            self.assertEqual(metadata.read_schedule(packet + xmp('h24', CLOCK), 3).kind,
                             metadata.CLOCK)

    def test_angles_that_are_not_finite(self):
        for key in ('a', 'z'):
            for wrong in ('inf', '-inf', 'nan'):
                data = plistlib.loads(plistlib.dumps(SOLAR))
                data['si'][1][key] = float(wrong)
                schedule = metadata.read_schedule(xmp('solar', data), 4)
                self.assertEqual(schedule.kind, metadata.EVEN)
                self.assertEqual(day.image_now(schedule, datetime(2026, 1, 1, 1)), 0)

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

    def test_chosen_place(self):
        schedule = metadata.read_schedule(xmp('solar', SOLAR), 4)
        moment = datetime(2026, 6, 21, 12)
        with TimeZone('Europe/Oslo'):
            north, south = (day.day_entries(schedule, moment, place)
                            for place in ((59.9, 10.8), (-59.9, 10.8)))
            self.assertEqual(north, day.day_entries(schedule, moment, (59.9, 10.8)))
            self.assertNotEqual(north, south)
            self.assertEqual(day.mix_now(schedule, moment, False, (0, -169.2))[0], 0)  # night

    def test_place_from_settings(self):
        def place(source, *values):
            settings = mock.Mock()
            settings.get_string.return_value = source
            settings.get_value.return_value.unpack.return_value = values
            return solar.chosen_place(settings)
        self.assertIsNone(place('time-zone', 59.9, 10.8))
        for source in ('automatic', 'manual'):
            self.assertEqual(place(source, 59.9, 10.8), (59.9, 10.8))
            self.assertEqual(place(source, -90.0, 180.0), (-90.0, 180.0))
            for wrong in ((91.0, 0.0), (0.0, -181.0), (float('nan'), 0.0), (0.0, float('inf'))):
                self.assertIsNone(place(source, *wrong))

    def test_new_time_zone(self):
        moment = datetime(2026, 1, 15, 11, 30, tzinfo=timezone.utc).timestamp()
        for zone, image in (('Europe/London', 0), ('Europe/Oslo', 1), ('America/New_York', 0),
                            ('America/Los_Angeles', 2)):
            with TimeZone(zone):
                self.assertEqual(
                    day.image_now(self.clock, datetime.fromtimestamp(moment)), image, zone)

    def test_mix(self):
        entries = [[6 * 3600, 0], [12 * 3600, 1]]

        def mix(hour, minute, second=0):
            return day.mix_at(entries, hour * 3600 + minute * 60 + second)
        self.assertEqual(mix(6, 0), (0, 1, 0))
        self.assertEqual(mix(11, 45), (0, 1, 0))
        self.assertEqual(mix(11, 47, 59), (0, 1, 0))
        self.assertEqual(mix(11, 48), (0, 1, 3 / 15))
        self.assertEqual(mix(11, 50, 59), (0, 1, 3 / 15))
        self.assertEqual(mix(11, 59, 59), (0, 1, 12 / 15))
        self.assertEqual(mix(12, 0), (1, 0, 0))
        self.assertEqual(mix(5, 50), (1, 0, 3 / 15))  # carried over from yesterday
        self.assertEqual(day.mix_at([[0, 0], [43200, 1]], 86399), (1, 0, 12 / 15))
        self.assertEqual(day.mix_at([[0, 3]], 100), (3, 3, 0))

    def test_mix_steps(self):
        entries = [[0, 0], [43200, 1]]

        def fade(**step):
            fractions = {day.mix_at(entries, s, **step)[2] for s in range(42000, 43200)}
            return sorted(fractions - {0})
        self.assertEqual(fade(), [n / 15 for n in (3, 6, 9, 12)])
        self.assertEqual(fade(step=60), [n / 15 for n in range(1, 15)])

    def test_mix_can_be_longer(self):
        entries = [[0, 0], [43200, 1], [46800, 2]]
        self.assertEqual(day.mix_at(entries, 43200 - 1800, 3600), (0, 1, 0.5))
        self.assertEqual(day.mix_at(entries, 46800 - 900, 3600), (1, 2, 0.5))  # half the hour

    def test_few_images(self):
        def through_the_day(schedule):
            shown = [day.mix_now(schedule, datetime(2026, 3, 20, minute // 60, minute % 60),
                                 False, (59.9, 10.8)) for minute in range(24 * 60)]
            return {image for image, _next, _part in shown}, sum(part > 0 for *_i, part in shown)

        for count in (2, 3, 4):
            every = set(range(count))
            clock = metadata.read_schedule(
                xmp('h24', {'ti': [{'t': i / count, 'i': i} for i in every]}), count)
            self.assertEqual(clock.kind, metadata.CLOCK)
            self.assertEqual(through_the_day(clock), (every, 12 * count))
            solar_kind = metadata.read_schedule(xmp('solar', {'si': SOLAR['si'][:count]}), count)
            self.assertEqual(solar_kind.kind, metadata.SOLAR)
            noon = datetime(2026, 3, 20, 12)
            entries = day.day_entries(solar_kind, noon, (59.9, 10.8))
            self.assertEqual({image for _start, image in entries}, every)
            before = datetime(2026, 3, 20) + timedelta(seconds=entries[-1][0] - 300)
            self.assertGreater(day.mix_now(solar_kind, before, False, (59.9, 10.8))[2], 0)
            even = metadata.read_schedule(b'', count)
            self.assertEqual(even.kind, metadata.EVEN)
            self.assertEqual(through_the_day(even), (every, 0))
        style = metadata.read_schedule(xmp('apr', {'l': 0, 'd': 1}), 2)
        self.assertEqual(through_the_day(style), ({0}, 0))
        self.assertEqual(day.image_now(style, dark=True), 1)
        self.assertEqual(through_the_day(metadata.read_schedule(b'', 1)), ({0}, 0))

    def test_mix_takes_at_most_half_the_time(self):
        entries = [[0, 0], [600, 1], [1200, 2]]
        self.assertEqual([day.mix_at(entries, 600 + 60 * m)[2] for m in range(10)],
                         [0, 0, 0, 0, 0, 0, 0, 0, 0.6, 0.6])
        self.assertEqual([day.mix_at(entries, 600 + 60 * m, step=60)[2] for m in range(10)],
                         [0, 0, 0, 0, 0, 0, 0.2, 0.4, 0.6, 0.8])
        tiny = [[0, 0], [30, 1], [60, 2]]
        self.assertEqual({day.mix_at(tiny, s)[2] for s in range(60)}, {0})

    def test_mix_shows_the_same_image_as_image_at(self):
        for entries in ([[0, 0], [43200, 1]], [[3600, 2], [7200, 0], [80000, 1]]):
            for second in range(0, 86400, 37):
                image, _next, fraction = day.mix_at(entries, second)
                self.assertEqual(image, day.image_at(entries, second))
                self.assertTrue(0 <= fraction < 1)

    def test_mix_when_the_clock_changes(self):
        with TimeZone('Europe/Oslo'):
            for date in ((2026, 3, 29), (2026, 10, 25)):
                self.assertEqual(day.mix_now(self.clock, datetime(*date, 11, 50)),
                                 (0, 1, 3 / 15))

    def test_only_scheduled_images_mix(self):
        even = metadata.read_schedule(b'', 2)
        self.assertEqual(day.mix_now(even, datetime(2026, 1, 1, 11, 55)), (0, 0, 0))
        style = metadata.read_schedule(xmp('apr', {'l': 1, 'd': 0}), 2)
        self.assertEqual(day.mix_now(style, dark=True), (0, 0, 0))

    def test_light_and_dark(self):
        schedule = metadata.read_schedule(xmp('apr', {'l': 1, 'd': 0}), 2)
        self.assertEqual(day.image_now(schedule), 1)
        self.assertEqual(day.image_now(schedule, dark=True), 0)
        self.assertEqual(day.image_now(metadata.Schedule(metadata.SINGLE), dark=True), 0)


class FakeWorker:
    """Makes missing previews at once, as many times as it is told to run."""
    runs = []

    def __init__(self, arguments, callback):
        self.folder, self.callback = arguments[-1], callback
        FakeWorker.runs.append(self)

    def run(self, content='good'):
        self.callback({'event': 'info', 'schedule': {}})
        for index in range(2):
            path = os.path.join(self.folder, f'{index}.jpg')
            if not os.path.exists(path):
                with open(path, 'w') as file:
                    file.write(content)
            self.callback({'event': 'image', 'index': index, 'path': path})
        self.callback({'event': 'done'})


class Loading(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder, self.events = folder.name, []
        FakeWorker.runs = []
        patch = mock.patch.object(previews, 'Worker', FakeWorker)
        patch.start()
        self.addCleanup(patch.stop)
        previews.Loader(['preview', 'x', self.folder], self.load,
                        lambda event: self.events.append((event['event'], event.get('picture'))))

    def load(self, path):
        with open(path) as file:
            text = file.read()
        if text != 'good':
            raise GLib.Error('damaged')
        return os.path.basename(path)

    def damage(self, index):
        with open(os.path.join(self.folder, f'{index}.jpg'), 'w') as file:
            file.write('bad')

    def test_makes_a_damaged_preview_again(self):
        self.damage(0)
        FakeWorker.runs[0].run()
        self.assertEqual(self.events, [('info', None), ('image', '1.jpg')])
        FakeWorker.runs[1].run()
        self.assertEqual(self.events[2:], [('image', '0.jpg'), ('done', None)])
        self.assertEqual(len(FakeWorker.runs), 2)

    def test_gives_up_after_the_second_time(self):
        self.damage(0)
        for run in range(2):
            FakeWorker.runs[run].run('bad')
        self.assertEqual(self.events, [('info', None), ('error', None)])
        self.assertEqual(len(FakeWorker.runs), 2)

    def test_nothing_damaged(self):
        FakeWorker.runs[0].run()
        self.assertEqual(self.events, [('info', None), ('image', '0.jpg'), ('image', '1.jpg'),
                                       ('done', None)])
        self.assertEqual(len(FakeWorker.runs), 1)


class Starting(unittest.TestCase):
    """The converter as a process of its own."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name

    def run_worker(self):
        events, loop = [], GLib.MainLoop()

        def on_event(event):
            events.append(event)
            loop.quit()
        worker.Worker(['thumbnails'], on_event)
        timer = GLib.timeout_add_seconds(20, loop.quit)
        loop.run()
        if events:
            GLib.source_remove(timer)
        return events

    def test_ignores_modules_in_the_current_folder(self):
        with open(os.path.join(self.folder, 'json.py'), 'w') as file:
            file.write('raise SystemExit')
        self.addCleanup(os.chdir, os.getcwd())
        path = [os.path.abspath(entry) for entry in sys.path]
        os.chdir(self.folder)
        with mock.patch.object(sys, 'path', path):
            self.assertEqual(self.run_worker(), [{'event': 'done'}])

    def test_half_a_line(self):
        program = os.path.join(self.folder, 'python')
        with open(program, 'w') as file:
            file.write('#!/bin/sh\nprintf \'{"event": "ima\'\n')
        os.chmod(program, 0o755)
        with mock.patch.object(sys, 'executable', program):
            self.assertEqual(self.run_worker(), [{'event': 'error', 'code': 'crashed'}])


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
        self.assertEqual(day.image_now(wallpaper.schedule, datetime(2026, 1, 1, 13)), 1)
        wallpaper.delete()
        self.assertEqual(library.wallpapers(), [])
        self.assertIsNone(library.find(wallpaper.id))
        self.assertIsNone(library.find(''))

    def test_thumbnails(self):
        from PIL import Image
        self.make(self.colours, xmp('h24', CLOCK))
        with mock.patch.object(convert, '_THUMBNAIL_WIDTH', 40):
            self.run_worker('convert', self.path, self.folder, 'original')
            names = [library.thumbnail_name(index) for index in range(3)]
            made = [os.path.join(self.folder, name) for name in names]
            images = [os.path.join(self.folder, f'{index + 1:02}.jpg') for index in range(3)]

            def check():
                for path, colour in zip(made, self.colours):
                    with Image.open(path) as image:
                        self.assertEqual(image.width, 40)
                        for got, wanted in zip(image.getpixel((20, 10)), colour):
                            self.assertAlmostEqual(got, wanted, delta=8)
            check()
            # For older wallpapers. One that can't be made doesn't stop the others.
            for path in made:
                os.unlink(path)
            pairs = [path for pair in zip(images, made) for path in pair]
            self.assertEqual(
                self.run_worker('thumbnails', 'missing.jpg', os.path.join(self.folder, 'x.jpg'),
                                *pairs), (0, [{'event': 'done'}]))
            check()
        self.assertFalse(os.path.exists(os.path.join(self.folder, 'x.jpg')))

    def test_interrupted_while_storing(self):
        for step in ('daypaper.library.write', 'os.rename', 'os.chmod'):
            folder = library.partial_folder()
            with mock.patch(step, side_effect=KeyboardInterrupt), \
                    self.assertRaises(KeyboardInterrupt):
                library.add(folder, 'Test', ['x', 1], Day.clock, {'0': '01.jpg'})
            library.clean_up()
            self.assertEqual(os.listdir(library._root()), [], step)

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

    def test_skips_damaged_wallpapers(self):
        folder = os.path.join(library._root(), 'damaged')
        os.makedirs(folder)
        self.addCleanup(shutil.rmtree, folder)
        good = {'name': 'x', 'source': ['x', 1], 'schedule': Day.clock.to_dict(),
                'images': {'0': '01.jpg', '1': '02.jpg', '2': '03.jpg'}}
        open(os.path.join(folder, 'thumbnail.jpg'), 'w').close()
        empty = metadata.Schedule(metadata.CLOCK).to_dict()
        for change, usable in (({}, True), ([], False), (None, False), ({'images': []}, False),
                               ({'schedule': 'x'}, False), ({'schedule': empty}, False),
                               ({'images': {'0': '01.jpg'}}, False), ({'name': 5}, False),
                               ({'images': dict.fromkeys('012', '../x.jpg')}, False)):
            data = good | change if isinstance(change, dict) else change
            with open(os.path.join(folder, 'info.json'), 'w') as file:
                json.dump(data, file)
            self.assertEqual(library.find('damaged') is not None, usable, change)
            self.assertEqual(len(library.wallpapers()), usable, change)

    def test_missing_file(self):
        code, events = self.run_worker('preview', self.path, self.folder)
        self.assertEqual((code, events[-1]['code']), (1, 'write'))

    def test_disk_full(self):
        self.make(self.colours)
        with mock.patch('PIL.Image.Image.save', side_effect=OSError(28, 'full')):
            code, events = self.run_worker('preview', self.path, self.folder)
        self.assertEqual((code, events[-1]['code']), (1, 'disk-full'))

    def test_preview_is_kept(self):
        self.make(self.colours, xmp('h24', CLOCK))
        folder = os.path.join(self.folder, 'previews')
        os.mkdir(folder)
        code, first = self.run_worker('preview', self.path, folder)
        self.assertEqual(code, 0)
        self.assertEqual(sorted(e['index'] for e in first if e['event'] == 'image'), [0, 1, 2])
        self.assertEqual(sorted(os.listdir(folder)), ['0.jpg', '1.jpg', '2.jpg', 'info.json'])
        with mock.patch.object(HeifFile, 'decode', side_effect=AssertionError):
            self.assertEqual(self.run_worker('preview', self.path, folder), (0, first))
        # Carries on where it was stopped, and recovers from a broken file.
        os.unlink(os.path.join(folder, '1.jpg'))
        with open(os.path.join(folder, 'info.json'), 'w') as file:
            file.write('{')
        with mock.patch.object(HeifFile, 'decode', autospec=True,
                               side_effect=HeifFile.decode) as decode:
            _code, events = self.run_worker('preview', self.path, folder)
        self.assertEqual([call.args[1] for call in decode.call_args_list], [1])
        self.assertEqual(events[-1], {'event': 'done'})
        self.assertEqual({e['index'] for e in events if e['event'] == 'image'}, {0, 1, 2})

    def test_preview_of_a_stored_wallpaper(self):
        self.make(self.colours, xmp('h24', CLOCK))
        stored, folder = (os.path.join(self.folder, name) for name in ('stored', 'previews'))
        os.mkdir(stored)
        os.mkdir(folder)
        _code, events = self.run_worker('convert', self.path, stored, 'original')
        with open(os.path.join(stored, 'info.json'), 'w') as file:
            json.dump({'schedule': events[-1]['schedule'], 'images': events[-1]['images']}, file)
        with mock.patch.object(convert, '_PREVIEW_WIDTH', 40):
            code, first = self.run_worker('preview-stored', stored, folder)
        self.assertEqual(code, 0)
        self.assertEqual(first[0]['schedule'], events[-1]['schedule'])
        shown = {e['index']: e['path'] for e in first if e['event'] == 'image'}
        self.assertEqual(set(shown), {0, 1, 2})
        from PIL import Image
        for index, colour in enumerate(self.colours):
            with Image.open(shown[index]) as image:
                self.assertEqual(image.width, 40)
                for got, wanted in zip(image.getpixel((20, 10)), colour):
                    self.assertAlmostEqual(got, wanted, delta=8)
        # Kept for the next time, and a missing image is reported.
        os.unlink(os.path.join(stored, '02.jpg'))
        self.assertEqual(self.run_worker('preview-stored', stored, folder), (0, first))
        os.unlink(shown[1])
        code, events = self.run_worker('preview-stored', stored, folder)
        self.assertEqual((code, events[-1]['code']), (1, 'damaged'))
        os.unlink(os.path.join(stored, 'info.json'))
        code, events = self.run_worker('preview-stored', stored, folder)
        self.assertEqual((code, events[-1]['code']), (1, 'damaged'))

    def test_preview_folders(self):
        with mock.patch.object(previews, '_root', return_value=os.path.join(self.folder, 'c')):
            def add(name, text='x'):
                path = os.path.join(self.folder, name)
                with open(path, 'w') as file:
                    file.write(text)
                return path
            first = previews.folder(add('a'))
            self.assertEqual(previews.folder(os.path.join(self.folder, 'a')), first)
            self.assertNotEqual(previews.folder(add('a', 'changed')), first)
            for number in range(10):
                newest = previews.folder(add(f'n{number}'))
            self.assertEqual(len(os.listdir(os.path.join(self.folder, 'c'))), 8)
            self.assertTrue(os.path.isdir(newest) and not os.path.exists(first))

    def test_starts_with_the_image_needed_now(self):
        self.make(self.colours, xmp('h24', CLOCK))
        for first, order in (('1', [1, 2, 0]), ('0', [0, 1, 2]), ('9', [0, 1, 2])):
            _code, events = self.run_worker('convert', self.path, self.folder, 'original', first)
            progress = [e for e in events if e['event'] == 'progress']
            self.assertEqual([e['index'] for e in progress], order)
            self.assertEqual([e['done'] for e in progress], [1, 2, 3])
            self.assertTrue(all(os.path.exists(e['path']) for e in progress))
            self.assertEqual(events[-1]['images'], {'0': '01.jpg', '1': '02.jpg', '2': '03.jpg'})

    def test_a_damaged_image_stops_the_conversion(self):
        self.make(self.colours, xmp('h24', CLOCK))
        with mock.patch.object(HeifFile, 'decode', side_effect=HeifError('damaged')):
            code, events = self.run_worker('convert', self.path, self.folder, 'original')
        self.assertEqual((code, events[-1]['code']), (1, 'damaged'))

    def needs_limits(self):
        if not hasattr(heif._load(), 'heif_context_get_security_limits'):
            self.skipTest('libheif is older than 1.19')

    def test_raises_limits_but_keeps_some(self):
        self.needs_limits()
        self.make(self.colours)
        real = heif._load()

        class Strict:
            """Allows two items by default, rather than 1000."""
            def __getattr__(self, name):
                return getattr(real, name)

            def heif_context_alloc(self):
                context = real.heif_context_alloc()
                get_limits = real.heif_context_get_security_limits
                get_limits.restype = ctypes.POINTER(heif._Limits)
                get_limits.argtypes = [ctypes.c_void_p]
                get_limits(context).contents.max_items = 2
                return context
        with mock.patch.object(heif, '_load', Strict):
            with HeifFile(self.path) as file:
                self.assertEqual(len(file), 3)
                self.assertAlmostEqual(file.decode(0).getpixel((9, 9))[0], 200, delta=6)
            with mock.patch.dict(heif._RAISED, max_items=2), \
                    self.assertRaises(HeifError) as caught:
                HeifFile(self.path)
        self.assertEqual(caught.exception.code, 'damaged')

    def test_limits_with_an_old_libheif(self):
        self.make(self.colours)
        real = heif._load()

        class Old:
            def __getattr__(self, name):
                if 'security_limits' in name:
                    raise AttributeError(name)
                return getattr(real, name)
        opened = HeifFile._open

        def limited(*args, **kwargs):
            error = opened(*args, **kwargs)
            error.code = 6
            return error
        with mock.patch.object(heif, '_load', Old), \
                mock.patch.object(HeifFile, '_open', limited), \
                self.assertRaises(HeifError) as caught:
            HeifFile(self.path)
        self.assertEqual(caught.exception.code, 'damaged')

    def test_raises_limits_whatever_the_error_code(self):
        self.needs_limits()
        self.make(self.colours)
        real, codes = HeifFile._open, []

        def limited(file, path, raise_limits=False):
            error = real(file, path, raise_limits)
            if not raise_limits:
                error.code, error.subcode = codes[-1]
            return error
        for code in ((6, 0), (2, 1000)):
            codes.append(code)
            with mock.patch.object(HeifFile, '_open', limited), HeifFile(self.path) as file:
                self.assertEqual(len(file), 3)

    def test_two_or_four_images(self):
        for count in (2, 4):
            self.make([(60 * n, 90, 90) for n in range(count)])
            _code, events = self.run_worker('preview', self.path, tempfile.mkdtemp(dir=self.folder))
            schedule = metadata.Schedule.from_dict(events[0]['schedule'])
            self.assertEqual(schedule.kind, metadata.EVEN)
            self.assertEqual([day.image_now(schedule, datetime(2026, 1, 1, hour))
                              for hour in (1, 11, 13, 23)],
                             [0, 0, 1, 1] if count == 2 else [0, 1, 2, 3])

    def flat(self, name, colour, size=(80, 45)):
        from PIL import Image
        path = os.path.join(self.folder, name)
        Image.new('RGB', size, colour).save(path, quality=95)
        return path

    def test_blend(self):
        from PIL import Image
        first, second = self.flat('1.jpg', (200, 0, 100)), self.flat('2.jpg', (0, 200, 100))
        target = os.path.join(self.folder, 'mix.jpg')
        self.assertEqual(self.run_worker('blend', first, second, '0.25', target),
                         (0, [{'event': 'done'}]))
        with Image.open(target) as image:
            for got, expected in zip(image.getpixel((40, 20)), (150, 50, 100)):
                self.assertAlmostEqual(got, expected, delta=4)

    def test_blend_failures_leave_nothing_behind(self):
        first, second = self.flat('1.jpg', 'red'), self.flat('2.jpg', 'blue')
        other = self.flat('3.jpg', 'blue', (40, 40))
        target, before = os.path.join(self.folder, 'mix.jpg'), sorted(os.listdir(self.folder))
        _code, events = self.run_worker('blend', first, other, '0.5', target)
        self.assertEqual(events[-1]['code'], 'size')
        _code, events = self.run_worker('blend', first, 'missing.jpg', '0.5', target)
        self.assertEqual(events[-1]['code'], 'write')
        with mock.patch('PIL.Image.Image.save', side_effect=OSError(28, 'full')):
            _code, events = self.run_worker('blend', first, second, '0.5', target)
        self.assertEqual(events[-1]['code'], 'disk-full')
        self.assertEqual(sorted(os.listdir(self.folder)), before)

    def test_scale(self):
        self.assertEqual(convert.cover_scale((5428, 3840), [(2560, 1440)]), 2560 / 5428)
        self.assertEqual(convert.cover_scale((1000, 1000), [(2560, 1440)]), 1)
        self.assertEqual(convert.cover_scale((1000, 1000), []), 1)


if __name__ == '__main__':
    unittest.main()
