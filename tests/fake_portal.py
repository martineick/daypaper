"""A stand-in for the desktop's portals. Logs requests to standard output.

    fake_portal.py allow|deny|no-autostart|missing [dark]
"""

import json
import os
import sys

from gi.repository import Gio, GLib

MODE, DARK = sys.argv[1], 'dark' in sys.argv[2:]
NAME, PATH = 'org.freedesktop.portal.Desktop', '/org/freedesktop/portal/desktop'
XML = '''<node>
<interface name="org.freedesktop.portal.Wallpaper"><method name="SetWallpaperFile">
<arg type="s" direction="in"/><arg type="h" direction="in"/><arg type="a{sv}" direction="in"/>
<arg type="o" direction="out"/></method></interface>
<interface name="org.freedesktop.portal.Background"><method name="RequestBackground">
<arg type="s" direction="in"/><arg type="a{sv}" direction="in"/>
<arg type="o" direction="out"/></method></interface>
<interface name="org.freedesktop.portal.Settings"><method name="Read">
<arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="v" direction="out"/></method></interface>
</node>'''


def log(**values):
    print(json.dumps(values), flush=True)


def on_call(bus, sender, _path, _interface, method, parameters, invocation):
    values = parameters.unpack()
    if method == 'Read':
        if values[1] == 'color-scheme':
            # Read wraps the value twice, as the real portal does.
            value = GLib.Variant('v', GLib.Variant('v', GLib.Variant('u', 1 if DARK else 2)))
            invocation.return_value(GLib.Variant.new_tuple(value))
        else:
            invocation.return_dbus_error('org.freedesktop.portal.Error.NotFound', 'No setting')
        return
    options = values[-1]
    results = {}
    if method == 'SetWallpaperFile':
        descriptor = invocation.get_message().get_unix_fd_list().get(values[1])
        file = os.path.basename(os.readlink(f'/proc/self/fd/{descriptor}'))
        os.close(descriptor)
        log(method=method, file=file, set_on=options.get('set-on'),
            preview=options.get('show-preview'))
    else:
        log(method=method, autostart=options['autostart'], command=options.get('commandline'))
        allowed = options['autostart'] and MODE == 'allow'
        results = {'background': GLib.Variant('b', True), 'autostart': GLib.Variant('b', allowed)}
    handle = f'{PATH}/request/{sender[1:].replace(".", "_")}/{options["handle_token"]}'
    # Answer first, to check that a quick answer isn't missed.
    bus.emit_signal(sender, handle, 'org.freedesktop.portal.Request', 'Response',
                    GLib.Variant('(ua{sv})', (2 if MODE == 'deny' else 0, results)))
    invocation.return_value(GLib.Variant('(o)', (handle,)))


def on_bus(bus, _name):
    for interface in Gio.DBusNodeInfo.new_for_xml(XML).interfaces:
        if MODE != 'missing' or interface.name.endswith('Settings'):
            bus.register_object(PATH, interface, on_call, None, None)


Gio.bus_own_name(Gio.BusType.SESSION, NAME, Gio.BusNameOwnerFlags.NONE, on_bus,
                 lambda *_: log(method='ready'), None)
GLib.MainLoop().run()
