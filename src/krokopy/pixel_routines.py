import asyncio
import colorsys
import logging
import time

import numpy as np
from neopixel import NeoPixel
from rainbowio import colorwheel

logger = logging.getLogger(__name__)


def rainbow_array(n_pixels: int) -> np.ndarray:
    """Return an RGBW array of rainbow colors for a given number of pixels."""
    colors = np.zeros((n_pixels, 4), dtype=int)  # RGBW
    for i in range(n_pixels):
        h = i / n_pixels  # hue from 0 → 1
        r, g, b = colorsys.hsv_to_rgb(h, 1.0, 1.0)
        colors[i, 0] = int(r * 255)
        colors[i, 1] = int(g * 255)
        colors[i, 2] = int(b * 255)
        colors[i, 3] = 0  # white channel off (or tweak if you want)
    return colors


async def set_pixels(colors: np.ndarray, pixels: NeoPixel, lock: asyncio.Lock) -> None:
    """Set the NeoPixels to the provided RGBW colors."""
    colors = np.clip(colors, 0, 255).astype(int)
    async with lock:
        for i, color in enumerate(colors):
            pixels[i] = tuple([int(c) for c in color])
        pixels.show()


async def lights_for_music(
    song_name: str,
    pixels: NeoPixel,
    n_eye_l: int,
    n_eye_r: int,
    n_bowtie: int,
    lock: asyncio.Lock,
) -> None:
    song = song_name.lower()
    if "cantina" in song:
        await _cantina_lightshow(pixels, n_eye_l, n_eye_r, n_bowtie, lock)
    elif "jeopardy" in song:
        await _jeopardy_eyes(pixels, n_eyes=(n_eye_l + n_eye_r), n_bowtie=n_bowtie, lock=lock)
    elif "bond" in song:
        await _bond_lightshow(pixels, lock)
    elif "pinky" in song:
        await _pinky_lightshow(pixels, lock)
    elif "mario" in song:
        await _super_mario_lightshow(pixels, lock)
    elif "epic" in song:
        await _rainbow_cycle(pixels, lock)
    elif "snap" in song:
        await _snap1(pixels, lock)
    elif "street" in song:
        await _disco_lightshow(pixels, lock)
    elif "wii" in song:
        await _ocean_wave_rgbw(pixels, lock)
    elif "pedro" in song:
        await _pedro(pixels, lock)
    elif "shooting" in song:
        await _rainbow_cycle(pixels, lock, wait=0.02)
    elif "trololo" in song:
        await _trololo(pixels, n_eyes=(n_eye_l + n_eye_r), n_bowtie=n_bowtie, lock=lock)


async def _cantina_lightshow(
    pixels: NeoPixel,
    n_eye_l: int,
    n_eye_r: int,
    n_bowtie: int,
    lock: asyncio.Lock,
    wait: float = 0.02,
    period: float = 1.0,
) -> None:
    start = time.perf_counter()
    segments = [
        ("eye_r", n_eye_r, np.array([[0, 50, 150], [0, 150, 100], [50, 0, 150]], dtype=np.float32)),
        ("eye_l", n_eye_l, np.array([[200, 0, 0], [220, 50, 20], [180, 20, 0]], dtype=np.float32)),
        ("bowtie", n_bowtie, np.array([[200, 100, 0], [180, 150, 0], [220, 80, 0]], dtype=np.float32)),
    ]
    start_idx = 0
    segment_info = []
    for _, length, palette in segments:
        segment_info.append((start_idx, length, palette))
        start_idx += length

    colors = np.zeros([len(pixels), 4], dtype=np.uint8)
    while True:
        t = time.perf_counter() - start
        # """
        for start_idx, length, palette in segment_info:
            indices = np.arange(length)
            # ---- Smooth oscillation between palette colors ----
            n_colors = palette.shape[0]
            color_phase = (np.sin(2 * np.pi * t / period + indices * 0.2) + 1) / 2  # 0 → 1
            # Interpolate between adjacent colors in the palette
            color_idx = (color_phase * (n_colors - 1)).astype(int)
            next_idx = (color_idx + 1) % n_colors
            mix = (color_phase * (n_colors - 1)) % 1  # fractional part for interpolation
            rgb = palette[color_idx] * (1 - mix)[:, None] + palette[next_idx] * mix[:, None]
            # ---- Modulate brightness along wave ----
            wave = (np.sin(2 * np.pi * t / period + indices * 0.5) + 1) / 2
            rgb *= 0.3 + 0.7 * wave[:, None]
            # ---- Random staccato pops (solo notes) ----
            pops = np.random.rand(length) < 0.1
            rgb[pops] += 80
            # ---- White channel for ambient pop ----
            white = np.min(rgb, axis=1) * 0.3
            rgb -= white[:, None]

            colors[start_idx : start_idx + length, :3] = rgb.clip(0, 255)
            colors[start_idx : start_idx + length, -1] = white.clip(0, 255)
        await set_pixels(colors, pixels, lock)
        await asyncio.sleep(wait)


async def _jeopardy_eyes(pixels: NeoPixel, n_eyes: int, n_bowtie: int, lock: asyncio.Lock, wait: float = 0.45) -> None:
    colors = np.zeros((len(pixels), 4), dtype=int)
    r_array = np.zeros((n_bowtie, 4), dtype=int)
    r_array[0, 0] = 255

    await asyncio.sleep(1.2)
    t0 = time.time()
    trigger_flag = True
    trigger_flag_2 = True
    n = 0
    while True:
        colors[n_eyes:] = r_array
        await set_pixels(colors, pixels, lock)
        await asyncio.sleep(wait)
        r_array = np.roll(r_array, 1, axis=0)
        if trigger_flag and n % 7 == 6:
            r_array = np.roll(r_array, 1, axis=0)
            n = 0
        if trigger_flag and time.time() - t0 >= 7.0:
            trigger_flag = False
            r_array[int(np.argmax(r_array) + n_bowtie // 2) % n_bowtie, 1] = 255
        if trigger_flag_2 and time.time() - t0 >= 14.5:
            trigger_flag_2 = False
            r_array *= 0
            r_array[::4, 0] = 128
            r_array[1::4, 1] = 128
            r_array[2::4, 2] = 128
            r_array[3::4, 3] = 128
        n += 1


async def _bond_lightshow(
    pixels: NeoPixel,
    lock: asyncio.Lock,
    wait: float = 0.02,
    wave_period: float = 2.0,
    bpm: float = 140.0,
) -> None:
    start = time.perf_counter()
    pixel_indices = np.arange(len(pixels))

    deep_red = np.array([130, 0, 50], dtype=np.float32)
    midnight_blue = np.array([0, 0, 120], dtype=np.float32)
    shadow_purple = np.array([80, 0, 100], dtype=np.float32)

    colors = np.zeros([len(pixels), 4], dtype=np.uint8)

    beat_period = 60 / bpm
    while True:
        t = time.perf_counter() - start

        phase = 2 * np.pi * t / wave_period + pixel_indices * 0.2
        mix = (np.sin(phase) + 1) / 2  # 0 → 1
        rgb = midnight_blue * (1 - mix[:, None]) + shadow_purple * mix[:, None]

        beat_wave = (np.sin(2 * np.pi * t / beat_period) + 1) / 2
        flash_mask = beat_wave > 0.9  # quick staccato flashes
        rgb[flash_mask] = deep_red  # override color for flash

        white = np.min(rgb, axis=1) * 0.4
        rgb -= white[:, None]

        colors[:, :3] = rgb.clip(0, 255)
        colors[:, -1] = white.clip(0, 255)
        await set_pixels(colors, pixels, lock)
        await asyncio.sleep(wait)


async def _pinky_lightshow(pixels: NeoPixel, lock: asyncio.Lock, wait: float = 0.02, period: float = 2.0) -> None:
    n_pixels = len(pixels)
    start = time.perf_counter()
    pixel_indices = np.arange(n_pixels)

    brain_color = np.array([50, 0, 120], dtype=np.float32)  # Dark purple
    pinky_colors = [
        np.array([255, 105, 180], dtype=np.float32),  # Hot pink
        np.array([255, 255, 0], dtype=np.float32),  # Yellow
        np.array([0, 255, 255], dtype=np.float32),  # Cyan
    ]
    colors = np.zeros([n_pixels, 4], dtype=np.uint8)
    while True:
        t = time.perf_counter() - start
        cycle = int(t / period) % 2  # alternate every `period` seconds
        if cycle == 0:
            phase = 2 * np.pi * t / (period * 2) + pixel_indices * 0.2
            mix = (np.sin(phase) + 1) / 2
            rgb = brain_color * (1 - mix[:, None]) + np.array([0, 0, 80]) * mix[:, None]  # subtle dark sweep
        else:
            indices = ((np.sin(2 * np.pi * t * 3 + pixel_indices * 0.5) + 1) / 2 * 255).astype(int)
            _colors = np.array([colorwheel(i % 255) for i in indices], dtype=np.uint32)
            r = ((_colors >> 16) & 0xFF).astype(np.float32)
            g = ((_colors >> 8) & 0xFF).astype(np.float32)
            b = (_colors & 0xFF).astype(np.float32)
            rgb = np.stack([r, g, b], axis=1)

            mask = np.random.rand(n_pixels) < 0.3
            for i, m in enumerate(mask):
                if m:
                    rgb[i] = pinky_colors[np.random.randint(0, len(pinky_colors))]
        white = np.min(rgb, axis=1) * 0.4
        rgb -= white[:, None]

        colors[:, :3] = rgb.clip(0, 255)
        colors[:, -1] = white.clip(0, 255)
        await set_pixels(colors, pixels, lock)
        await asyncio.sleep(wait)


async def _super_mario_lightshow(pixels: NeoPixel, lock: asyncio.Lock, wait: float = 0.02, bpm: float = 160.0) -> None:
    n_pixels = len(pixels)
    start = time.perf_counter()
    pixel_indices = np.arange(n_pixels)

    colors = np.zeros([n_pixels, 4], dtype=np.uint8)

    beat_period = 60 / bpm
    while True:
        t = time.perf_counter() - start

        phase = 2 * np.pi * t / (beat_period * 2) + pixel_indices * 0.4
        color_indices = ((np.sin(phase) + 1) / 2 * 255).astype(int)
        _colors = np.array([colorwheel(c % 255) for c in color_indices], dtype=np.uint32)

        r = ((_colors >> 16) & 0xFF).astype(np.float32)
        g = ((_colors >> 8) & 0xFF).astype(np.float32)
        b = (_colors & 0xFF).astype(np.float32)
        rgb = np.stack([r, g, b], axis=1)

        twinkle = np.random.rand(n_pixels) < 0.05  # 5% chance per pixel
        rgb[twinkle] += 50  # brighten twinkle pixels

        rgb = np.clip(rgb, 0, 255)
        white = np.min(rgb, axis=1) * 0.3
        rgb -= white[:, None]

        colors[:, :3] = rgb.clip(0, 255)
        colors[:, -1] = white.clip(0, 255)
        await set_pixels(colors, pixels, lock)
        await asyncio.sleep(wait)


async def _rainbow_cycle(pixels: NeoPixel, lock: asyncio.Lock, wait: float = 0.01) -> None:
    n_pixels = len(pixels)
    pixel_indices = np.arange(n_pixels)
    while True:
        for color in range(255):
            idx = (pixel_indices * 256 // n_pixels) + color * 5
            idx = idx & 255

            packed = np.array([colorwheel(int(i)) for i in idx], dtype=np.uint32)
            r = (packed >> 16) & 0xFF
            g = (packed >> 8) & 0xFF
            b = packed & 0xFF

            colors = np.stack((r, g, b), axis=1).astype(np.float32).astype(np.uint8)
            await set_pixels(colors, pixels, lock)
            await asyncio.sleep(wait)


async def _snap1(pixels: NeoPixel, lock: asyncio.Lock) -> None:
    colors = np.zeros((len(pixels), 4), dtype=int)
    colors[:, 0] = 64
    await set_pixels(colors, pixels, lock)


async def _disco_lightshow(
    pixels: NeoPixel,
    lock: asyncio.Lock,
    wait: float = 0.01,
    period: float = 1.1,
    bpm: float = 108.0,
) -> None:
    start = time.perf_counter()
    pixel_indices = np.arange(len(pixels))
    # Base colors
    purple = np.array([180, 0, 255], dtype=np.float32)
    teal = np.array([0, 200, 180], dtype=np.float32)

    colors = np.zeros([len(pixels), 4], dtype=np.uint8)

    beat_period = 60 / bpm
    while True:
        t = time.perf_counter() - start

        phase = 2 * np.pi * t / period + pixel_indices * 0.3
        mix = (np.sin(phase) + 1) / 2  # 0 → 1
        rgb = purple * (1 - mix[:, None]) + teal * mix[:, None]

        white = np.min(rgb, axis=1) * 0.5
        rgb -= white[:, None]

        beat_wave = (np.sin(2 * np.pi * t / beat_period) + 1) / 2  # 0 → 1
        brightness = 0.2 + 0.8 * beat_wave  # 40% → 100%
        rgb *= brightness
        white *= brightness

        colors[:, :3] = rgb.clip(0, 255)
        colors[:, -1] = white.clip(0, 255)
        await set_pixels(colors, pixels, lock)
        await asyncio.sleep(wait)


async def _ocean_wave_rgbw(pixels: NeoPixel, lock: asyncio.Lock, wait: float = 0.01, period: float = 4.0) -> None:
    n_pixels = len(pixels)
    start = time.perf_counter()
    pixel_indices = np.arange(n_pixels)

    purple = np.array([120, 0, 180], dtype=np.float32)
    teal = np.array([0, 140, 120], dtype=np.float32)

    colors = np.zeros([n_pixels, 4], dtype=np.uint8)
    while True:
        t = time.perf_counter() - start

        phase = 2 * np.pi * t / period + pixel_indices * 0.3
        mix = (np.sin(phase) + 1) / 2

        rgb = purple * (1 - mix[:, None]) + teal * mix[:, None]
        brightness = 0.3 + 0.7 * ((np.sin(2 * np.pi * t / period) + 1) / 2)
        rgb *= brightness

        white = np.min(rgb, axis=1) * 0.5  # tune this factor
        rgb -= white[:, None]

        colors[:, :3] = rgb.clip(0, 255)
        colors[:, -1] = white.clip(0, 255)
        await set_pixels(colors, pixels, lock)
        await asyncio.sleep(wait)


async def _pedro(pixels: NeoPixel, lock: asyncio.Lock, wait: float = 0.19) -> None:
    n_pixels = len(pixels)
    colors = np.zeros((n_pixels, 4), dtype=int)
    for i in range(4):
        colors[i::4, i] = 128
    colors_2 = colors.copy()
    t0 = time.time()
    flag = True
    n = 0
    while True:
        colors[n % 2 :: 2] = 0
        colors[(n + 1) % 2 :: 2] = colors_2[(n + 1) % 2 :: 2]
        if time.time() - t0 >= 13.3:
            if flag:
                colors_2 = rainbow_array(n_pixels)
                flag = False
            colors_2 = np.roll(colors_2, 2, axis=0)
            colors[n % 2 :: 2, 3] = 0 if n % 2 else 32
        await set_pixels(colors, pixels, lock)
        await asyncio.sleep(wait)
        n += 1


async def _trololo(
    pixels: NeoPixel,
    n_eyes: int,
    n_bowtie: int,
    lock: asyncio.Lock,
    wait: float = 0.01,
    period: float = 2.5,
) -> None:
    start = time.perf_counter()
    t0 = time.perf_counter()
    base_color = np.array([255, 240, 0], dtype=np.float32)
    bowtie = np.zeros((n_bowtie, 4), dtype=int)
    bowtie[::2, 0] = 128
    bowtie[1::2, 2] = 128

    n = 0
    while True:
        t = time.perf_counter() - start
        wave = (np.sin(2 * np.pi * t / period) + 1) / 2
        brightness = 0.1 + 0.9 * wave
        color = (base_color * brightness).astype(np.uint8)
        async with lock:
            for i in range(n_eyes):
                pixels[i] = tuple(color)
            for i in range(n_bowtie):
                pixels[n_eyes + i] = bowtie[i] * (i % 2 == n)
            pixels.show()
        if time.perf_counter() - t0 >= period / 4:
            n = 1 - n
            t0 = time.perf_counter()
        await asyncio.sleep(wait)
