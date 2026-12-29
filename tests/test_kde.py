import os
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.environ.get('DAYPAPER_PATH', ''))

from daypaper import kde  # noqa: E402

NAMES = {value: name for name, value in kde._COLORS.items()}


def shared(colors):
    """Answer like KDE's portal would for a colour scheme."""
    def setting(namespace, key, default):
        color = colors.get(NAMES.get((namespace.removeprefix('org.kde.kdeglobals.'), key)))
        return ','.join(map(str, color)) if color else default
    return setting


class Kde(unittest.TestCase):
    def test_only_on_kde(self):
        for desktop, expected in (('KDE', True), ('kde:plasma', True), ('GNOME', False),
                                  ('ubuntu:GNOME', False), ('', False)):
            with mock.patch.dict(os.environ, XDG_CURRENT_DESKTOP=desktop):
                self.assertEqual(kde.is_kde(), expected, desktop)

    def test_colors(self):
        self.assertEqual(kde.parse_color('61,174,233'), (61, 174, 233))
        self.assertEqual(kde.parse_color('61,174,233,128'), (61, 174, 233))
        for bad in ('', '1,2', '1,2,300', '#ffffff', '1,2,3;}', 'red', None, 5):
            self.assertIsNone(kde.parse_color(bad), bad)

    def test_fonts(self):
        self.assertEqual(kde.parse_font('Noto Sans,10,-1,5,400,0,0,0'), 'Noto Sans 10')
        self.assertEqual(kde.parse_font('Fira Sans,11.5,-1,5'), 'Fira Sans 11.5')
        for bad in ('', 'Noto Sans', 'Noto Sans,999,-1', 'x"; } * {,10,', None):
            self.assertEqual(kde.parse_font(bad), kde._FONT, bad)

    def test_custom_scheme(self):
        custom = kde.BREEZE_DARK | {'window': (10, 20, 30), 'accent': (200, 30, 90)}
        colors = kde.read_colors(shared(custom), dark=True)
        self.assertEqual(colors, custom)
        self.assertIn('--window-bg-color: rgb(10,20,30);', kde.stylesheet(colors))
        self.assertIn('--accent-bg-color: rgb(200,30,90);', kde.stylesheet(colors))

    def test_incomplete_scheme_falls_back_as_a_whole(self):
        partial = {'window': (10, 20, 30)}
        self.assertEqual(kde.read_colors(shared(partial), dark=False), kde.BREEZE_LIGHT)
        self.assertEqual(kde.read_colors(shared({}), dark=True), kde.BREEZE_DARK)

    def test_contrast(self):
        self.assertAlmostEqual(kde.contrast((0, 0, 0), (255, 255, 255)), 21, places=1)
        for scheme in (kde.BREEZE_LIGHT, kde.BREEZE_DARK):
            colors = kde.variables(scheme)
            for text, background in (
                    ('window-fg-color', 'window-bg-color'), ('view-fg-color', 'view-bg-color'),
                    ('headerbar-fg-color', 'headerbar-bg-color'),
                    ('accent-fg-color', 'accent-bg-color'), ('accent-color', 'view-bg-color'),
                    ('kde-button-text-color', 'kde-button-color'),
                    ('kde-button-text-color', 'kde-default-color')):
                self.assertGreaterEqual(
                    kde.contrast(colors[text], colors[background]), 4.5, (text, background))


class Loading(unittest.TestCase):
    def test_module_does_not_load_gtk(self):
        code = ('import sys; sys.path.insert(0, sys.argv[1]); import daypaper.kde; '
                'sys.exit(any("Gtk" in name for name in sys.modules))')
        subprocess.run([sys.executable, '-c', code, os.environ['DAYPAPER_PATH']], check=True)


if __name__ == '__main__':
    unittest.main()
