import os
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.environ.get('DAYPAPER_PATH', ''))

from daypaper import cities, solar  # noqa: E402

LIST = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    'data', 'cities', 'cities.zip')
TROMSO = ('Tromsø, Norway', 69.65, 18.96, 'Tromso')


class List(unittest.TestCase):
    def test_own_zone_and_others(self):
        near, zone = cities.in_zone(LIST, 'Europe/Oslo')
        self.assertEqual(zone, 'Europe/Oslo')
        self.assertIn(TROMSO, near)
        self.assertGreater(len(near), 500)
        far = cities.elsewhere(LIST, zone)
        self.assertGreater(len(far), 30000)
        self.assertNotIn(TROMSO, far)
        self.assertIn('Tokyo, Japan', [city[0] for city in far])

    def test_each_is_unique(self):
        # The settings keep only the place, so each has to lead back to its city.
        with zipfile.ZipFile(LIST) as archive:
            zones = [name for name in archive.namelist() if name != 'world']
        every = [city for zone in zones for city in cities.in_zone(LIST, zone)[0]]
        for unique in ({city[0] for city in every}, {city[1:3] for city in every}):
            self.assertEqual(len(unique), len(every))
        self.assertLessEqual(set(cities.elsewhere(LIST, None)), set(every))
        for label, latitude, longitude, _plain in every:
            self.assertTrue(-90 <= latitude <= 90 and -180 <= longitude <= 180, label)

    def test_old_and_unknown_zones(self):
        self.assertEqual(cities.in_zone(LIST, 'Asia/Calcutta')[1], 'Asia/Kolkata')
        for zone in ('Etc/UTC', 'No/Such', None):
            self.assertEqual(cities.in_zone(LIST, zone), ([], None))
        self.assertIn(TROMSO, cities.elsewhere(LIST, None))

    def test_find_in_any_zone(self):
        # Too small to be listed from other time zones.
        reine = ('Reine, Norway', 67.93, 13.09, '')
        self.assertNotIn(reine, cities.elsewhere(LIST, 'Europe/Paris'))
        self.assertEqual(cities.find(LIST, (67.93, 13.09)), reine)
        self.assertEqual(cities.find(LIST, TROMSO[1:3]), TROMSO)
        self.assertIsNone(cities.find(LIST, (69.0, 18.0)))

    def test_unusable(self):
        self.assertEqual(cities.elsewhere('/nonexistent', None), [])
        self.assertIsNone(cities.find('/nonexistent', (0.0, 0.0)))
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'cities.zip')
            for data in (b'broken\n', b'A\t\tnorth\t1\n', b'\xff\xfe\n'):
                with zipfile.ZipFile(path, 'w') as archive:
                    archive.writestr('Europe/Oslo', data)
                self.assertEqual(cities.in_zone(path, 'Europe/Oslo'), ([], None), data)
            with open(path, 'wb') as file:
                file.write(b'not an archive')
            self.assertEqual(cities.in_zone(path, 'Europe/Oslo'), ([], None))


class Nearest(unittest.TestCase):
    def test_across_the_180th_meridian(self):
        west, east = ('West', 0.0, 170.0, ''), ('East', 0.0, -179.0, '')
        for longitude, expected in ((179.0, east), (-171.0, east), (172.0, west)):
            self.assertEqual(cities.nearest((0.0, longitude), [west, east]), expected)

    def test_near_a_pole(self):
        # Far apart in longitude, but close over the pole.
        south, over = ('South', 70.0, 0.0, ''), ('Over', 89.0, 180.0, '')
        self.assertEqual(cities.nearest((89.0, 0.0), [south, over]), over)

    def test_no_cities(self):
        self.assertIsNone(cities.nearest((0.0, 0.0), []))

    def test_is_near(self):
        self.assertTrue(cities.is_near(solar.coordinates('Europe/Oslo'),
                                       ('Oslo, Norway', 59.91, 10.75, '')))
        self.assertFalse(cities.is_near((59.91, 10.75), TROMSO))


if __name__ == '__main__':
    unittest.main()
