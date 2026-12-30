"""The Preferences window, and keeping the automatic location up to date."""

import os
from gettext import gettext as _

from gi.repository import Adw, Gio, GLib, Gtk, Pango

from . import cities, library, metadata, portal, solar

_RESOURCES = '/io/github/martineick/daypaper'
_CITIES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       'cities', 'cities.zip')
_TIME_ZONE, _AUTOMATIC, _CITY, _MANUAL = 'time-zone', 'automatic', 'city', 'manual'
_SOURCES = [_TIME_ZONE, _AUTOMATIC, _CITY, _MANUAL]  # in the order they are listed


def _save_place(settings, latitude, longitude, digits):
    place = GLib.Variant('(dd)', (round(latitude, digits), round(longitude, digits)))
    settings.set_value('location', place)


def _save_found(settings, latitude, longitude):
    _save_place(settings, latitude, longitude, 1)  # about 10 km, which is plenty


class _CityFactory(Gtk.SignalListItemFactory):
    """Shows the part of a city's text before the tab. The rest is only searched.

    The usual one would show all of it. This one has the same tick at the choice.
    """

    def __init__(self, row, ticks):
        super().__init__()
        self._row = row
        self._ticks = ticks
        self._handlers = {}
        self.connect('setup', self._on_setup)
        self.connect('bind', self._on_bind)
        self.connect('unbind', self._on_unbind)

    def _on_setup(self, _factory, item):
        box = Gtk.Box(spacing=6)
        box.append(Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END))
        if self._ticks:
            box.append(Gtk.Image(icon_name='object-select-symbolic',
                                 accessible_role=Gtk.AccessibleRole.PRESENTATION))
        item.set_child(box)

    def _on_bind(self, _factory, item):
        text = item.get_child().get_first_child()
        label = item.get_item().get_string().split('\t')[0]
        text.set_label(label)
        item.set_accessible_label(label)
        if self._ticks:
            def update(*_args):
                chosen = self._row.get_selected_item() is item.get_item()
                text.get_next_sibling().set_opacity(chosen)
            update()
            self._handlers[item] = self._row.connect('notify::selected-item', update)

    def _on_unbind(self, _factory, item):
        if self._ticks:
            self._row.disconnect(self._handlers.pop(item))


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
    location_group = Gtk.Template.Child()
    source_row = Gtk.Template.Child()
    city_row = Gtk.Template.Child()
    latitude_row = Gtk.Template.Child()
    longitude_row = Gtk.Template.Child()

    def __init__(self, application):
        super().__init__()
        self._portal = application.portal
        self._cancel = None  # set while waiting for the location
        self._updating = False
        self._cities = None  # read when first needed
        self._zone = None    # whose cities are read, while the others aren't
        self._complete = False
        self.city_row.set_factory(_CityFactory(self.city_row, False))
        self.city_row.set_list_factory(_CityFactory(self.city_row, True))
        self._settings = Gio.Settings.new(application.get_application_id())
        self._settings.bind('blend', self.blend_row, 'active', Gio.SettingsBindFlags.DEFAULT)
        self._handlers = [self._settings.connect(f'changed::{key}', self._update)
                          for key in ('location', 'location-source')]
        self._handlers.append(self._settings.connect('changed::current', self._update_use))
        self._update_use()
        self._update()

    def _update_use(self, *_args):
        """Say what the location is for, and if the wallpaper in use ignores it."""
        text = _('Used for wallpapers that follow the sun. It stays on this computer.')
        current = library.find(self._settings.get_string('current'))
        if current and current.schedule.kind != metadata.SOLAR:
            text += '\n' + _('The current wallpaper doesn’t follow the sun, '
                            'so the location isn’t used.')
        self.location_group.set_description(text)

    def _update(self, *_args):
        if self._cancel:
            return
        self._updating = True
        source = self._settings.get_string('location-source')
        place = solar.chosen_place(self._settings) or solar.coordinates()
        self.source_row.set_selected(_SOURCES.index(source))
        self.source_row.set_subtitle(self._describe(source, place))
        if source == _CITY:
            self._show_city(place)
        self.city_row.set_visible(source == _CITY and bool(self._cities))
        for row, value in zip((self.latitude_row, self.longitude_row), place):
            row.set_visible(source == _MANUAL)
            if abs(row.get_value() - value) > 0.005:
                row.set_value(value)
        self._updating = False

    def _load_cities(self):
        """List the cities in this time zone, and the others shortly after."""
        if self._cities is None:
            self._cities, self._zone = cities.in_zone(_CITIES, solar.zone_name())
            self.city_row.set_model(Gtk.StringList())
            self._list_cities(self._cities)
            GLib.idle_add(self._load_others, priority=GLib.PRIORITY_LOW)

    def _load_others(self):
        if not self._complete:
            self._complete = True
            others = cities.elsewhere(_CITIES, self._zone)
            self._cities += others
            self._list_cities(others)
        return GLib.SOURCE_REMOVE

    def _list_cities(self, added):
        updating, self._updating = self._updating, True
        model = self.city_row.get_model()
        model.splice(model.get_n_items(), 0, [f'{city[0]}\t{city[3]}' for city in added])
        self._updating = updating

    def _find_city(self, place):
        """Return the index of the city at the place, or None."""
        return next((index for index, city in enumerate(self._cities)
                     if city[1:3] == place), None)

    def _nearest_city(self, place):
        """Return the city nearest to the place, or None if there is no list."""
        self._load_cities()
        city = cities.nearest(place, self._cities)
        if city is None or not cities.is_near(place, city):
            self._load_others()
            city = cities.nearest(place, self._cities)
        return city

    def _show_city(self, place):
        """Select the city at the place, or else the one nearest to it."""
        self._load_cities()
        index = self._find_city(place)
        if index is None:  # chosen in another time zone
            self._load_others()
            index = self._find_city(place)
        if index is None:  # and too small to be listed from here
            city = cities.find(_CITIES, place)
            if city:
                index = len(self._cities)
                self._cities.append(city)
                self._list_cities([city])
        if index is None and self._cities:
            index = self._cities.index(cities.nearest(place, self._cities))
        if index is not None:
            self.city_row.set_selected(index)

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
        elif source == _CITY:
            # Start from the city nearest to the place used so far, which
            # is kept as it is if there is no list.
            place = solar.chosen_place(self._settings) or solar.coordinates()
            city = self._nearest_city(place)
            if city:
                place = city[1:3]
            _save_place(self._settings, *place, 2)
        elif source == _MANUAL:
            # Start from the place used so far.
            place = solar.chosen_place(self._settings) or solar.coordinates()
            _save_place(self._settings, *place, 2)
        self._settings.set_string('location-source', source)
        self._update()

    def _locate(self):
        self.source_row.set_subtitle(_('Finding your location…'))
        for row in (self.city_row, self.latitude_row, self.longitude_row):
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
                                     _('Location access was refused')))
        self._update()

    def _stop_locating(self):
        if self._cancel:
            self._cancel()
            self._cancel = None

    @Gtk.Template.Callback()
    def on_city_changed(self, *_args):
        if self._updating:
            return
        selected = self.city_row.get_selected()
        if selected < len(self._cities or []):
            _save_place(self._settings, *self._cities[selected][1:3], 2)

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
