"""Tests what is sent to the desktop. Must run under dbus-run-session."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime
from unittest import mock

_DATA = tempfile.TemporaryDirectory()
os.environ |= {'XDG_DATA_HOME': _DATA.name, 'XDG_CONFIG_HOME': _DATA.name,
               'GSETTINGS_BACKEND': 'memory'}
sys.path.insert(0, os.environ.get('DAYPAPER_PATH', ''))

from gi.repository import Gio, GLib  # noqa: E402

from daypaper import background, blend, conversion, library, metadata, portal, solar, wallpaper  # noqa: E402

APP_ID = os.environ['DAYPAPER_APP_ID']
FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fake_portal.py')
CLOCK = metadata.Schedule(metadata.CLOCK, [[0, 0], [43200, 1]])
APPEARANCE = metadata.Schedule(metadata.APPEARANCE, [], 0, 1)
SINGLE = metadata.Schedule(metadata.SINGLE)
MORNING, EVENING = datetime(2026, 1, 1, 9), datetime(2026, 1, 1, 20)


def wait(condition, seconds=5):
    """Run the main loop until something is true."""
    context, expired = GLib.MainContext.default(), []
    source = GLib.timeout_add(int(seconds * 1000), lambda: expired.append(1))
    while not condition() and not expired:
        context.iteration(True)
    if not expired:
        GLib.source_remove(source)
    return not expired


def settle():
    wait(lambda: False, 0.3)


class Case(unittest.TestCase):
    def setUp(self):
        self.settings = Gio.Settings.new(APP_ID)
        for key in ('current', 'earlier', 'blend', 'location', 'location-source'):
            self.settings.reset(key)
        blend.save_shown('')

    def desktop(self, *arguments):
        """Start a fake desktop whose requests end up in self.requests()."""
        process = subprocess.Popen([sys.executable, FAKE, *arguments],
                                   stdout=subprocess.PIPE, text=True)
        self.process = process
        self.assertEqual(json.loads(process.stdout.readline())['method'], 'ready')
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        os.set_blocking(process.stdout.fileno(), False)
        self.log = []

    def requests(self, method='SetWallpaperFile'):
        while line := self.process.stdout.readline():
            self.log.append(json.loads(line))
        return [entry for entry in self.log if entry['method'] == method]

    def kill_desktop(self):
        self.process.kill()
        self.process.wait()

    def blends(self):
        folder = blend._folder()
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else []

    def files(self):
        return [entry['file'] for entry in self.requests()]

    def add_pictures(self, schedule):
        """Add a wallpaper with real pictures, which can be mixed."""
        from PIL import Image
        item = self.add(schedule)
        for index in schedule.images:
            Image.new('RGB', (64, 36), (index * 90, 90, 90)).save(item.image_path(index))
        return item

    def add(self, schedule):
        folder = library.partial_folder()
        names = {index: f'{index}.jpg' for index in schedule.images}
        for name in ('thumbnail.jpg', *names.values()):
            with open(os.path.join(folder, name), 'w') as file:
                file.write(name)
        item = library.add(folder, 'Test', ['x', 1], schedule, names)
        self.addCleanup(item.delete)
        return item


class Applying(Case):
    def apply(self, item):
        results = []
        controller = wallpaper.Controller(APP_ID, self.settings, portal.Portal(APP_ID))
        with mock.patch.object(controller, '_start') as start:
            controller.apply(item, results.append)
            self.assertTrue(wait(lambda: results))
        self.started = start.called
        settle()
        self.assertEqual(len(results), 1)
        return controller, results[0]

    def test_allowed(self):
        self.desktop('allow')
        item = self.add(CLOCK)
        controller, result = self.apply(item)
        self.assertEqual(result, portal.SUCCESS)
        self.assertTrue(self.started and controller.is_active(item))
        request, = self.requests()
        self.assertEqual((request['set_on'], request['preview']), ('background', False))
        request, = self.requests('RequestBackground')
        self.assertEqual((request['autostart'], request['command'][1]), (True, '--background'))
        controller.stop()
        self.assertFalse(controller.is_active(item))
        settle()
        self.assertFalse(self.requests('RequestBackground')[-1]['autostart'])

    def test_refused(self):
        self.desktop('deny')
        item = self.add(CLOCK)
        controller, result = self.apply(item)
        self.assertEqual(result, portal.DENIED)
        self.assertFalse(self.started or controller.is_active(item))

    def test_missing(self):
        self.desktop('missing')
        self.assertEqual(self.apply(self.add(CLOCK))[1], portal.UNAVAILABLE)

    def test_stopped_while_the_picture_is_made(self):
        self.desktop('allow')
        item, results = self.add_pictures(CLOCK), []
        controller = wallpaper.Controller(APP_ID, self.settings, portal.Portal(APP_ID))
        with mock.patch.object(wallpaper, 'datetime') as clock:
            clock.now.return_value = datetime(2026, 1, 1, 11, 50)
            controller.apply(item, results.append)
            controller.stop()
            self.assertTrue(wait(lambda: results))
        self.assertEqual((results, self.files()), ([None], []))
        self.assertFalse(controller.is_active(item))

    def test_stopped_before_the_desktop_answers(self):
        self.desktop('allow')
        item, results = self.add(CLOCK), []
        controller = wallpaper.Controller(APP_ID, self.settings, portal.Portal(APP_ID))
        with mock.patch.object(controller, '_start'):
            controller.apply(item, results.append)
            controller.stop()
            self.assertTrue(wait(lambda: results))
            self.assertEqual(results, [None])
            # The same while the desktop asks about running in the background.
            answers = []
            with mock.patch.object(controller._portal, 'request_background',
                                   lambda _command, _reason, callback: answers.append(callback)):
                controller.apply(item, results.append)
                self.assertTrue(wait(lambda: answers))
                controller.stop()
                answers[0](portal.SUCCESS)
        self.assertEqual(results, [None, None])
        self.assertFalse(controller.is_active(item))

    def test_missing_picture(self):
        self.desktop('allow')
        item = self.add(CLOCK)
        for index in (0, 1):
            os.unlink(item.image_path(index))
        self.assertEqual(self.apply(item)[1], wallpaper.FAILED)

    def test_no_start_at_login(self):
        self.desktop('no-autostart')
        item = self.add(CLOCK)
        controller, result = self.apply(item)
        self.assertEqual(result, wallpaper.NOT_KEPT)
        self.assertTrue(self.started and controller.is_active(item))

    def test_ordinary_picture_needs_no_background_process(self):
        self.desktop('allow')
        self.assertEqual(self.apply(self.add(SINGLE))[1], portal.SUCCESS)
        self.assertFalse(self.started or self.requests('RequestBackground'))


class Deleting(Case):
    def delete(self, item, mode='allow'):
        self.desktop(mode)
        results = []
        self.controller = wallpaper.Controller(APP_ID, self.settings, portal.Portal(APP_ID))
        self.controller.delete(item, results.append)
        self.assertTrue(wait(lambda: results))
        settle()
        return results

    def use(self, item):
        self.settings.set_string('current', item.id)
        blend.save_shown(item.image_path(0))
        return item

    def test_desktop_keeps_the_picture(self):
        item = self.use(self.add(CLOCK))
        self.assertEqual(self.delete(item), [portal.SUCCESS])
        self.assertFalse(os.path.exists(item.folder))
        file, = self.files()
        with open(os.path.join(blend._folder(), file)) as picture:
            self.assertEqual(picture.read(), '0.jpg')
        self.assertEqual(os.path.basename(blend.last_shown()), file)
        self.assertEqual([self.settings.get_string(key) for key in ('current', 'earlier')],
                         ['', ''])
        self.assertFalse(self.requests('RequestBackground')[-1]['autostart'])

    def stop(self, mode='allow'):
        self.desktop(mode)
        results = []
        self.controller = wallpaper.Controller(APP_ID, self.settings, portal.Portal(APP_ID))
        self.controller.stop(results.append)
        self.assertEqual(self.settings.get_string('current'), '')  # at once
        self.assertTrue(wait(lambda: results))
        settle()
        return results

    def test_stopped_and_then_deleted(self):
        item = self.use(self.add(CLOCK))
        self.assertEqual(self.stop(), [portal.SUCCESS])
        file, = self.files()
        self.controller.delete(item, lambda _result: None)
        settle()
        self.assertFalse(os.path.exists(item.folder))
        self.assertEqual(self.files(), [file])  # not set again, as it may have changed
        self.assertEqual(blend.last_shown(), os.path.join(blend._folder(), file))
        with open(blend.last_shown()) as picture:
            self.assertEqual(picture.read(), '0.jpg')

    def test_stopped_without_a_copy(self):
        item = self.use(self.add(CLOCK))
        self.assertEqual(self.stop('deny'), [portal.DENIED])
        self.assertEqual(blend.last_shown(), item.image_path(0))

    def test_stopped_while_a_mix_shows(self):
        self.use(self.add(CLOCK))
        blend.save_shown(os.path.join(blend._folder(), 'mix.jpg'))
        self.assertEqual(self.stop(), [portal.SUCCESS])
        self.assertEqual(self.files(), [])

    def test_unknown_picture(self):
        item = self.use(self.add(SINGLE))
        blend.save_shown('')
        self.assertEqual(self.delete(item), [portal.SUCCESS])
        self.assertTrue(self.files()[0].startswith('first-'))

    def test_refused(self):
        item = self.use(self.add(CLOCK))
        self.assertEqual(self.delete(item, 'deny'), [portal.DENIED])
        self.assertTrue(os.path.exists(item.image_path(0)))
        self.assertTrue(self.controller.is_active(item))
        self.assertEqual(blend.last_shown(), item.image_path(0))

    def test_cannot_be_copied(self):
        item = self.use(self.add(CLOCK))
        with mock.patch.object(blend, 'keep', side_effect=OSError):
            self.assertEqual(self.delete(item), [wallpaper.FAILED])
        self.assertTrue(self.controller.is_active(item))

    def test_nothing_to_keep(self):
        item = self.use(self.add(CLOCK))
        for index in (0, 1):
            os.unlink(item.image_path(index))
        self.assertEqual(self.delete(item), [portal.SUCCESS])
        self.assertFalse(os.path.exists(item.folder) or self.controller.is_active(item))

    def test_not_in_use(self):
        used, item = self.use(self.add(CLOCK)), self.add(CLOCK)
        self.assertEqual(self.delete(item), [portal.SUCCESS])
        self.assertFalse(os.path.exists(item.folder))
        self.assertEqual(self.files(), [])
        self.assertTrue(self.controller.is_active(used))


class Running(Case):
    def start(self, item, now=MORNING, settle_time=0):
        patch = mock.patch.object(background, '_SETTLE', settle_time)
        patch.start()
        self.addCleanup(patch.stop)
        self.settings.set_string('current', item.id if item else '')
        process = background.Background(APP_ID)
        process.now = now
        for name, value in (('_now', lambda: process.now), ('quit', mock.Mock())):
            patch = mock.patch.object(process, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        # Later tests change the same settings, which this one must then ignore.
        self.addCleanup(setattr, process, 'update', lambda: None)
        process.do_activate()
        settle()
        return process


class Changing(Running):
    def test_changes_once_per_picture(self):
        self.desktop('allow')
        process = self.start(self.add(CLOCK))
        for _ in range(3):
            process.update()
            settle()
        self.assertEqual(self.files(), ['0.jpg'])
        process.now = EVENING
        process.update()
        process.update()
        settle()
        self.assertEqual(self.files(), ['0.jpg', '1.jpg'])
        process.quit.assert_not_called()

    def test_leaves_the_picture_alone_at_login(self):
        self.desktop('allow')
        item = self.add(CLOCK)
        blend.save_shown(item.image_path(0))
        self.start(item)
        self.assertEqual(self.files(), [])

    def test_says_what_it_does(self):
        self.desktop('allow')
        self.start(self.add(CLOCK))
        status, = self.requests('SetStatus')
        self.assertLessEqual(len(status['message']), 96)  # the portal's limit

    def test_waits_after_login(self):
        self.desktop('allow')
        process = self.start(self.add(CLOCK), settle_time=1)
        process.update()
        settle()
        self.assertEqual(self.files(), [])
        process.quit.assert_not_called()
        self.assertTrue(wait(self.files))
        settle()
        self.assertEqual(self.files(), ['0.jpg'])

    def test_stopped_while_waiting(self):
        self.desktop('allow')
        process = self.start(self.add(CLOCK), settle_time=1)
        self.settings.set_string('current', '')
        settle()
        process.quit.assert_called()
        self.assertEqual(self.files(), [])

    def test_dark_style(self):
        self.desktop('allow', 'dark')
        self.start(self.add(APPEARANCE))
        self.assertEqual(self.files(), ['1.jpg'])

    def test_tries_again_after_a_failure(self):
        self.desktop('deny')
        process = self.start(self.add(CLOCK))
        self.assertEqual(blend.last_shown(), '')
        process.update()
        settle()
        self.assertEqual(self.files(), ['0.jpg', '0.jpg'])

    def test_carries_on_after_a_lost_answer(self):
        self.desktop('silent')
        process = self.start(self.add(CLOCK))
        self.assertEqual(self.files(), ['0.jpg'])
        self.assertTrue(process._busy)  # there is no time limit
        self.kill_desktop()
        settle()
        self.desktop('allow')
        process.update()
        settle()
        self.assertEqual(self.files(), ['0.jpg'])
        self.assertTrue(blend.last_shown().endswith('0.jpg'))

    def test_writes_no_settings(self):
        self.desktop('allow')
        process = self.start(self.add(CLOCK))
        with mock.patch.object(process._settings, 'set_string') as write:
            process.now = EVENING
            process.update()
            settle()
        self.assertTrue(blend.last_shown().endswith('1.jpg'))
        write.assert_not_called()

    def test_does_not_hurry_if_the_disk_is_full(self):
        self.desktop('allow')
        item = self.add(CLOCK)
        with mock.patch.object(library, 'write', side_effect=OSError):
            process = self.start(item)
        self.assertEqual(self.files(), ['0.jpg'])
        self.assertFalse(process._busy)

    def test_new_time_zone_in_flatpak(self):
        zone = os.path.join(_DATA.name, 'timezone')
        self.addCleanup(time.tzset)
        self.addCleanup(mock.patch.stopall)
        mock.patch.dict(os.environ).start()
        mock.patch.object(solar, '_HOST_ZONE', zone).start()
        process = background.Background(APP_ID)
        for name, expected in (('Europe/Oslo\n', 1), ('Asia/Tokyo\n', 9), ('\n', 9),
                               ('No/Such', 9), ('../../../etc/passwd', 9), ('Asia', 9)):
            with open(zone, 'w') as file:
                file.write(name)
            hours = process._now().replace(month=1).astimezone().utcoffset().total_seconds() / 3600
            self.assertEqual(hours, expected, name)
            if name.strip() in ('Europe/Oslo', 'Asia/Tokyo'):
                self.assertEqual(solar.zone_name(), name.strip())

    def test_restores_what_a_conversion_replaced(self):
        self.desktop('allow')
        item = self.add(CLOCK)
        self.settings.set_string('earlier', item.id)
        self.start(None)
        self.assertEqual([self.settings.get_string(key) for key in ('current', 'earlier')],
                         [item.id, ''])
        self.assertEqual(self.files(), ['0.jpg'])

    def test_restores_nothing_while_the_application_runs(self):
        self.desktop('allow')
        owner = Gio.bus_own_name(Gio.BusType.SESSION, APP_ID, Gio.BusNameOwnerFlags.NONE,
                                 None, None, None)
        self.addCleanup(Gio.bus_unown_name, owner)
        settle()
        item = self.add(CLOCK)
        self.settings.set_string('earlier', item.id)
        self.start(None).quit.assert_called()
        self.assertEqual([self.settings.get_string(key) for key in ('current', 'earlier')],
                         ['', item.id])
        self.assertEqual(self.files(), [])

    def test_quits_when_there_is_nothing_to_do(self):
        self.desktop('allow')
        self.start(None).quit.assert_called()
        self.start(self.add(SINGLE)).quit.assert_called()
        self.assertEqual(self.files(), [])

    def test_quits_when_stopped(self):
        self.desktop('allow')
        process = self.start(self.add(CLOCK))
        process.quit.assert_not_called()
        self.settings.set_string('current', '')
        settle()
        process.quit.assert_called()

    def test_does_not_load_gtk(self):
        code = ('import sys; sys.path.insert(0, sys.argv[1]); import daypaper.background; '
                'sys.exit(any("Gtk" in name for name in sys.modules))')
        subprocess.run([sys.executable, '-c', code, os.environ['DAYPAPER_PATH']], check=True)


class Locating(Case):
    def locate(self, *arguments):
        self.desktop(*arguments)
        results = []
        self.addCleanup(portal.Portal(APP_ID).locate(lambda *values: results.append(values)))
        return results

    def test_found(self):
        results = self.locate('allow', 'location=yes')
        self.assertTrue(wait(lambda: results))
        settle()
        self.assertEqual(results, [(portal.SUCCESS, 69.6492, 18.9553)])
        self.assertEqual(self.requests('CreateSession')[0]['accuracy'], 2)
        self.assertEqual(len(self.requests('Close')), 1)

    def test_refused(self):
        results = self.locate('allow', 'location=no')
        self.assertTrue(wait(lambda: results))
        self.assertEqual(results[0][0], portal.DENIED)

    def test_missing(self):
        results = self.locate('allow')
        self.assertTrue(wait(lambda: results))
        self.assertEqual(results[0][0], portal.UNAVAILABLE)

    def test_no_answer(self):
        with mock.patch.object(portal, '_LOCATION_WAIT', 1):
            results = self.locate('allow', 'location=silent')
            self.assertTrue(wait(lambda: results))
        settle()
        self.assertEqual(results, [(portal.UNAVAILABLE, None, None)])
        self.assertEqual(len(self.requests('Close')), 1)

    def test_given_up(self):
        for early in (True, False):
            with self.subTest(early=early):
                self.desktop('allow', 'location=silent')
                callback = mock.Mock()
                cancel = portal.Portal(APP_ID).locate(callback)
                if not early:
                    self.assertTrue(wait(lambda: self.requests('Start')))
                cancel()
                cancel()
                settle()
                self.assertEqual(len(self.requests('Close')), 1)
                callback.assert_not_called()
                self.process.kill()
                self.process.wait()

    def test_never_asked_by_the_background_process(self):
        self.desktop('allow', 'location=yes')
        self.settings.set_value('location', GLib.Variant('(dd)', (59.9, 10.8)))
        self.settings.set_string('location-source', 'automatic')
        self.settings.set_string('current', self.add(CLOCK).id)
        process = background.Background(APP_ID)
        self.addCleanup(setattr, process, 'update', lambda: None)
        process.do_activate()
        settle()
        self.assertEqual(self.requests('CreateSession'), [])


class FakeWorker:
    """Lets a test decide when images are ready."""

    def __init__(self, arguments, callback):
        self.arguments, self.callback, self.cancelled = arguments, callback, False

    def cancel(self):
        self.cancelled = True

    def ready(self, done, schedule):
        order = [int(self.arguments[4]), 1 - int(self.arguments[4])]
        index = order[done - 1]
        path = os.path.join(self.arguments[2], f'0{index + 1}.jpg')
        with open(path, 'w') as file:
            file.write(str(index))
        self.callback({'event': 'progress', 'done': done, 'total': 2, 'index': index,
                       'path': path})

    def finish(self, schedule):
        with open(os.path.join(self.arguments[2], 'thumbnail.jpg'), 'w'):
            pass
        self.callback({'event': 'done', 'schedule': schedule.to_dict(),
                       'images': {'0': '01.jpg', '1': '02.jpg'}})


class Conversions(Case):
    def setUp(self):
        super().setUp()
        self.path = os.path.join(_DATA.name, 'new.heic')
        with open(self.path, 'w') as file:
            file.write('x')
        for name, value in (('Worker', FakeWorker), ('datetime', mock.Mock())):
            patch = mock.patch.object(conversion, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        conversion.datetime.now.return_value = MORNING
        patch = mock.patch.object(wallpaper, 'datetime')
        patch.start().now.return_value = MORNING
        self.addCleanup(patch.stop)
        self.addCleanup(lambda: [w.delete() for w in library.wallpapers()])
        self.addCleanup(library.clean_up)

    def convert(self, mode='allow', earlier=True):
        self.desktop(mode)
        desktop = portal.Portal(APP_ID)
        self.controller = wallpaper.Controller(APP_ID, self.settings, desktop)
        patch = mock.patch.object(self.controller, '_start')
        self.started = patch.start()
        self.addCleanup(patch.stop)
        self.earlier = self.add(CLOCK) if earlier else None
        if earlier:
            self.settings.set_string('current', self.earlier.id)
            blend.save_shown(self.earlier.image_path(0))
        self.events = []
        job = conversion.Conversion(self.controller, desktop, self.settings, self.path, 'New',
                                    CLOCK, 'original', {})
        for name in ('begun', 'ended'):
            job.connect(name, lambda _job, *values, name=name: self.events.append((name, *values)))
        return job

    def current(self):
        item = library.find(self.settings.get_string('current'))
        return item and item.name

    def begin(self, job):
        job._worker.ready(1, CLOCK)
        self.assertTrue(wait(lambda: self.events))

    def finish(self, job):
        job._worker.ready(2, CLOCK)
        job._worker.finish(CLOCK)
        self.assertTrue(wait(lambda: self.events[-1][0] == 'ended'))
        settle()

    def partial(self):
        return [name for name in os.listdir(library._root()) if name.startswith('.')]


class Converting(Conversions):
    def test_sets_the_first_picture_at_once(self):
        job = self.convert()
        self.begin(job)
        self.assertEqual(self.events, [('begun', portal.SUCCESS)])
        file, = self.files()
        self.assertTrue(file.startswith('first-'))
        self.assertTrue(os.path.exists(os.path.join(_DATA.name, 'daypaper', 'blends', file)))
        self.assertEqual(self.settings.get_string('current'), '')  # the old one keeps out
        self.assertEqual([w.name for w in library.wallpapers()], ['Test'])
        self.finish(job)
        self.assertEqual(self.events[1:], [('ended', '', portal.SUCCESS)])
        self.assertEqual(self.current(), 'New')
        self.assertEqual(self.files()[1:], ['01.jpg'])
        self.assertTrue(self.started.called)
        self.assertEqual(self.partial(), [])

    def test_cancel_brings_back_the_earlier_one(self):
        job = self.convert()
        self.begin(job)
        job.cancel()
        job.cancel()
        settle()
        self.assertTrue(job._worker.cancelled)
        self.assertEqual(self.events[1:], [('ended', '', '')])
        self.assertEqual((self.current(), self.files()[-1]), ('Test', '0.jpg'))
        self.assertEqual(self.partial(), [])

    def test_cancel_before_the_desktop_answers(self):
        job = self.convert()
        job._worker.ready(1, CLOCK)
        job.cancel()
        settle()
        self.assertEqual(self.events, [('ended', '', '')])
        self.assertEqual((self.current(), self.files()[-1]), ('Test', '0.jpg'))

    def test_cancel_before_anything_is_ready(self):
        self.convert().cancel()
        settle()
        self.assertEqual((self.current(), self.files(), self.partial()), ('Test', [], []))

    def test_cancel_without_an_earlier_one(self):
        job = self.convert(earlier=False)
        self.begin(job)
        job.cancel()
        settle()
        self.assertEqual((self.current(), len(self.files())), (None, 1))

    def test_failure_brings_back_the_earlier_one(self):
        job = self.convert()
        self.begin(job)
        job._worker.callback({'event': 'error', 'code': 'disk-full'})
        settle()
        self.assertEqual(self.events[1:], [('ended', 'disk-full', '')])
        self.assertEqual((self.current(), self.partial()), ('Test', []))

    def test_cannot_be_stored(self):
        job = self.convert()
        self.begin(job)
        with mock.patch.object(library, 'add', side_effect=OSError):
            self.finish(job)
        self.assertEqual(self.events[1:], [('ended', 'write', '')])
        self.assertEqual(self.current(), 'Test')

    def test_refused_but_kept_in_the_list(self):
        job = self.convert('deny')
        self.begin(job)
        self.assertEqual(self.events, [('begun', portal.DENIED)])
        self.assertEqual(self.current(), 'Test')
        self.finish(job)
        self.assertEqual(self.events[1:], [('ended', '', '')])
        self.assertEqual((self.current(), len(self.files())), ('Test', 1))
        self.assertEqual(len(library.wallpapers()), 2)

    def test_another_choice_wins(self):
        job = self.convert()
        self.begin(job)
        other, results = self.add(SINGLE), []
        self.controller.apply(other, results.append)
        self.assertTrue(wait(lambda: results))
        self.finish(job)
        self.assertEqual(self.settings.get_string('current'), other.id)
        self.assertEqual(len(library.wallpapers()), 3)
        self.assertEqual(self.files()[-1], '0.jpg')

    def test_stop_wins(self):
        job = self.convert()
        self.begin(job)
        self.controller.stop()
        self.finish(job)
        self.assertEqual((self.current(), len(self.files())), (None, 1))

    def test_same_file_again_replaces_it(self):
        self.finish(self.convert(earlier=False))
        self.assertEqual(len(library.wallpapers()), 1)
        first = library.wallpapers()[0].id
        self.process.kill()
        self.process.wait()
        job = self.convert(earlier=False)
        self.settings.set_string('current', first)
        self.begin(job)
        self.finish(job)
        self.assertEqual(len(library.wallpapers()), 1)
        self.assertNotEqual(self.settings.get_string('current'), first)


class Recovering(Conversions):
    def restart(self):
        """Start the application again after a crash."""
        self.controller = wallpaper.Controller(APP_ID, self.settings, portal.Portal(APP_ID))
        with mock.patch.object(self.controller, '_start'):
            self.controller.restore()
            settle()

    def test_crash_brings_back_the_earlier_one(self):
        self.begin(self.convert())
        self.assertEqual(self.current(), None)
        self.restart()
        self.assertEqual((self.current(), self.files()[-1]), ('Test', '0.jpg'))
        self.assertEqual(self.settings.get_string('earlier'), '')

    def test_crash_after_the_earlier_one_was_deleted(self):
        self.begin(self.convert())
        self.earlier.delete()
        self.restart()
        self.assertEqual((self.current(), len(self.files())), (None, 1))
        self.assertEqual(self.settings.get_string('earlier'), '')

    def test_nothing_to_bring_back(self):
        job = self.convert()
        self.begin(job)
        self.finish(job)
        self.assertEqual(self.settings.get_string('earlier'), '')
        self.kill_desktop()
        self.begin(self.convert())
        self.controller.stop()
        self.assertEqual(self.settings.get_string('earlier'), '')
        self.restart()
        self.assertEqual((self.current(), len(self.files())), (None, 1))

    def test_file_moved_meanwhile(self):
        job = self.convert()
        self.begin(job)
        os.unlink(self.path)
        self.finish(job)
        self.assertEqual(self.events[1:], [('ended', '', portal.SUCCESS)])
        self.assertEqual(self.current(), 'New')

    def test_file_missing_from_the_start(self):
        os.unlink(self.path)
        with self.assertRaises(OSError):
            self.convert()
        self.assertEqual(self.partial(), [])

    def test_removes_old_copies(self):
        for name in self.blends():
            os.unlink(os.path.join(blend._folder(), name))
        for _ in range(4):
            job = self.convert()
            self.begin(job)
            self.assertIn(self.files()[-1], self.blends())
            self.finish(job)
            self.kill_desktop()
        self.assertLessEqual(len(self.blends()), 3)

    def test_never_removes_the_copy_in_use(self):
        source = self.add(SINGLE).image_path(0)
        for name in self.blends():
            os.unlink(os.path.join(blend._folder(), name))
        used = blend.keep(source)
        for known in (used, ''):
            blend.save_shown(known)
            for _ in range(4):
                self.assertTrue(os.path.exists(blend.keep(source)))
            self.assertTrue(os.path.exists(used))
        blend.save_shown(blend.keep(source))
        blend.keep(source)
        self.assertFalse(os.path.exists(used))
        self.assertLessEqual(len(self.blends()), 3)


class Mixing(Running):
    def minute(self, process, minute, hour=11):
        process.now = datetime(2026, 1, 1, hour, minute, 30)
        process.update()
        self.assertTrue(wait(lambda: not process._busy))

    def test_mixes_before_a_change(self):
        self.desktop('allow')
        item = self.add_pictures(CLOCK)
        process = self.start(item)
        for minute in range(44, 60):
            self.minute(process, minute)
            shown = blend.last_shown()
            self.assertTrue(os.path.exists(shown))
            self.assertLessEqual(len(self.blends()), 3)
        self.minute(process, 0, 12)
        self.minute(process, 1, 12)
        steps = [f'{item.id}-0-1-{round(n / 15 * 1000):03}.jpg' for n in (3, 6, 9, 12)]
        settle()
        self.assertEqual(self.files(), ['0.jpg', *steps, '1.jpg'])
        self.assertEqual(self.blends(), steps[-2:])

    def test_can_switch_without_mixing(self):
        self.settings.set_boolean('blend', False)
        self.desktop('allow')
        process = self.start(self.add_pictures(CLOCK))
        self.minute(process, 55)
        self.minute(process, 0, 12)
        settle()
        self.assertEqual(self.files(), ['0.jpg', '1.jpg'])

    def test_shows_the_image_if_mixing_fails(self):
        self.desktop('allow')
        process = self.start(self.add(CLOCK))  # these aren't real pictures
        self.minute(process, 55)
        settle()
        self.assertEqual(self.files(), ['0.jpg'])

    def test_choice_changed_while_mixing(self):
        self.desktop('allow')
        first, second = self.add_pictures(CLOCK), self.add_pictures(APPEARANCE)
        process = self.start(first)
        process.now = datetime(2026, 1, 1, 11, 55)
        process.update()
        self.assertTrue(process._busy)
        self.settings.set_string('current', second.id)
        self.assertTrue(wait(lambda: blend.last_shown() == second.image_path(0)))
        settle()
        self.assertEqual(self.files(), ['0.jpg', '0.jpg'])

    def test_stopped_while_mixing(self):
        self.desktop('allow')
        process = self.start(self.add_pictures(CLOCK))
        process.now = datetime(2026, 1, 1, 11, 55)
        process.update()
        self.settings.set_string('current', '')
        self.assertTrue(wait(lambda: not process._busy))
        settle()
        self.assertEqual(self.files(), ['0.jpg'])
        process.quit.assert_called()


if __name__ == '__main__':
    unittest.main()
