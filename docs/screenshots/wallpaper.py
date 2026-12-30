#!/usr/bin/env python3
"""Makes the wallpaper in the screenshots from a time-lapse of Monument Valley.

    wallpaper.py VIDEO OUTPUT-FOLDER

The video is "Mittens Time Lapse" by John Fowler, under CC BY 2.0:
https://commons.wikimedia.org/wiki/File:Mittens_Time_Lapse.webm
It was filmed by day. Clouds and shadows are as filmed, but the frames are lined up
and their colours changed for other times of day.

Writes a picture for each time, and "Monument Valley.heic" that follows the clock.
Needs NumPy, OpenCV, and libheif with an HEVC encoder.
"""

import ctypes as C
import os
import sys

import cv2
import numpy as np

W, H = 1920, 1080
TILT = 1.34  # degrees that the horizon in the video leans

# hour: second of the video, sky from top to horizon, clouds in shade and in light,
# rock in shade and in light, how much of the filmed colour to keep, stars
TIMES = {
    0: (28, '050c1e 10203f 33476b', '0a1429 5d7299', '03060f a9bad8', .05, 1),
    5.5: (.5, '26417a 5470a8 a08fb4', '3a4673 c4a3b8', '0e0c1a 7d6478', .15, .2),
    7: (4, '7388c0 b3a4cc f3bd9f', '8577a4 ffd9c4', '1d0f1c d67f50', .3, 0),
    9.5: (12, '3a78c2 78a8de cfe0ee', '7f9cc4 fbfaf7', '27120e e09562', .28, 0),
    12.5: (19, '2668bb 6ba3dd cbdff0', '7d9dc8 ffffff', '3a1c14 f3b484', .28, 0),
    16: (26, '255da7 6f9dd2 e2d8cb', '7e93b4 fff3e0', '25110c ee9c62', .28, 0),
    19: (30, '2d4186 7d6fa6 f39f76', '5a4a80 ffb892', '12080f ea7a40', .35, 0),
    21: (15.5, '0d183c 29356a 73608a', '18214a 8d7aa4', '060712 6d5670', .12, .5),
}


def rgb(text):
    return np.array([int(text[i:i + 2], 16) for i in (0, 2, 4)], float) / 255


def smooth(x, low, high):
    x = np.clip((x - low) / (high - low), 0, 1)
    return x * x * (3 - 2 * x)


def load(path):
    """The frames, lined up with the first one, as the camera zooms out slowly."""
    video, frames = cv2.VideoCapture(path), []
    for second, *_ in TIMES.values():
        video.set(cv2.CAP_PROP_POS_MSEC, second * 1000)
        frames.append(video.read()[1])
    seconds = [t[0] for t in TIMES.values()]
    base = frames[seconds.index(min(seconds))]
    finder, matcher = cv2.SIFT_create(6000), cv2.BFMatcher()
    land = np.zeros((H, W), np.uint8)
    land[700:] = 255
    points, about = finder.detectAndCompute(cv2.cvtColor(base, cv2.COLOR_BGR2GRAY), land)
    turn = np.radians(TILT)
    level = cv2.getRotationMatrix2D((W / 2, H / 2), -TILT, np.cos(turn) + W / H * np.sin(turn))
    result = []
    for frame in frames:
        own, details = finder.detectAndCompute(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), land)
        pairs = [a for a, b in matcher.knnMatch(details, about, k=2)
                 if a.distance < .75 * b.distance]
        move, _ = cv2.estimateAffinePartial2D(
            np.float32([own[p.queryIdx].pt for p in pairs]),
            np.float32([points[p.trainIdx].pt for p in pairs]), ransacReprojThreshold=3)
        move = level @ np.vstack([move, [0, 0, 1]])
        frame = cv2.warpAffine(frame, move, (W, H), flags=cv2.INTER_CUBIC,
                               borderMode=cv2.BORDER_REPLICATE)
        result.append(frame[..., ::-1] / 255)
    return result


def land_mask(frames):
    """1 on land, which is redder than any cloud in most frames."""
    red = np.median([f[..., 0] - f[..., 2] for f in frames], axis=0)
    light = np.median([f.mean(axis=2) for f in frames], axis=0)
    mask = ((red > .10) | (light < .36)).astype(np.uint8)
    mask[:640] = 0
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    mask = (labels == 1 + np.argmax(stats[1:, cv2.CC_STAT_AREA])).astype(np.uint8)
    # The far plain is too pale to tell from the sky, but its edge is straight.
    top = np.argmax(mask, axis=0)
    flat = [x for x in range(0, W, 4) if 900 < top[x] < 990]
    for _ in range(6):
        slope, start = np.polyfit(flat, top[flat], 1)
        off = np.abs(top[flat] - (slope * np.array(flat) + start))
        flat = [x for x, d in zip(flat, off) if d <= max(3, np.median(off) * 2)]
    line = slope * np.arange(W) + start
    print(f'horizon from {line[0]:.0f} to {line[-1]:.0f}')
    mask[np.arange(H)[:, None] >= line] = 1
    below = np.maximum.accumulate(mask, axis=0)  # no holes under the outline
    return cv2.GaussianBlur(below.astype(float), (0, 0), 1.1)[..., None], line.mean()


def make(frame, mask, horizon, sky, clouds, rock, keep, stars):
    rng = np.random.default_rng(4)
    light = frame @ [.3, .59, .11]
    solid = mask[..., 0] > .5

    y = np.arange(H)[:, None] / (H * .82)
    top, middle, low = map(rgb, sky.split())
    above = top + (middle - top) * smooth(y, 0, .65)[..., None]
    above = above + (low - above) * smooth(y, .5, 1.02)[..., None]
    above = np.broadcast_to(above, frame.shape)
    # Clouds are what is less blue than clear sky. Their shape comes from the light in
    # them at two scales, as the bright parts of the film are nearly white.
    cloud = 1 - smooth(frame[..., 2] - frame[..., 0], .0, .24)
    dark, bright = map(rgb, clouds.split())
    filled = light.astype(np.float32).copy()
    filled[solid] = np.median(light[~solid])
    form = filled + 1.3 * (filled - cv2.GaussianBlur(filled, (0, 0), 45)) \
        + 1.2 * (filled - cv2.GaussianBlur(filled, (0, 0), 9))
    low, high = np.percentile(form[~solid], [6, 99.6])
    part = np.clip((form - low) / (high - low), 0, 1)[..., None] ** 1.35
    cover = (cloud * (1 - .35 * smooth(y, .55, 1)))[..., None] * (.3 + .7 * part ** .7)
    if stars:
        points = np.zeros((H, W), np.float32)
        points[rng.integers(0, H * 7 // 10, 700), rng.integers(0, W, 700)] = \
            rng.random(700) ** 3 * 6 + .6
        points = cv2.GaussianBlur(points, (0, 0), .8)
        above = above + (points * (1 - smooth(y, .45, .85)) * stars)[..., None]
    above = above + (dark + (bright - dark) * part - above) * cover

    dark, bright = map(rgb, rock.split())
    low, high = np.percentile(light[solid], [3, 98.5])
    part = np.clip((light - low) / (high - low), 0, 1)[..., None]
    part = part ** (1.7 if stars else 1.2)  # deep shadows, clear light
    if stars:  # moonlight doesn't reach the far plain
        far = np.arange(H)[:, None, None]
        part = part * (1 - .7 * smooth(light, .45, .7)[..., None]
                       * (far > horizon - 4) * (1 - smooth(far, horizon + 25, horizon + 60)))
    land = dark + (bright - dark) * part
    shade = frame / np.maximum(light, .05)[..., None]  # the filmed colour on its own
    land = land * (1 + keep * (shade - shade[solid].mean(axis=0)))
    result = above * (1 - mask) + land * mask
    result = result + rng.normal(0, .005, (H, W, 1))  # hides bands in the sky
    return (np.clip(result, 0, 1) * 255 + .5).astype(np.uint8)


def write_heic(path, images, packet):
    lib = C.CDLL('libheif.so.1')

    def call(name, *args, restype=fixtures.Error):
        function = getattr(lib, name)
        function.restype = restype
        result = function(*args)
        if restype is fixtures.Error and result.code:
            raise RuntimeError(f'{name}: {result.message}')
        return result

    context = C.c_void_p(call('heif_context_alloc', restype=C.c_void_p))
    encoder, first = C.c_void_p(), None
    call('heif_context_get_encoder_for_format', context, 1, C.byref(encoder))
    call('heif_encoder_set_lossy_quality', encoder, 85)
    for image in images:
        picture, handle, stride = C.c_void_p(), C.c_void_p(), C.c_int()
        call('heif_image_create', W, H, 1, 10, C.byref(picture))  # interleaved RGB
        call('heif_image_add_plane', picture, 10, W, H, 8)
        plane = call('heif_image_get_plane', picture, 10, C.byref(stride), restype=C.c_void_p)
        for row in range(H):
            C.memmove(plane + row * stride.value, image[row].tobytes(), W * 3)
        call('heif_context_encode_image', context, picture, encoder, None, C.byref(handle))
        first = first or handle
    call('heif_context_add_XMP_metadata', context, first, packet, len(packet))
    call('heif_context_write_to_file', context, os.fsencode(path))


if __name__ == '__main__':
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../tests'))
    import fixtures
    source, folder = sys.argv[1:3]
    os.makedirs(folder, exist_ok=True)
    frames = load(source)
    mask, horizon = land_mask(frames)
    pictures = [make(frame, mask, horizon, *look[1:]) for frame, look in zip(frames, TIMES.values())]
    for hour, picture in zip(TIMES, pictures):
        cv2.imwrite(os.path.join(folder, f'{int(hour):02}{int(hour % 1 * 60):02}.png'),
                    picture[..., ::-1])
    schedule = {'ti': [{'t': hour / 24, 'i': i} for i, hour in enumerate(TIMES)]}
    write_heic(os.path.join(folder, 'Monument Valley.heic'), pictures,
               fixtures.xmp('h24', schedule))
