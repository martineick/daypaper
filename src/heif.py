"""Minimal ctypes binding for the parts of libheif Daypaper needs."""

import ctypes as C
import io

from PIL import Image, ImageCms

_COLORSPACE_RGB = 1
_CHROMA_INTERLEAVED_RGB = 10
_CHANNEL_INTERLEAVED = 10
_COMPRESSION_HEVC = 1

_ERROR_UNSUPPORTED_FILETYPE = 3
_ERROR_UNSUPPORTED_FEATURE = 4
_ERROR_MEMORY = 6
_SUBERROR_LIMIT = 1000  # a security limit, which may come with any code


class HeifError(Exception):
    """A decoding problem. `code` is a stable identifier used by the interface."""

    def __init__(self, code, message=''):
        super().__init__(message or code)
        self.code = code


class _Limits(C.Structure):
    """The start of heif_security_limits, which later versions only add to."""
    _fields_ = [('version', C.c_uint8),
                ('max_image_size_pixels', C.c_uint64),
                ('max_number_of_tiles', C.c_uint64),
                ('max_bayer_pattern_pixels', C.c_uint32),
                ('max_items', C.c_uint32),
                ('max_color_profile_size', C.c_uint32),
                ('max_memory_block_size', C.c_uint64),
                ('max_components', C.c_uint32),
                ('max_iloc_extents_per_item', C.c_uint32),
                ('max_size_entity_group', C.c_uint32),
                ('max_children_per_box', C.c_uint32)]


# For files with more or larger images than libheif allows by default. Every tile
# is an item, and 6K images have over a hundred each.
_RAISED = {'max_items': 100_000, 'max_children_per_box': 100_000,
           'max_size_entity_group': 100_000, 'max_iloc_extents_per_item': 1000,
           'max_memory_block_size': 4 << 30}


class _Error(C.Structure):
    _fields_ = [('code', C.c_int), ('subcode', C.c_int), ('message', C.c_char_p)]


_P = C.c_void_p
_SIGNATURES = {
    'heif_context_alloc': (_P, []),
    'heif_context_free': (None, [_P]),
    'heif_context_read_from_file': (_Error, [_P, C.c_char_p, _P]),
    'heif_context_get_number_of_top_level_images': (C.c_int, [_P]),
    'heif_context_get_list_of_top_level_image_IDs': (C.c_int, [_P, _P, C.c_int]),
    'heif_context_get_image_handle': (_Error, [_P, C.c_uint32, _P]),
    'heif_image_handle_release': (None, [_P]),
    'heif_image_handle_get_width': (C.c_int, [_P]),
    'heif_image_handle_get_height': (C.c_int, [_P]),
    'heif_image_handle_get_raw_color_profile_size': (C.c_size_t, [_P]),
    'heif_image_handle_get_raw_color_profile': (_Error, [_P, _P]),
    'heif_image_handle_get_number_of_metadata_blocks': (C.c_int, [_P, C.c_char_p]),
    'heif_image_handle_get_list_of_metadata_block_IDs':
        (C.c_int, [_P, C.c_char_p, _P, C.c_int]),
    'heif_image_handle_get_metadata_size': (C.c_size_t, [_P, C.c_uint32]),
    'heif_image_handle_get_metadata': (_Error, [_P, C.c_uint32, _P]),
    'heif_decode_image': (_Error, [_P, _P, C.c_int, C.c_int, _P]),
    'heif_image_release': (None, [_P]),
    'heif_image_get_width': (C.c_int, [_P, C.c_int]),
    'heif_image_get_height': (C.c_int, [_P, C.c_int]),
    'heif_image_get_plane_readonly': (_P, [_P, C.c_int, _P]),
    'heif_have_decoder_for_format': (C.c_int, [C.c_int]),
}

_lib = None


def _load():
    global _lib
    if _lib is None:
        try:
            lib = C.CDLL('libheif.so.1')
        except OSError as error:
            raise HeifError('codec', str(error)) from error
        for name, (restype, argtypes) in _SIGNATURES.items():
            function = getattr(lib, name)
            function.restype = restype
            function.argtypes = argtypes
        _lib = lib
    return _lib


def _message(error):
    return (error.message or b'').decode(errors='replace')


class HeifFile:
    """An open HEIC file. Images are addressed by position, as Apple does."""

    def __init__(self, path):
        self._lib = _load()
        self._context = None
        # Raises OSError if it is missing or can't be read, which libheif doesn't tell.
        with open(path, 'rb'):
            pass
        error = self._open(path)
        limited = error.code == _ERROR_MEMORY or error.subcode == _SUBERROR_LIMIT
        # Added in libheif 1.19. With older versions, the error stands.
        if limited and hasattr(self._lib, 'heif_context_get_security_limits'):
            # Large wallpapers can hold more tiles than the default limits
            # allow. The user picked this file, so try again with higher ones.
            error = self._open(path, raise_limits=True)
        if error.code:
            message = _message(error)
            self.close()
            raise HeifError('not-heic' if error.code <= _ERROR_UNSUPPORTED_FILETYPE
                            else 'damaged', message)

        count = self._lib.heif_context_get_number_of_top_level_images(self._context)
        ids = (C.c_uint32 * count)()
        self._lib.heif_context_get_list_of_top_level_image_IDs(self._context, ids, count)
        self._ids = list(ids)
        if not self._ids:
            self.close()
            raise HeifError('damaged', 'The file has no images')

    def _open(self, path, raise_limits=False):
        self.close()
        self._context = self._lib.heif_context_alloc()
        if raise_limits:
            get_limits = self._lib.heif_context_get_security_limits
            get_limits.restype = C.POINTER(_Limits)
            get_limits.argtypes = [_P]
            limits = get_limits(self._context).contents
            for name, value in _RAISED.items():
                setattr(limits, name, max(value, getattr(limits, name)))
        return self._lib.heif_context_read_from_file(
            self._context, str(path).encode('utf-8', 'surrogateescape'), None)

    def close(self):
        if self._context:
            self._lib.heif_context_free(self._context)
            self._context = None

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    def __len__(self):
        return len(self._ids)

    def _handle(self, index):
        handle = _P()
        error = self._lib.heif_context_get_image_handle(
            self._context, self._ids[index], C.byref(handle))
        if error.code:
            raise HeifError('damaged', _message(error))
        return handle

    def size(self, index=0):
        handle = self._handle(index)
        try:
            return (self._lib.heif_image_handle_get_width(handle),
                    self._lib.heif_image_handle_get_height(handle))
        finally:
            self._lib.heif_image_handle_release(handle)

    def xmp(self):
        """Return every XMP packet in the file, joined together."""
        packets = []
        for index in range(len(self)):
            handle = self._handle(index)
            try:
                count = self._lib.heif_image_handle_get_number_of_metadata_blocks(
                    handle, b'mime')
                ids = (C.c_uint32 * max(count, 1))()
                self._lib.heif_image_handle_get_list_of_metadata_block_IDs(
                    handle, b'mime', ids, count)
                for block in list(ids)[:count]:
                    size = self._lib.heif_image_handle_get_metadata_size(handle, block)
                    data = C.create_string_buffer(size)
                    error = self._lib.heif_image_handle_get_metadata(handle, block, data)
                    if not error.code:
                        packets.append(data.raw)
            finally:
                self._lib.heif_image_handle_release(handle)
        return b'\n'.join(packets)

    def decode(self, index, shrink=None):
        """Decode one image as an sRGB Pillow image.

        `shrink` is applied before the colours are converted, which is much faster.
        """
        handle = self._handle(index)
        image = _P()
        try:
            error = self._lib.heif_decode_image(
                handle, C.byref(image), _COLORSPACE_RGB, _CHROMA_INTERLEAVED_RGB, None)
            if error.code:
                missing = (error.code == _ERROR_UNSUPPORTED_FEATURE or
                           not self._lib.heif_have_decoder_for_format(_COMPRESSION_HEVC))
                raise HeifError('codec' if missing else 'damaged', _message(error))

            stride = C.c_int()
            plane = self._lib.heif_image_get_plane_readonly(
                image, _CHANNEL_INTERLEAVED, C.byref(stride))
            width = self._lib.heif_image_get_width(image, _CHANNEL_INTERLEAVED)
            height = self._lib.heif_image_get_height(image, _CHANNEL_INTERLEAVED)
            if not plane:
                raise HeifError('damaged', 'The image could not be read')
            result = Image.frombuffer(
                'RGB', (width, height), C.string_at(plane, stride.value * height),
                'raw', 'RGB', stride.value, 1)
            if shrink:
                result = shrink(result)

            size = self._lib.heif_image_handle_get_raw_color_profile_size(handle)
            if size:
                profile = C.create_string_buffer(size)
                error = self._lib.heif_image_handle_get_raw_color_profile(handle, profile)
                if not error.code:
                    result = _to_srgb(result, profile.raw)
            return result
        finally:
            if image:
                self._lib.heif_image_release(image)
            self._lib.heif_image_handle_release(handle)


def _to_srgb(image, profile):
    try:
        source = ImageCms.ImageCmsProfile(io.BytesIO(profile))
        return ImageCms.profileToProfile(image, source, ImageCms.createProfile('sRGB'))
    except (ImageCms.PyCMSError, OSError):
        return image
