#!/usr/bin/env python3
"""Makes data/cities/cities.zip from GeoNames. Only needed to update the list.

    build-aux/cities.py FOLDER

FOLDER must hold cities1000.zip, admin1CodesASCII.txt and countryInfo.txt from
https://download.geonames.org/export/dump/
"""

import os
import sys
import zipfile
from collections import Counter, defaultdict

LARGE = 15000  # inhabitants for a city to be listed outside its own time zone

folder = sys.argv[1]
output = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      'data', 'cities', 'cities.zip')


def table(name, key, value):
    with open(os.path.join(folder, name), encoding='utf-8') as file:
        rows = [line.rstrip('\n').split('\t') for line in file if not line.startswith('#')]
    return {row[key]: row[value] for row in rows if len(row) > max(key, value)}


countries = table('countryInfo.txt', 0, 4)
regions = table('admin1CodesASCII.txt', 0, 1)
with zipfile.ZipFile(os.path.join(folder, 'cities1000.zip')) as archive:
    rows = [line.split('\t') for line in archive.read('cities1000.txt').decode().splitlines()]
# Parts of a city, and places that no longer exist, would only be in the way.
rows = [row for row in rows if row[7] not in ('PPLX', 'PPLQ', 'PPLH', 'PPLW')]
rows.sort(key=lambda row: -int(row[14]))  # the largest wins where two are alike

names = Counter((row[1], row[8]) for row in rows)
labels, places, zones = set(), set(), defaultdict(list)
for row in rows:
    parts = [row[1], countries[row[8]]]
    region = regions.get(f'{row[8]}.{row[10]}')
    if names[row[1], row[8]] > 1 and region:
        parts.insert(1, region)
    label = ', '.join(parts)
    # The app stores a city as its place, so that has to be unique as well.
    place = f'{float(row[4]):.2f}', f'{float(row[5]):.2f}'
    if label in labels or place in places:
        continue
    labels.add(label)
    places.add(place)
    plain = row[2] if row[2] != row[1] else ''  # to find it without special letters
    line = (row[2] or row[1]).casefold(), label, plain, *place
    zones[row[17]].append(line)
    if int(row[14]) >= LARGE:
        zones['world'].append((*line, row[17]))

with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
    for zone in sorted(zones):
        text = ''.join('\t'.join(line[1:]) + '\n' for line in sorted(zones[zone]))
        # With a fixed date, the same cities give the same file.
        entry = zipfile.ZipInfo(zone)
        entry.compress_type = zipfile.ZIP_DEFLATED
        archive.writestr(entry, text)
print(len(labels), 'cities,', len(zones['world']), 'of them large, in', len(zones) - 1, 'time zones')
