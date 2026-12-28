"""Builds small HEIC files with Apple metadata, using libheif's encoder."""

import base64
import ctypes as C
import plistlib

P = C.c_void_p


class Error(C.Structure):
    _fields_ = [('code', C.c_int), ('subcode', C.c_int), ('message', C.c_char_p)]


def xmp(name, data, element=False):
    value = base64.b64encode(plistlib.dumps(data, fmt=plistlib.FMT_BINARY)).decode()
    space = 'xmlns:apple_desktop="http://ns.apple.com/namespace/1.0/"'
    if element:
        body = (f'<rdf:Description {space}><apple_desktop:{name}>{value}'
                f'</apple_desktop:{name}>\n   </rdf:Description>')
    else:
        body = f'<rdf:Description {space} apple_desktop:{name}="{value}"/>'
    return ('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf='
            f'"http://www.w3.org/1999/02/22-rdf-syntax-ns#">{body}'
            '</rdf:RDF></x:xmpmeta>').encode()


def make_heic(path, colours, packet=None, size=(320, 180), depth=8):
    """Write one flat image per (r, g, b) colour. Return False without an encoder."""
    lib = C.CDLL('libheif.so.1')

    def call(name, *args, restype=Error):
        function = getattr(lib, name)
        function.restype = restype
        result = function(*args)
        if restype is Error and result.code:
            raise RuntimeError(f'{name}: {result.message}')
        return result

    if not lib.heif_have_encoder_for_format(1):
        return False
    context = P(call('heif_context_alloc', restype=P))
    encoder = P()
    call('heif_context_get_encoder_for_format', context, 1, C.byref(encoder))
    width, height = size
    first = None
    for colour in colours:
        image, handle, stride = P(), P(), C.c_int()
        chroma = 10 if depth == 8 else 14  # interleaved RGB, or RRGGBB little endian
        call('heif_image_create', width, height, 1, chroma, C.byref(image))
        call('heif_image_add_plane', image, 10, width, height, depth)
        plane = call('heif_image_get_plane', image, 10, C.byref(stride), restype=P)
        if depth == 8:
            pixel = bytes(colour)
        else:
            pixel = b''.join((c << (depth - 8)).to_bytes(2, 'little') for c in colour)
        row = (pixel * width).ljust(stride.value, b'\0')
        C.memmove(plane, row * height, stride.value * height)
        call('heif_context_encode_image', context, image, encoder, None, C.byref(handle))
        first = first or handle
        call('heif_image_release', image, restype=None)
    if packet:
        call('heif_context_add_XMP_metadata', context, first, packet, len(packet))
    call('heif_context_write_to_file', context, str(path).encode())
    call('heif_encoder_release', encoder, restype=None)
    call('heif_context_free', context, restype=None)
    return True
