"""A stand-in for the desktop's portals. Logs requests to standard output.

    fake_portal.py allow|deny|silent|no-autostart|missing [dark] [location=yes|no|silent] [kde=FILE.colors ...]

With silent, pictures are accepted without an answer. With kde, it shares a KDE colour scheme as KDE's portal does. SIGUSR1 moves on
to the next scheme.
"""

import configparser
import json
import os
import signal
import sys

from gi.repository import Gio, GLib

MODE, DARK = sys.argv[1], 'dark' in sys.argv[2:]
LOCATION = next((a[9:] for a in sys.argv if a.startswith('location=')), None)
SCHEMES = []
for argument in sys.argv[2:]:
    if argument.startswith('kde='):
        scheme = configparser.ConfigParser(interpolation=None, strict=False)
        scheme.optionxform = str
        scheme.read(argument[4:])
        SCHEMES.append(scheme)
NAME, PATH = 'org.freedesktop.portal.Desktop', '/org/freedesktop/portal/desktop'
XML = '''<node>
<interface name="org.freedesktop.portal.Wallpaper"><method name="SetWallpaperFile">
<arg type="s" direction="in"/><arg type="h" direction="in"/><arg type="a{sv}" direction="in"/>
<arg type="o" direction="out"/></method></interface>
<interface name="org.freedesktop.portal.Background"><method name="RequestBackground">
<arg type="s" direction="in"/><arg type="a{sv}" direction="in"/>
<arg type="o" direction="out"/></method><method name="SetStatus">
<arg type="a{sv}" direction="in"/></method></interface>
<interface name="org.freedesktop.portal.Settings"><method name="Read">
<arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="v" direction="out"/></method></interface>
<interface name="org.freedesktop.portal.Location"><method name="CreateSession">
<arg type="a{sv}" direction="in"/><arg type="o" direction="out"/></method><method name="Start">
<arg type="o" direction="in"/><arg type="s" direction="in"/><arg type="a{sv}" direction="in"/>
<arg type="o" direction="out"/></method></interface>
</node>'''
SESSION = Gio.DBusNodeInfo.new_for_xml('''<node><interface name="org.freedesktop.portal.Session">
<method name="Close"/></interface></node>''').interfaces[0]


def log(**values):
    print(json.dumps(values), flush=True)


def read(namespace, key):
    if key == 'color-scheme':
        return GLib.Variant('u', 1 if is_dark() else 2)
    group = namespace.removeprefix('org.kde.kdeglobals.')
    if SCHEMES and group != namespace and SCHEMES[0].has_option(group, key):
        return GLib.Variant('s', SCHEMES[0][group][key])
    return None


def is_dark():
    if not SCHEMES:
        return DARK
    return int(SCHEMES[0]['Colors:Window']['BackgroundNormal'].split(',')[0]) < 128


def next_scheme(bus):
    SCHEMES.pop(0)
    for namespace, key in (('org.kde.kdeglobals.General', 'ColorScheme'),
                           ('org.freedesktop.appearance', 'color-scheme')):
        bus.emit_signal(None, PATH, 'org.freedesktop.portal.Settings', 'SettingChanged',
                        GLib.Variant('(ssv)', (namespace, key, read(namespace, key))))
    return GLib.SOURCE_CONTINUE


def on_call(bus, sender, _path, _interface, method, parameters, invocation):
    values = parameters.unpack()
    if method == 'Read':
        value = read(*values)
        if value:
            # Read wraps the value twice, as the real portal does.
            invocation.return_value(GLib.Variant('(v)', (GLib.Variant('v', value),)))
        else:
            invocation.return_dbus_error('org.freedesktop.portal.Error.NotFound', 'No setting')
        return
    options = values[-1]
    if method == 'SetStatus':
        log(method=method, message=options['message'])
        invocation.return_value(None)
        return
    results = {}
    refused = MODE == 'deny'
    session = f'{PATH}/session/{sender[1:].replace(".", "_")}/'
    if method == 'CreateSession':
        log(method=method, accuracy=options['accuracy'])
        session += options['session_handle_token']
        bus.register_object(session, SESSION, on_close, None, None)
        invocation.return_value(GLib.Variant('(o)', (session,)))
        return
    if method == 'SetWallpaperFile':
        descriptor = invocation.get_message().get_unix_fd_list().get(values[1])
        file = os.path.basename(os.readlink(f'/proc/self/fd/{descriptor}'))
        os.close(descriptor)
        log(method=method, file=file, set_on=options.get('set-on'),
            preview=options.get('show-preview'))
    elif method == 'Start':
        log(method=method)
        refused = LOCATION == 'no'
    else:
        log(method=method, autostart=options['autostart'], command=options.get('commandline'))
        allowed = options['autostart'] and MODE == 'allow'
        results = {'background': GLib.Variant('b', True), 'autostart': GLib.Variant('b', allowed)}
    handle = f'{PATH}/request/{sender[1:].replace(".", "_")}/{options["handle_token"]}'
    if method == 'SetWallpaperFile' and MODE == 'silent':
        invocation.return_value(GLib.Variant('(o)', (handle,)))
        return
    # Answer first, to check that a quick answer isn't missed.
    bus.emit_signal(sender, handle, 'org.freedesktop.portal.Request', 'Response',
                    GLib.Variant('(ua{sv})', (2 if refused else 0, results)))
    invocation.return_value(GLib.Variant('(o)', (handle,)))
    if method == 'Start' and LOCATION == 'yes':
        for target in (f'{PATH}/session/someone_else', values[0]):
            place = {'Latitude': GLib.Variant('d', 69.6492 if target == values[0] else 1),
                     'Longitude': GLib.Variant('d', 18.9553)}
            bus.emit_signal(sender, PATH, 'org.freedesktop.portal.Location', 'LocationUpdated',
                            GLib.Variant('(oa{sv})', (target, place)))


def on_close(*arguments):
    log(method='Close')
    arguments[-1].return_value(None)


def on_bus(bus, _name):
    if SCHEMES:
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, next_scheme, bus)
    for interface in Gio.DBusNodeInfo.new_for_xml(XML).interfaces:
        if interface.name.endswith('Location') and not LOCATION:
            continue
        if MODE != 'missing' or interface.name.endswith('Settings'):
            bus.register_object(PATH, interface, on_call, None, None)


Gio.bus_own_name(Gio.BusType.SESSION, NAME, Gio.BusNameOwnerFlags.NONE, on_bus,
                 lambda *_: log(method='ready'), None)
GLib.MainLoop().run()
