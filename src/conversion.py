"""Makes a wallpaper's images while the user does something else.

The desktop gets the image for the current time as soon as it is ready. Belongs to
the application, so that it carries on when the window is closed.
"""

import os
import shutil
from datetime import datetime

from gi.repository import GLib, GObject

from . import day, library, metadata, portal, solar
from .worker import Worker


class Conversion(GObject.Object):
    """One conversion. Emits:

    changed: another image is ready
    begun: the desktop answered to the first picture, with a portal result
    ended: with the code of an error, or '', and what came of applying it, or ''
    """

    __gsignals__ = {
        'changed': (GObject.SignalFlags.RUN_FIRST, None, ()),
        'begun': (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        'ended': (GObject.SignalFlags.RUN_FIRST, None, (str, str)),
    }

    def __init__(self, controller, desktop, settings, path, name, schedule, displays, previews):
        super().__init__()
        self.name, self.schedule = name, schedule
        self.previews = previews  # pictures by image, to show the progress with
        self.done, self.total, self.index = 0, len(schedule.images), None
        self._controller = controller
        # Read now, as the file may be moved or deleted meanwhile.
        self._source = [os.path.basename(path), os.path.getsize(path)]
        self._attempt = None  # set once the first picture was given to the desktop
        self._begun = None    # the desktop's answer to it
        self._then = None     # what waits for that answer
        self._over = False
        self.stored = False   # in the library, though perhaps not in use yet

        solar.follow_zone()
        self._folder = library.partial_folder()
        first = day.mix_now(schedule, datetime.now(), desktop.is_dark(),
                            solar.chosen_place(settings))[0]
        try:
            self._worker = Worker(
                ['convert', path, self._folder, displays, str(first)], self._on_event)
        except GLib.Error:
            shutil.rmtree(self._folder, ignore_errors=True)
            raise

    def cancel(self):
        if not self._over:
            self._worker.cancel()
            self._fail('')

    def _on_event(self, event):
        if event['event'] == 'progress':
            self.done, self.index = event['done'], event['index']
            if self.done == 1 and self.total > 1:
                self._attempt = self._controller.begin(event['path'], self._on_begun)
            self.emit('changed')
        elif event['event'] == 'error':
            self._fail(event['code'])
        else:
            self._finish(event)

    def _on_begun(self, result):
        self._begun = result
        if not self._over:
            self.emit('begun', result)
        if self._then:
            self._then()

    def _after_answer(self, action):
        """The desktop may still be asking the user about the first picture."""
        if self._attempt is not None and self._begun is None:
            self._then = action
        else:
            action()

    def _fail(self, code):
        self._over = True
        shutil.rmtree(self._folder, ignore_errors=True)
        if self._attempt is not None or self._begun is not None:
            self._after_answer(self._give_back)
        self.emit('ended', code, '')

    def _give_back(self):
        if self._begun == portal.SUCCESS:
            self._controller.give_back(self._attempt)

    def _finish(self, event):
        try:
            earlier = [w for w in library.wallpapers() if w.source == self._source]
            item = library.add(self._folder, self.name, self._source,
                               metadata.Schedule.from_dict(event['schedule']), event['images'])
        except OSError:
            self._fail('write')
            return
        self._over = self.stored = True
        self.emit('changed')
        self._after_answer(lambda: self._use(item, earlier))

    def _use(self, item, earlier):
        def end(result):
            for old in earlier:
                if not self._controller.is_active(old):
                    old.delete()
            self.emit('ended', '', result or '')

        wanted = (self._attempt is None or self._begun == portal.SUCCESS
                  and self._controller.is_latest(self._attempt))
        if wanted:
            self._controller.apply(item, end)
        else:
            end(None)
