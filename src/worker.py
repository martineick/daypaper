"""Runs the converter in the background and delivers its progress."""

import json
import os
import sys

from gi.repository import Gio, GLib


class Worker:
    """One converter run. `callback` receives every event as a dict.

    The last event is always `done` or `error`, unless the run is cancelled, in
    which case nothing more arrives.
    """

    def __init__(self, arguments, callback):
        self._callback = callback
        self._cancelled = False
        launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_PIPE)
        package = os.path.dirname(os.path.abspath(__file__))
        launcher.setenv('PYTHONPATH', os.path.dirname(package), True)
        self._process = launcher.spawnv(
            # Without -P, Python would also run modules from the current folder, which
            # may be the one with the downloaded files.
            [sys.executable, '-P', '-m', f'{__package__}.convert', *arguments])
        self._stream = Gio.DataInputStream.new(self._process.get_stdout_pipe())
        self._read()

    def cancel(self):
        """Stop, and wait until the converter can no longer write files."""
        if not self._cancelled:
            self._cancelled = True
            self._process.force_exit()
            self._process.wait()

    def _read(self):
        self._stream.read_line_async(GLib.PRIORITY_DEFAULT, None, self._on_line)

    def _on_line(self, stream, result):
        try:
            line, _length = stream.read_line_finish_utf8(result)
            event = json.loads(line) if line is not None else None
        except (GLib.Error, ValueError):  # a crash can leave half a line
            event = None
        if self._cancelled:
            return
        event = event or {'event': 'error', 'code': 'crashed'}
        final = event['event'] in ('done', 'error')
        if final:
            self._process.wait()
        else:
            self._read()
        self._callback(event)
