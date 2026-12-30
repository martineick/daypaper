"""The application."""

import os
from gettext import gettext as _

import gi

gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')

from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

from . import conversion, kde, portal, wallpaper  # noqa: E402


class Application(Adw.Application):
    def __init__(self, application_id, version):
        super().__init__(application_id=application_id,
                         flags=Gio.ApplicationFlags.HANDLES_OPEN)
        self._version = version
        self.portal = None
        self.controller = None
        self.conversion = None  # the one that is running
        # Handled by the launcher, and listed here for --help.
        self.add_main_option('background', 0, GLib.OptionFlags.NONE, GLib.OptionArg.NONE,
                             _('Change the wallpaper through the day, without a window'), None)
        self.add_main_option('version', 0, GLib.OptionFlags.NONE, GLib.OptionArg.NONE,
                             _('Show the version and exit'), None)

    def do_handle_local_options(self, options):
        if options.contains('version'):
            print(self._version)
            return 0
        return -1

    def do_startup(self):
        Adw.Application.do_startup(self)
        self.portal = portal.Portal(self.get_application_id())
        self._settings = Gio.Settings.new(self.get_application_id())
        self.controller = wallpaper.Controller(
            self.get_application_id(), self._settings, self.portal)
        self.controller.restore()
        if kde.is_kde():
            data = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            self._style = kde.Style(self.portal, self.get_resource_base_path(),
                                    os.path.join(data, 'breeze'))
        for name, callback, shortcuts in (
                ('about', self._show_about, []),
                ('preferences', self._show_preferences, ['<Control>comma']),
                ('quit', self._quit, ['<Control>q'])):
            action = Gio.SimpleAction.new(name, None)
            action.connect('activate', callback)
            self.add_action(action)
            self.set_accels_for_action(f'app.{name}', shortcuts)
        self.set_accels_for_action('win.open', ['<Control>o'])
        self.set_accels_for_action('window.close', ['<Control>w'])

    def convert(self, **details):
        """Start a conversion, which carries on if the window is closed."""
        def on_ended(ended, code, result):
            self.conversion = None
            self._notify(ended, code, result)
            self.release()

        self.conversion = conversion.Conversion(
            self.controller, self.portal, self._settings, **details)
        self.conversion.connect('ended', on_ended)
        self.hold()
        return self.conversion

    def _notify(self, ended, code, result):
        """Tell how a conversion went, unless the window is in use and does so itself."""
        from .window import PREPARED, error_text, result_text
        if not (code or result) or any(w.is_active() for w in self.get_windows()):
            return  # an empty result means that it was cancelled or replaced
        if code or result != portal.SUCCESS:
            title = _('Wallpaper Not Ready') if code else _('Wallpaper Needs Attention')
            text = error_text(code) if code else result_text(result)
        else:
            title, text = _('Wallpaper Ready'), _('All images are prepared')
        notification = Gio.Notification.new(title)
        notification.set_body(f'{ended.name}: {text}')
        self.send_notification(PREPARED, notification)

    def _window(self):
        from .window import Window
        return self.get_active_window() or Window(application=self)

    def do_activate(self):
        self._window().present()

    def do_open(self, files, _count, _hint):
        window = self._window()
        window.present()
        window.open_file(files[0])

    def _quit(self, *_args):
        for window in self.get_windows():
            window.close()

    def _show_preferences(self, *_args):
        from .preferences import Preferences
        window = self._window()
        if not isinstance(window.get_visible_dialog(), Preferences):
            Preferences(self).present(window)

    def _show_about(self, *_args):
        dialog = Adw.AboutDialog(
            application_name='Daypaper',
            application_icon=self.get_application_id(),
            version=self._version,
            developer_name='Martin Eick',
            license_type=Gtk.License.GPL_3_0,
            website='https://github.com/martineick/daypaper',
            issue_url='https://github.com/martineick/daypaper/issues',
            comments=_('Use dynamic wallpapers from macOS on your desktop'))
        dialog.add_legal_section('GeoNames', None, Gtk.License.CUSTOM, _(
            'The list of cities comes from <a href="https://www.geonames.org/">GeoNames</a>, '
            'under the <a href="https://creativecommons.org/licenses/by/4.0/">Creative Commons '
            'Attribution 4.0 License</a>. It has been shortened.'))
        dialog.present(self.get_active_window())
