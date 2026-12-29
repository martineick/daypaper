"""The Preferences window, and keeping the automatic location up to date."""

from gettext import gettext as _

from gi.repository import Adw, Gio, GLib, Gtk

from . import portal, solar

_RESOURCES = '/io/github/martineick/daypaper'
_TIME_ZONE, _AUTOMATIC, _MANUAL = 'time-zone', 'automatic', 'manual'
_SOURCES = [_TIME_ZONE, _AUTOMATIC, _MANUAL]  # in the order they are listed


def _save_place(settings, latitude, longitude, digits):
    place = GLib.Variant('(dd)', (round(latitude, digits), round(longitude, digits)))
    settings.set_value('location', place)


def _save_found(settings, latitude, longitude):
    _save_place(settings, latitude, longitude, 1)  # about 10 km, which is plenty


def refresh_location(desktop, settings):
    """Follow a computer that has moved, if the user chose that.

    Keeps the last known location when there is no answer.
    """
    def on_located(result, latitude, longitude):
        if result == portal.SUCCESS and settings.get_string('location-source') == _AUTOMATIC:
            _save_found(settings, latitude, longitude)

    if settings.get_string('location-source') == _AUTOMATIC:
        desktop.locate(on_located)


@Gtk.Template(resource_path=f'{_RESOURCES}/ui/preferences.ui')
class Preferences(Adw.PreferencesDialog):
    __gtype_name__ = 'DaypaperPreferences'

    blend_row = Gtk.Template.Child()
    source_row = Gtk.Template.Child()
    latitude_row = Gtk.Template.Child()
    longitude_row = Gtk.Template.Child()

    def __init__(self, application):
        super().__init__()
        self._portal = application.portal
        self._cancel = None  # set while waiting for the location
        self._updating = False
        self._settings = Gio.Settings.new(application.get_application_id())
        self._settings.bind('blend', self.blend_row, 'active', Gio.SettingsBindFlags.DEFAULT)
        self._handlers = [self._settings.connect(f'changed::{key}', self._update)
                          for key in ('location', 'location-source')]
        self._update()

    def _update(self, *_args):
        if self._cancel:
            return
        self._updating = True
        source = self._settings.get_string('location-source')
        place = solar.chosen_place(self._settings) or solar.coordinates()
        self.source_row.set_selected(_SOURCES.index(source))
        self.source_row.set_subtitle(self._describe(source, place))
        for row, value in zip((self.latitude_row, self.longitude_row), place):
            row.set_visible(source == _MANUAL)
            if abs(row.get_value() - value) > 0.005:
                row.set_value(value)
        self._updating = False

    def _describe(self, source, place):
        if source == _AUTOMATIC:
            return _('Near {latitude}°, {longitude}°').format(
                latitude=f'{place[0]:n}', longitude=f'{place[1]:n}')
        if source == _TIME_ZONE:
            zone = solar.zone_name() or ''
            if '/' in zone and not zone.startswith('Etc/'):
                return zone.rsplit('/', 1)[1].replace('_', ' ')
        return ''

    @Gtk.Template.Callback()
    def on_source_changed(self, *_args):
        if self._updating:
            return
        self._stop_locating()
        source = _SOURCES[self.source_row.get_selected()]
        if source == _AUTOMATIC:
            if self._settings.get_string('location-source') != _AUTOMATIC:
                self._locate()
                return
        elif source == _MANUAL:
            # Start from the place used so far.
            place = solar.chosen_place(self._settings) or solar.coordinates()
            _save_place(self._settings, *place, 2)
        self._settings.set_string('location-source', source)
        self._update()

    def _locate(self):
        self.source_row.set_subtitle(_('Finding your location…'))
        for row in (self.latitude_row, self.longitude_row):
            row.set_visible(False)
        self._cancel = self._portal.locate(self._on_located)

    def _on_located(self, result, latitude, longitude):
        self._cancel = None
        if result == portal.SUCCESS:
            _save_found(self._settings, latitude, longitude)
            self._settings.set_string('location-source', _AUTOMATIC)
        else:
            self.add_toast(Adw.Toast(title=_('Your location isn’t available')
                                     if result == portal.UNAVAILABLE else
                                     _('Daypaper isn’t allowed to know your location')))
        self._update()

    def _stop_locating(self):
        if self._cancel:
            self._cancel()
            self._cancel = None

    @Gtk.Template.Callback()
    def on_place_changed(self, *_args):
        if not self._updating:
            _save_place(self._settings, self.latitude_row.get_value(),
                        self.longitude_row.get_value(), 2)

    @Gtk.Template.Callback()
    def on_closed(self, *_args):
        self._stop_locating()
        for handler in self._handlers:
            self._settings.disconnect(handler)
        self._handlers = []
