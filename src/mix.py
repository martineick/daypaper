"""Shows two pictures at once, one fading into the other."""

from gi.repository import Gdk, GObject, Graphene


class Mix(GObject.Object, Gdk.Paintable):
    """What the desktop shows shortly before a change."""

    __gtype_name__ = 'DaypaperMix'

    def __init__(self, first, second, fraction):
        super().__init__()
        self._first, self._second, self._fraction = first, second, fraction

    def do_get_flags(self):
        return Gdk.PaintableFlags.STATIC_SIZE | Gdk.PaintableFlags.STATIC_CONTENTS

    def do_get_intrinsic_width(self):
        return self._first.get_width()

    def do_get_intrinsic_height(self):
        return self._first.get_height()

    def do_get_intrinsic_aspect_ratio(self):
        return self._first.get_width() / self._first.get_height()

    def do_snapshot(self, snapshot, width, height):
        area = Graphene.Rect().init(0, 0, width, height)
        snapshot.push_cross_fade(self._fraction)
        snapshot.append_texture(self._first, area)
        snapshot.pop()
        snapshot.append_texture(self._second, area)
        snapshot.pop()
