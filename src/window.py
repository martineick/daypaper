"""The main window."""

import locale
import os
import time
from datetime import datetime
from gettext import gettext as _
from gettext import ngettext

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from . import day, library, metadata, portal, preferences, previews, solar, wallpaper
from .mix import Mix
from .worker import Worker

_RESOURCES = '/io/github/martineick/daypaper'
_FIND_URL = 'https://www.dynamicwallpaper.club/'
PREPARED = 'prepared'  # the notification about a conversion
_THUMBNAIL_INTERVAL = 60  # seconds
_PLAY_TIME = 18000  # milliseconds for a whole day
_PLAY_BLEND = 600   # milliseconds a fade takes at least while playing
# The same as part of the day, in seconds.
_PLAYED_BLEND = 86400 * _PLAY_BLEND // _PLAY_TIME
_HEIC_TYPES = ('image/heic', 'image/heif', 'image/heic-sequence', 'image/heif-sequence')


def _kind_text(kind):
    return {
        metadata.CLOCK: _('Follows the clock'),
        metadata.SOLAR: _('Follows the sun'),
        metadata.APPEARANCE: _('Follows light and dark style'),
        metadata.EVEN: _('Changes evenly through the day'),
        metadata.SINGLE: _('Doesn’t change'),
    }[kind]


def _summary(schedule):
    count = len(schedule.images)
    images = ngettext('{} image', '{} images', count).format(count)
    return f'{images} · {_kind_text(schedule.kind)}'


def result_text(result):
    return {
        portal.SUCCESS: _('Wallpaper set'),
        portal.DENIED: _('The wallpaper wasn’t changed. Check that Daypaper is allowed to '
                         'change it in your system’s settings.'),
        portal.UNAVAILABLE: _('Your desktop doesn’t let apps change the wallpaper'),
        wallpaper.NOT_KEPT: _('Wallpaper set. Allow Daypaper to run in the background '
                               'to keep it changing.'),
        wallpaper.FAILED: _('Couldn’t set the wallpaper'),
    }[result]


def error_text(code):
    return {
        'not-heic': _('This isn’t a HEIC file, or it is damaged'),
        'damaged': _('The file is damaged and can’t be read'),
        'codec': _('Support for HEIC images is missing. Install HEVC support for libheif, '
                   'then try again.'),
        'disk-full': _('There isn’t enough free disk space'),
        'write': _('The wallpaper couldn’t be read or saved'),
        'memory': _('There isn’t enough free memory'),
    }.get(code, _('Something went wrong while reading the file'))


def _set_accessible(widget, property, text):
    # Labels that GTK and libadwaita refer to themselves would win over the text.
    relation = {
        Gtk.AccessibleProperty.LABEL: Gtk.AccessibleRelation.LABELLED_BY,
        Gtk.AccessibleProperty.DESCRIPTION: Gtk.AccessibleRelation.DESCRIBED_BY,
    }.get(property)
    if relation is not None:
        widget.reset_relation(relation)
    widget.update_property([property], [text])


def _resize_thumbnail(row, narrow):
    width, height = (96, 54) if narrow else (160, 90)
    row.thumbnail.set_size_request(width, height)
    row.thumbnail_width.set_maximum_size(width)
    row.thumbnail_height.set_maximum_size(height)


@Gtk.Template(resource_path=f'{_RESOURCES}/ui/wallpaper-row.ui')
class WallpaperRow(Adw.ActionRow):
    __gtype_name__ = 'DaypaperWallpaperRow'

    thumbnail = Gtk.Template.Child()
    thumbnail_width = Gtk.Template.Child()
    thumbnail_height = Gtk.Template.Child()
    active_mark = Gtk.Template.Child()
    active_label = Gtk.Template.Child()
    delete_button = Gtk.Template.Child()

    def __init__(self, item, active, narrow):
        super().__init__()
        self.item = item
        self._shown = None  # the arguments of show_images
        self.set_title(GLib.markup_escape_text(item.name))
        self.set_subtitle(f'{_kind_text(item.schedule.kind)} · '
                          f'{GLib.format_size(item.disk_size)}')
        # The same button is on every row, so say which wallpaper it is for.
        _set_accessible(self.delete_button, Gtk.AccessibleProperty.LABEL,
                        _('Delete “{}”').format(item.name))
        self.set_active(active)
        self.set_narrow(narrow)

    def show_images(self, image, following, fraction):
        """Show an image, or a mix of two, as day.mix_now returns them.

        Returns the images whose small version is missing.
        """
        if self._shown == (image, following, fraction):
            return []
        pictures = {}
        needed = {image, following} if fraction else {image}
        for index in needed:
            try:
                pictures[index] = Gdk.Texture.new_from_filename(self.item.thumbnail_path(index))
            except GLib.Error:
                pass
        if len(pictures) == len(needed):
            self._shown = image, following, fraction
        if fraction and len(pictures) == 2:
            self.thumbnail.set_paintable(Mix(pictures[image], pictures[following], fraction))
        elif image in pictures:
            self.thumbnail.set_paintable(pictures[image])
        elif not self.thumbnail.get_paintable():
            self.thumbnail.set_filename(self.item.thumbnail)
        return sorted(needed - pictures.keys())

    def set_active(self, active):
        self.active_mark.set_visible(active)
        details = [_('Current wallpaper')] if active else []
        _set_accessible(self, Gtk.AccessibleProperty.DESCRIPTION,
                        ' · '.join([*details, self.get_subtitle()]))

    def set_narrow(self, narrow):
        _resize_thumbnail(self, narrow)
        self.active_label.set_visible(not narrow)


@Gtk.Template(resource_path=f'{_RESOURCES}/ui/converting-row.ui')
class ConvertingRow(Adw.PreferencesRow):
    """A wallpaper whose images are being made."""

    __gtype_name__ = 'DaypaperConvertingRow'

    thumbnail = Gtk.Template.Child()
    thumbnail_width = Gtk.Template.Child()
    thumbnail_height = Gtk.Template.Child()
    name_label = Gtk.Template.Child()
    progress_bar = Gtk.Template.Child()
    status_label = Gtk.Template.Child()
    cancel_button = Gtk.Template.Child()

    def __init__(self, conversion, narrow):
        super().__init__()
        self._conversion = conversion
        self.set_title(GLib.markup_escape_text(conversion.name))
        self.name_label.set_label(conversion.name)
        _set_accessible(self.progress_bar, Gtk.AccessibleProperty.LABEL, conversion.name)
        _set_accessible(self.cancel_button, Gtk.AccessibleProperty.LABEL,
                        _('Cancel “{}”').format(conversion.name))
        self.cancel_button.connect('clicked', lambda _button: conversion.cancel())
        self.set_narrow(narrow)
        if conversion.previews:
            self.thumbnail.set_paintable(next(iter(conversion.previews.values())))
        self.update()

    def update(self):
        done, total = self._conversion.done, self._conversion.total
        self.progress_bar.set_fraction(done / total)
        self.status_label.set_label(
            _('Image {done} of {total} · You can close the window').format(
                done=min(done + 1, total), total=total))
        picture = self._conversion.previews.get(self._conversion.index)
        if picture:
            self.thumbnail.set_paintable(picture)

    def set_narrow(self, narrow):
        _resize_thumbnail(self, narrow)


@Gtk.Template(resource_path=f'{_RESOURCES}/ui/window.ui')
class Window(Adw.ApplicationWindow):
    __gtype_name__ = 'DaypaperWindow'

    toasts = Gtk.Template.Child()
    navigation = Gtk.Template.Child()
    home_stack = Gtk.Template.Child()
    home_open_button = Gtk.Template.Child()
    library_list = Gtk.Template.Child()
    preview_page = Gtk.Template.Child()
    preview_stack = Gtk.Template.Child()
    error_status = Gtk.Template.Child()
    notice = Gtk.Template.Child()
    picture_clamp = Gtk.Template.Child()
    picture = Gtk.Template.Child()
    time_box = Gtk.Template.Child()
    play_button = Gtk.Template.Child()
    time_label = Gtk.Template.Child()
    time_scale = Gtk.Template.Child()
    style_toggle = Gtk.Template.Child()
    summary_label = Gtk.Template.Child()
    options_group = Gtk.Template.Child()
    size_row = Gtk.Template.Child()
    stop_button = Gtk.Template.Child()
    set_button = Gtk.Template.Child()

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._file = None  # what the preview shows, or
        self._item = None  # a wallpaper from the list
        self._schedule = None
        self._entries = []
        self._twelve_hours = False
        self._previews = {}
        self._preview_worker = None
        self._conversion = None
        self._conversion_handlers = []
        self._converting_row = None
        self._deleting = {}
        self._closed = False
        self._thumbnail_worker = None
        self._thumbnails_tried = set()
        self._narrow = False
        self._play_start = 0

        app_id = self.get_application().get_application_id()
        self._settings = Gio.Settings.new(app_id)
        self._settings.connect('changed::current', self._on_current_changed)
        self._portal = self.get_application().portal
        self._controller = self.get_application().controller
        for key in ('blend', 'location', 'location-source'):
            self._settings.connect(f'changed::{key}', self._on_preferences_changed)
        self._settings.bind('window-width', self, 'default-width', Gio.SettingsBindFlags.DEFAULT)
        self._settings.bind('window-height', self, 'default-height', Gio.SettingsBindFlags.DEFAULT)
        self._settings.bind('image-size', self.size_row, 'selected',
                            Gio.SettingsBindFlags.DEFAULT)

        self._player = Adw.TimedAnimation(
            # Not the slider: it is hidden for a moment when the layout changes with the
            # window's size, and that would end the animation.
            widget=self, value_from=0, value_to=1440, duration=_PLAY_TIME,
            repeat_count=0,  # day after day, until it is paused
            easing=Adw.Easing.LINEAR, target=Adw.CallbackAnimationTarget.new(self._on_playing),
            # Not decoration: it is what the button is for.
            follow_enable_animations_setting=False)
        self._player.connect('notify::state', self._on_player_state)

        for name, callback in (('open', self._on_open), ('find', self._on_find)):
            action = Gio.SimpleAction.new(name, None)
            action.connect('activate', callback)
            self.add_action(action)

        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect('drop', self._on_drop)
        self.toasts.add_controller(drop)  # covers the window, and can show an outline

        self.connect('notify::is-active', self._on_active_changed)
        self._watch_conversion()
        if not self._conversion:
            library.clean_up()
        self._show_library()
        self._thumbnail_timer = GLib.timeout_add_seconds(
            _THUMBNAIL_INTERVAL, self._on_thumbnail_interval)
        self._style_handler = Adw.StyleManager.get_default().connect(
            'notify::dark', self._update_thumbnails)
        self.navigation.connect('notify::visible-page', self._update_thumbnails)
        preferences.refresh_location(self._portal, self._settings)

    def _on_active_changed(self, *_args):
        if self.is_active():
            self.get_application().withdraw_notification(PREPARED)

    # Size

    @Gtk.Template.Callback()
    def on_narrow(self, *_args):
        self._set_narrow(True)

    @Gtk.Template.Callback()
    def on_wide(self, *_args):
        self._set_narrow(False)

    def _set_narrow(self, narrow):
        self._narrow = narrow
        # GTK is in the middle of its layout here, and ignores new sizes until after.
        GLib.idle_add(self._resize_rows, priority=GLib.PRIORITY_HIGH_IDLE)

    def _resize_rows(self):
        for row in self.library_list:
            row.set_narrow(self._narrow)
        return GLib.SOURCE_REMOVE

    # Library

    def _show_library(self):
        focused = self._focused_row()
        self.library_list.remove_all()
        self._converting_row = None
        converting = self._conversion and not self._conversion.stored
        if converting:
            self._converting_row = ConvertingRow(self._conversion, self._narrow)
            self.library_list.append(self._converting_row)
        items = [w for w in library.wallpapers() if w.id not in self._deleting]
        for item in items:
            row = WallpaperRow(item, self._controller.is_active(item), self._narrow)
            row.connect('activated', self._on_row_activated)
            row.delete_button.connect('clicked', self._on_delete, row)
            self.library_list.append(row)
        self._update_thumbnails()
        used = bool(items or converting)
        self.home_stack.set_visible_child_name('library' if used else 'empty')
        self.home_open_button.set_visible(used)
        if focused:
            self._focus_row(*focused)

    def _on_thumbnail_interval(self):
        self._update_thumbnails()
        return GLib.SOURCE_CONTINUE

    def _update_thumbnails(self, *_args):
        """Let each wallpaper look as it would on the desktop now."""
        rows = [row for row in self.library_list if row is not self._converting_row]
        if self._closed or not rows or self.navigation.get_visible_page() is self.preview_page:
            return  # done when the list is back
        solar.follow_zone()
        # Asking the desktop takes a moment, so only do it if it matters.
        dark = (any(row.item.schedule.kind == metadata.APPEARANCE for row in rows)
                and self._portal.is_dark())
        now = datetime.now()
        place = solar.chosen_place(self._settings)
        mixing = self._settings.get_boolean('blend')
        missing = []
        for row in rows:
            image, following, fraction = day.mix_now(row.item.schedule, now, dark, place)
            for index in row.show_images(image, following, fraction if mixing else 0):
                target = row.item.thumbnail_path(index)
                if target not in self._thumbnails_tried:
                    missing.append((row.item.image_path(index), target))
        if missing and not self._thumbnail_worker:
            self._make_thumbnails(missing)

    def _make_thumbnails(self, missing):
        """For older wallpapers, which have a small version of only one image."""
        def on_event(_event):
            self._thumbnail_worker = None
            self._update_thumbnails()

        self._thumbnails_tried.update(target for _source, target in missing)
        try:
            self._thumbnail_worker = Worker(
                ['thumbnails', *(path for pair in missing for path in pair)], on_event)
        except GLib.Error:
            pass  # the list shows what it has

    def _focused_row(self):
        """Return the (position, wallpaper ID) of the row with the keyboard focus."""
        focus = self.get_focus()
        for position, row in enumerate(self.library_list):
            if focus and (focus is row or focus.is_ancestor(row)):
                return position, None if row is self._converting_row else row.item.id
        return None

    def _focus_row(self, position, identifier):
        """Focus a wallpaper, or what took its place, so that the keyboard stays there."""
        rows = list(self.library_list)
        if not rows:
            self.home_stack.child_focus(Gtk.DirectionType.TAB_FORWARD)
            return
        row = next((row for row in rows if row is not self._converting_row
                    and row.item.id == identifier), rows[min(position, len(rows) - 1)])
        if row is self._converting_row:
            row.cancel_button.grab_focus()
        else:
            row.grab_focus()

    def _on_current_changed(self, *_args):
        for row in self.library_list:
            if row is not self._converting_row:
                row.set_active(self._controller.is_active(row.item))
        self._update_set_button()

    def _on_row_activated(self, row):
        item = row.item
        self._show_preview(item.name, item=item)
        self._load_previews('preview-stored', item.folder, item.info_path)

    def _apply(self, item):
        application = self.get_application()

        def on_applied(result):
            application.release()
            if result:
                self._toast(result_text(result))

        application.hold()  # finish even if the window is closed
        self._controller.apply(item, on_applied)

    @Gtk.Template.Callback()
    def on_stop_clicked(self, _button):
        application = self.get_application()
        application.hold()  # finish even if the window is closed
        self._controller.stop(lambda _result: application.release())
        self.set_button.grab_focus()  # the other button is gone
        self._toast(_('The wallpaper will stay as it is now'))

    def _toast(self, title):
        self.toasts.dismiss_all()  # only the latest message matters
        self.toasts.add_toast(Adw.Toast(title=title, use_markup=False))

    def _on_delete(self, _button, row):
        item = row.item
        toast = Adw.Toast(title=_('“{}” deleted').format(item.name),
                          button_label=_('_Undo'), use_markup=False)
        toast.connect('button-clicked', self._on_undo_delete, item)
        toast.connect('dismissed', self._on_delete_final, item)
        self.toasts.dismiss_all()
        self._deleting[item.id] = item
        self._show_library()
        self.toasts.add_toast(toast)

    def _on_undo_delete(self, _toast, item):
        self._deleting.pop(item.id, None)
        self._show_library()
        if self.library_list.get_mapped():
            self._focus_row(0, item.id)  # the button that had the focus is gone

    def _on_delete_final(self, _toast, item):
        if not self._deleting.get(item.id):
            return  # undone, or on its way
        self._deleting[item.id] = None  # hidden from the list until it is gone
        application = self.get_application()

        def on_deleted(result):
            application.release()
            del self._deleting[item.id]
            if result != portal.SUCCESS:
                self._show_library()
                self._toast(_('“{}” is still your wallpaper, so it wasn’t deleted')
                            .format(item.name))

        application.hold()  # finish even if the window is closed
        self._controller.delete(item, on_deleted)

    # Opening

    def _on_open(self, *_args):
        images = Gtk.FileFilter(name=_('HEIC Images'))
        for mime_type in _HEIC_TYPES:
            images.add_mime_type(mime_type)
        for suffix in ('heic', 'heif'):
            images.add_suffix(suffix)
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(images)
        dialog = Gtk.FileDialog(title=_('Open Wallpaper'), filters=filters, modal=True)
        dialog.open(self, None, self._on_open_finished)

    def _on_find(self, *_args):
        def on_launched(launcher, result):
            try:
                launcher.launch_finish(result)
            except GLib.Error as error:
                if not error.matches(Gtk.dialog_error_quark(), Gtk.DialogError.DISMISSED):
                    self._toast(_('Couldn’t open your browser'))
        Gtk.UriLauncher.new(_FIND_URL).launch(self, None, on_launched)

    def _on_open_finished(self, dialog, result):
        try:
            self.open_file(dialog.open_finish(result))
        except GLib.Error:
            pass  # closed without choosing

    def _on_drop(self, _target, files, _x, _y):
        files = files.get_files()
        if not files:
            return False
        self.open_file(files[0])
        return True

    def open_file(self, file):
        if not file.get_path():
            self._toast(_('Only files on this computer can be opened'))
            return
        path = file.get_path()
        name = os.path.splitext(GLib.filename_display_basename(path))[0]
        self._show_preview(name, file=file)
        self._load_previews('preview', path, path)

    def _load_previews(self, command, source, key):
        try:
            self._preview_worker = previews.Loader(
                [command, source, previews.folder(key)], Gdk.Texture.new_from_filename,
                self._on_preview_event)
        except (OSError, GLib.Error):
            self._show_error('crashed')

    def _show_preview(self, name, file=None, item=None):
        """Go to the preview, which fills up as the images arrive."""
        self._close_preview()
        self._file, self._item = file, item
        self.preview_page.set_title(name)
        self.options_group.set_visible(not item)  # its images have a size already
        self._update_set_button()
        self.preview_stack.set_visible_child_name('loading')
        self.notice.set_revealed(False)
        self.set_button.set_visible(False)
        if self.navigation.get_visible_page() is not self.preview_page:
            self.navigation.push(self.preview_page)

    def _update_set_button(self):
        """The wallpaper in use can be set again, if something else changed the desktop."""
        current = bool(self._item) and self._controller.is_active(self._item)
        self.stop_button.set_visible(current and self._item.schedule.changes)
        self.set_button.set_label(_('_Set Again') if current else _('_Set as Wallpaper'))
        if current:
            self.set_button.remove_css_class('suggested-action')
        else:
            self.set_button.add_css_class('suggested-action')
        if self._schedule:
            self._update_summary()

    def _close_preview(self):
        self._player.pause()
        if self._preview_worker:
            self._preview_worker.cancel()
            self._preview_worker = None
        self._previews = {}
        self._schedule = None
        self.picture.set_paintable(None)

    # Preview

    def _on_preview_event(self, event):
        if event['event'] == 'info':
            self._show_schedule(metadata.Schedule.from_dict(event['schedule']))
        elif event['event'] == 'image':
            if not self._previews:
                self._announce(_('Preview ready'), _summary(self._schedule),
                               self.notice.get_title() if self.notice.get_revealed() else '')
            self._previews[event['index']] = event['picture']
            self._update_summary()
            self._update_picture()
            self.preview_stack.set_visible_child_name('preview')
            self.set_button.set_visible(True)
        elif event['event'] == 'error':
            self._preview_worker = None
            self._show_error(event['code'])
        else:
            self._preview_worker = None

    def _update_summary(self):
        text, done, total = (_summary(self._schedule), len(self._previews),
                             len(self._schedule.images))
        if self._item and self._controller.is_active(self._item):
            text += ' · ' + _('Current wallpaper')
        if self._preview_worker and done < total:
            text += ' · ' + _('Loading {done} of {total}').format(done=done + 1, total=total)
        self.summary_label.set_label(text)

    def _show_error(self, code):
        self.error_status.set_description(error_text(code))
        self._announce(self.error_status.get_title(), error_text(code))
        self.preview_stack.set_visible_child_name('error')
        self.set_button.set_visible(False)
        self.notice.set_revealed(False)

    def _announce(self, *texts):
        """Tell screen readers what appeared. Toasts do this by themselves."""
        context = self.get_at_context()
        # What GTK uses when the desktop has no accessibility service. It can't
        # announce anything, and GTK crashes when it is asked to.
        if context and context.__gtype__.name == 'GtkTestATContext':
            return
        self.announce('\n'.join(text for text in texts if text),
                      Gtk.AccessibleAnnouncementPriority.MEDIUM)

    def _show_schedule(self, schedule):
        self._schedule = schedule
        self._update_summary()
        self.time_box.set_visible(schedule.is_dynamic)
        self.style_toggle.set_visible(schedule.kind == metadata.APPEARANCE)
        self.notice.set_title({
            metadata.EVEN: _('This file has no schedule, so its images are spread evenly '
                             'over the day'),
            metadata.SINGLE: _('This is an ordinary picture, so it won’t change '
                               'during the day'),
        }.get(schedule.kind, ''))
        self.notice.set_revealed(
            not self._item and schedule.kind in (metadata.EVEN, metadata.SINGLE))
        if schedule.is_dynamic:
            solar.follow_zone()
            self._load_entries()
            self._twelve_hours = self._uses_twelve_hours()
            now = time.localtime()
            self.time_scale.set_value(now.tm_hour * 60 + now.tm_min)
        dark = Adw.StyleManager.get_default().get_dark()
        self.style_toggle.set_active_name('dark' if dark else 'light')
        self._update_time()

    def _load_entries(self):
        self._entries = day.day_entries(self._schedule, None, solar.chosen_place(self._settings))
        self.time_scale.clear_marks()
        for start, _image in self._entries:
            self.time_scale.add_mark(start / 60, Gtk.PositionType.BOTTOM, None)

    def _on_preferences_changed(self, *_args):
        self._update_thumbnails()
        if self._schedule and self._schedule.is_dynamic:
            self._load_entries()
            self._update_time()
            self._update_picture()

    def _uses_twelve_hours(self):
        setting = self._portal.setting('org.gnome.desktop.interface', 'clock-format', None)
        if setting:
            return setting == '12h'
        return any(code in locale.nl_langinfo(locale.T_FMT) for code in ('%r', '%I', '%l', '%p'))

    def _update_time(self):
        minutes = int(self.time_scale.get_value())
        moment = GLib.DateTime.new_local(2000, 1, 1, minutes // 60, minutes % 60, 0)
        text = moment.format('%-I:%M %p' if self._twelve_hours else '%H:%M')
        self.time_label.set_label(text)
        # While playing, a screen reader would read out every step.
        if self._schedule and self._schedule.is_dynamic and not self._is_playing():
            images = self._schedule.images
            number = images.index(day.image_at(self._entries, minutes * 60)) + 1
            _set_accessible(self.time_scale, Gtk.AccessibleProperty.VALUE_TEXT,
                            _('{time}, image {number} of {total}').format(
                                time=text, number=number, total=len(images)))

    def _update_picture(self):
        if not self._schedule or not self._previews:
            return
        if self._schedule.is_dynamic:
            seconds = self.time_scale.get_value() * 60
            # Playing mixes in this process, so it can take finer steps than the desktop.
            blend, step = (_PLAYED_BLEND, 60) if self._is_playing() else (day.BLEND, day.STEP)
            wanted, following, fraction = day.mix_at(self._entries, seconds, blend, step)
            if (fraction and self._schedule.kind != metadata.EVEN
                    and self._settings.get_boolean('blend')
                    and wanted in self._previews and following in self._previews):
                self.picture.set_paintable(
                    Mix(self._previews[wanted], self._previews[following], fraction))
                return
        elif self._schedule.kind == metadata.APPEARANCE:
            dark = self.style_toggle.get_active_name() == 'dark'
            wanted = self._schedule.dark if dark else self._schedule.light
        else:
            wanted = 0
        # Until everything is loaded, show the closest image there is.
        nearest = min(self._previews, key=lambda index: abs(index - wanted))
        self.picture.set_paintable(self._previews[nearest])

    @Gtk.Template.Callback()
    def on_time_changed(self, _scale):
        self._update_time()
        self._update_picture()

    # Playing the day

    def _is_playing(self):
        return self._player.get_state() == Adw.AnimationState.PLAYING

    @Gtk.Template.Callback()
    def on_play_clicked(self, _button):
        if self._is_playing():
            self._player.pause()
        else:
            self._play_start = self.time_scale.get_value()
            self._player.reset()
            self._player.play()

    def _on_playing(self, minutes):
        # Resetting reports 0, which leaves the slider where it is.
        self.time_scale.set_value((self._play_start + minutes) % 1440)

    def _on_player_state(self, *_args):
        playing = self._is_playing()
        self.play_button.set_icon_name(
            'media-playback-pause-symbolic' if playing else 'media-playback-start-symbolic')
        self.play_button.set_tooltip_text(_('Pause') if playing else _('Play Day'))
        self._update_time()

    @Gtk.Template.Callback()
    def on_time_dragged(self, *_args):
        self._player.pause()
        return Gdk.EVENT_PROPAGATE

    @Gtk.Template.Callback()
    def on_style_changed(self, *_args):
        self._update_picture()

    @Gtk.Template.Callback()
    def on_preview_hidden(self, _page):
        self._close_preview()

    # Converting

    def _display_sizes(self):
        if self.size_row.get_selected() == 1:
            return 'original'
        sizes = []
        for monitor in self.get_display().get_monitors():
            area, scale = monitor.get_geometry(), monitor.get_scale()
            sizes.append(f'{round(area.width * scale)}x{round(area.height * scale)}')
        return ','.join(sizes) or 'original'

    @Gtk.Template.Callback()
    def on_set_clicked(self, _button):
        if self._item:
            self._apply(self._item)
            self.navigation.pop()
            return
        application = self.get_application()
        if application.conversion:
            self._toast(_('Wait for “{}” to finish first').format(application.conversion.name))
            return
        # Decoding twice at once would only slow both down.
        if self._preview_worker:
            self._preview_worker.cancel()
            self._preview_worker = None
        try:
            application.convert(
                path=self._file.get_path(), name=self.preview_page.get_title(),
                schedule=self._schedule, displays=self._display_sizes(),
                previews=self._previews)
        except (OSError, GLib.Error):
            self._toast(error_text('write'))
            return
        self._watch_conversion()
        self._show_library()
        self.navigation.pop()

    def _watch_conversion(self):
        conversion = self.get_application().conversion
        if conversion:
            self._conversion = conversion
            self._conversion_handlers = [
                conversion.connect('changed', self._on_conversion_changed),
                conversion.connect('begun', self._on_conversion_begun),
                conversion.connect('ended', self._on_conversion_ended)]

    def _on_conversion_changed(self, conversion):
        if conversion.stored:
            self._show_library()
        elif self._converting_row:
            self._converting_row.update()

    def _on_conversion_begun(self, _conversion, result):
        self._toast(_('Wallpaper set, preparing other images')
                    if result == portal.SUCCESS else result_text(result))

    def _on_conversion_ended(self, conversion, code, result):
        self._conversion = None
        self._show_library()
        if code:
            self._toast(error_text(code))
        elif result == portal.SUCCESS and conversion.total > 1:
            self._toast(_('“{}” is ready').format(conversion.name))
        elif result:
            self._toast(result_text(result))
        else:
            self.toasts.dismiss_all()  # what it says no longer applies

    def do_close_request(self):
        for handler in self._conversion_handlers:
            if self._conversion:  # it carries on without the window
                self._conversion.disconnect(handler)
        self._close_preview()
        if not self._closed:
            self._closed = True
            GLib.source_remove(self._thumbnail_timer)
            Adw.StyleManager.get_default().disconnect(self._style_handler)
        if self._thumbnail_worker:
            self._thumbnail_worker.cancel()
        for item in list(self._deleting.values()):
            if item:
                self._on_delete_final(None, item)
        return Adw.ApplicationWindow.do_close_request(self)
