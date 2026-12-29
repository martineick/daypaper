"""Dresses the app for KDE Plasma, in the user's own colours and font.

On other desktops this does nothing, and the app looks like any GNOME app.
"""

import os
import re

from . import portal

_KDE = 'org.kde.kdeglobals'  # how KDE's portal shares its settings
_ICONS = 'Daypaper-Breeze'
_COLORS = {
    'window': ('Colors:Window', 'BackgroundNormal'),
    'window-text': ('Colors:Window', 'ForegroundNormal'),
    'view': ('Colors:View', 'BackgroundNormal'),
    'view-text': ('Colors:View', 'ForegroundNormal'),
    'button': ('Colors:Button', 'BackgroundNormal'),
    'button-text': ('Colors:Button', 'ForegroundNormal'),
    'header': ('Colors:Header', 'BackgroundNormal'),
    'header-text': ('Colors:Header', 'ForegroundNormal'),
    'accent': ('Colors:Selection', 'BackgroundNormal'),
}
# KDE only stores colours after the user has picked a colour scheme.
BREEZE_LIGHT = {
    'window': (239, 240, 241), 'window-text': (35, 38, 41),
    'view': (255, 255, 255), 'view-text': (35, 38, 41),
    'button': (252, 252, 252), 'button-text': (35, 38, 41),
    'header': (222, 224, 226), 'header-text': (35, 38, 41),
    'accent': (61, 174, 233),
}
BREEZE_DARK = {
    'window': (32, 35, 38), 'window-text': (252, 252, 252),
    'view': (20, 22, 24), 'view-text': (252, 252, 252),
    'button': (41, 44, 48), 'button-text': (252, 252, 252),
    'header': (41, 44, 48), 'header-text': (252, 252, 252),
    'accent': (61, 174, 233),
}
_FONT = 'Noto Sans 10'


def is_kde():
    return 'KDE' in os.environ.get('XDG_CURRENT_DESKTOP', '').upper().split(':')


def parse_color(text):
    """Turn KDE's `r,g,b` into a tuple, or None."""
    match = re.fullmatch(r'(\d{1,3}),(\d{1,3}),(\d{1,3})(,\d{1,3})?', str(text))
    color = tuple(int(part) for part in match.groups()[:3]) if match else (256,)
    return color if max(color) < 256 else None


def parse_font(text):
    """Turn KDE's `Family,size,…` into the form GTK uses."""
    match = re.match(r'([\w .-]+),(\d+(?:\.\d+)?),', str(text))
    if not match or not 5 <= float(match[2]) <= 40:
        return _FONT
    return f'{match[1].strip()} {match[2]}'


def read_colors(setting, dark):
    """Return the user's colours, or Breeze if they aren't all there.

    Mixing the two could put light text on a light background.
    """
    colors = {name: parse_color(setting(f'{_KDE}.{group}', key, ''))
              for name, (group, key) in _COLORS.items()}
    if all(colors.values()):
        return colors
    return BREEZE_DARK if dark else BREEZE_LIGHT


def _luminance(color):
    linear = [c / 3294.6 if c <= 10 else ((c / 255 + 0.055) / 1.055) ** 2.4 for c in color]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(one, other):
    """Return the WCAG contrast ratio of two colours."""
    low, high = sorted((_luminance(one), _luminance(other)))
    return (high + 0.05) / (low + 0.05)


def mix(one, other, amount):
    """Return `one` with some of `other` in it, from 0 to 1."""
    return tuple(round(a + (b - a) * amount) for a, b in zip(one, other))


def _readable(color, background, text):
    """Move a colour towards the text colour until it can be read."""
    for step in range(11):
        result = mix(color, text, step / 10)
        if contrast(result, background) >= 4.5:
            break
    return result


def variables(colors):
    """Map KDE's colours to the ones libadwaita uses."""
    window, view, accent = colors['window'], colors['view'], colors['accent']
    dark_text, light_text = (0, 0, 0), (255, 255, 255)
    return {
        'window-bg-color': window,
        'window-fg-color': colors['window-text'],
        'view-bg-color': view,
        'view-fg-color': colors['view-text'],
        'card-bg-color': view,
        'card-fg-color': colors['view-text'],
        'headerbar-bg-color': colors['header'],
        'headerbar-fg-color': colors['header-text'],
        'headerbar-backdrop-color': window,
        'popover-bg-color': view,
        'popover-fg-color': colors['view-text'],
        'dialog-bg-color': window,
        'dialog-fg-color': colors['window-text'],
        'accent-bg-color': accent,
        'accent-fg-color': max(dark_text, light_text, key=lambda c: contrast(c, accent)),
        'accent-color': _readable(accent, view, colors['view-text']),
        'kde-button-color': colors['button'],
        'kde-button-text-color': colors['button-text'],
        'kde-border-color': mix(window, colors['window-text'], 0.2),
        'kde-default-color': mix(colors['button'], accent, 0.3),
    }


def stylesheet(colors):
    lines = [f'  --{name}: rgb({r},{g},{b});'
             for name, (r, g, b) in variables(colors).items()]
    return '\n'.join([':root {', *lines, '}', ''])


class Style:
    """Keeps the app looking like the user's KDE desktop."""

    def __init__(self, desktop, resources, icons):
        from gi.repository import Adw, Gdk, Gtk
        self._portal = desktop
        self._manager = Adw.StyleManager.get_default()
        self._display = Gdk.Display.get_default()
        self._settings = Gtk.Settings.get_default()
        self._context = Gtk.StyleContext
        self._priority = Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1
        self._colors, self._shapes = Gtk.CssProvider(), Gtk.CssProvider()
        self._shapes.load_from_resource(f'{resources}/kde.css')
        self._active = False

        # Outside a sandbox, the user's own icons are there already.
        theme = Gtk.IconTheme.get_for_display(self._display)
        installed = any(os.path.isfile(os.path.join(path, theme.get_theme_name(), 'index.theme'))
                        for path in theme.get_search_path())
        if theme.get_theme_name() == 'Adwaita' or not installed:
            theme.add_search_path(icons)
            self._settings.set_property('gtk-icon-theme-name', _ICONS)

        self._manager.connect('notify::dark', lambda *_args: self.update())
        self._manager.connect('notify::high-contrast', lambda *_args: self.update())
        desktop.watch(f'{_KDE}.General', self.update)
        desktop.watch(portal.APPEARANCE, self.update)
        self.update()

    def update(self):
        active = not self._manager.get_high_contrast()
        if active:
            self._colors.load_from_string(
                stylesheet(read_colors(self._portal.setting, self._manager.get_dark())))
        self._settings.set_property('gtk-font-name', parse_font(
            self._portal.setting(f'{_KDE}.General', 'font', '')))
        if active != self._active:
            change = (self._context.add_provider_for_display if active
                      else self._context.remove_provider_for_display)
            for provider in (self._colors, self._shapes):
                change(self._display, provider, *([self._priority] if active else []))
            self._active = active
