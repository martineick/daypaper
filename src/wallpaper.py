"""Sets the desktop background and keeps its schedule current."""

from gi.repository import Gio, GLib

from . import library

_SCHEMA = 'org.gnome.desktop.background'
_TIMER = 'daypaper-refresh.timer'


def _settings():
    return Gio.Settings.new(_SCHEMA)


def _uri(path):
    return Gio.File.new_for_path(path).get_uri()


def _current_uris():
    settings = _settings()
    return {settings.get_string('picture-uri'), settings.get_string('picture-uri-dark')}


def is_active(wallpaper):
    return any(_uri(path) in _current_uris() for path in wallpaper.paths)


def _set_timer(enabled):
    action = 'enable' if enabled else 'disable'
    try:
        process = Gio.Subprocess.new(
            ['systemctl', '--user', action, '--now', _TIMER],
            Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE)
        process.wait()
        return process.get_successful()
    except GLib.Error:
        return False


def _point_to(wallpaper):
    light, dark = wallpaper.paths
    settings = _settings()
    settings.delay()
    settings.set_string('picture-uri', _uri(light))
    settings.set_string('picture-uri-dark', _uri(dark))
    settings.set_string('picture-options', 'zoom')
    settings.apply()
    Gio.Settings.sync()


def apply(wallpaper):
    """Set the wallpaper. Return False if it can't be kept up to date."""
    wallpaper.refresh(_point_to)
    _point_to(wallpaper)
    dynamic = wallpaper.schedule.is_dynamic
    return _set_timer(dynamic) or not dynamic


def reset():
    """Go back to the default background."""
    settings = _settings()
    for key in ('picture-uri', 'picture-uri-dark', 'picture-options'):
        settings.reset(key)
    Gio.Settings.sync()
    _set_timer(False)


def refresh():
    """Update the schedule in use. Run by the timer."""
    for wallpaper in library.wallpapers():
        if wallpaper.schedule.is_dynamic and is_active(wallpaper):
            wallpaper.refresh(_point_to)
            return
    _set_timer(False)
