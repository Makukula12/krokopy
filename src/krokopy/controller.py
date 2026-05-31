"""Module for all things GPIO and Pi interaction."""
# TODO: Move to pixel/light stuff in pixel_routines. This still has some error and needs to be debugged first.

import asyncio
import colorsys
import contextlib
import logging
import time
from pathlib import Path

import board
import busio
import neopixel
import numpy as np
from adafruit_pca9685 import PCA9685, PWMChannel
from PIL import Image, ImageDraw, ImageFont
from rainbowio import colorwheel
from RPi import GPIO
from smbus2 import SMBus

from .camera import AsyncCamera
from .SSD1305 import SSD1305

logger = logging.getLogger(__name__)


async def set_volume_async(percent: int) -> None:
    """Set the Raspberry Pi's system speaker volume via amixer called as a subprocess."""
    percent = int(np.clip(percent, 0, 100))
    proc = await asyncio.create_subprocess_exec(
        "amixer",
        "sset",
        "PCM",
        f"{percent}%",
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    await proc.wait()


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


class KrokoController:
    """
    Class for controlling GPIOs and resulting system stuff.

    Notes
    -----
    All pins in actual GPIO, not pin position!
    """

    button1_pin = 13
    button2_pin = 26
    pixel_pin = board.D12

    adc_address = 0x68
    config_12bit_ch1 = 0b10010000
    music_folder = Path("/home/techo/music")
    speaker_volume = 85

    servo_freq = 50
    servo_base_len = 72
    servo_max_angle = 45

    def __init__(
        self,
        n_eye_r: int = 16,
        n_eye_l: int = 12,
        n_bowtie: int = 7,
        pixel_brightness: float = 0.2,
    ) -> None:
        self.n_eye_r = n_eye_r
        self.n_eye_l = n_eye_l
        self.n_bowtie = n_bowtie
        self.n_pixels = self.n_eye_r + self.n_eye_l + self.n_bowtie
        self.n_eyes = self.n_eye_r + self.n_eye_l
        self.pixel_brightness = pixel_brightness

        self._prev_button1 = False
        self._prev_button2 = False
        self._mp3_process = None

        self.smbus: SMBus = None
        self.music_list: list[Path | str] = list(self.music_folder.glob("*.mp3"))
        self.music_list.append("Picture")
        self.adc_spacing = 100 / len(self.music_list)
        self.current_song: Path | str | None = None

        self.pixels: neopixel.NeoPixel = None
        self._pixel_task = None
        self.display: SSD1305 = None

        self.pca: PCA9685 | None = None
        self.servo: PWMChannel | None = None
        self.servo_period = int(1e6) // self.servo_freq
        self.min_tick = (500 * 2**12) // self.servo_period
        self.max_tick = (2500 * 2**12) // self.servo_period
        self.servo_array = self.servo_max_angle * np.sin(np.linspace(0, 2 * np.pi, self.servo_base_len)) + 90
        self.servo_array = np.asarray(self.servo_array, dtype=int)
        self._set_servo_pos = 0
        self._servo_task = None

        self.camera = AsyncCamera()
        self.camera_task = None

        GPIO.setmode(GPIO.BCM)
        self._setup_gpio()
        self._setup_adc()
        self._setup_neopixel()
        self._setup_display()
        self._setup_servo()

        self._music_lock = asyncio.Lock()
        self._display_lock = asyncio.Lock()
        self._pixel_lock = asyncio.Lock()
        self._servo_lock = asyncio.Lock()

        self._running = False

    async def startup(self, *, skip_long_init: bool = False) -> None:
        """Start up the program using the full init sequence (Windows boot, Mario, etc.)."""
        await self._init_sequence(skip_long_init=skip_long_init)

    async def shutdown(self) -> None:
        """Try to clean up on shutdown, including turning of LEDs and camera, clearing display and resetting servo."""
        await self._cleanup_on_exit()

    async def _cleanup_on_exit(self) -> None:
        await self.set_pixels(np.zeros((self.n_pixels, 4), dtype=int))
        await self.write_line_to_display("")
        await self.set_servo_pos(0)
        await self.camera.stop()
        GPIO.cleanup()

    def _setup_gpio(self) -> None:
        GPIO.setup(self.button1_pin, GPIO.IN)
        GPIO.setup(self.button2_pin, GPIO.IN)

    def _setup_adc(self) -> None:
        self.smbus = SMBus(1)

    def _setup_neopixel(self) -> None:
        self.pixels = neopixel.NeoPixel(
            self.pixel_pin,
            self.n_pixels,
            brightness=self.pixel_brightness,
            auto_write=False,
            pixel_order=neopixel.GRBW,
        )

    def _setup_display(self) -> None:
        self.display: SSD1305 = SSD1305()
        self.display.Init()
        self.display.clear()

        self.image = Image.new("1", (self.display.width, self.display.height))
        self.draw = ImageDraw.Draw(self.image)
        self.font = ImageFont.load_default()

    def _setup_servo(self) -> None:
        try:
            self.pca = PCA9685(busio.I2C(board.SCL, board.SDA))
            self.pca.frequency = self.servo_freq
            self.servo = self.pca.channels[0]
        except (OSError, ValueError):
            logger.error("Servo motor could not be connected.")
            self.pca = None
            self.servo = None

    async def _init_sequence(self, *, skip_long_init: bool) -> None:
        self.camera_task = asyncio.create_task(self.camera.initialize())
        await set_volume_async(self.speaker_volume)
        await self.set_servo_pos()
        if await self.read_adc_ch1_percentage() == 0.0:
            logger.error("Initial ADC value is 0. Potential connection problem.")
        if skip_long_init:
            await self.camera_task
            return

        await self._windows_fade_in()
        await self.set_pixels(np.zeros((self.n_pixels, 4), dtype=int))
        await self.write_line_to_display("")
        await self.set_servo_pos(-1)
        await asyncio.sleep(4)

        await self._boot_eyes()
        await self.set_servo_pos(0)

        await self._here_we_go()

        await self.camera_task

    async def fade_in_neopixels(self, max_val: int = 255, *, bowtie: bool = False) -> None:
        colors = np.zeros((self.n_pixels, 4), dtype=int)
        n = 0
        while colors[0, 3] < max_val:
            if bowtie:
                colors += 1
            else:
                colors[: self.n_eyes, n] += 1
            await self.set_pixels(colors)
            await asyncio.sleep(0.01)
            n = (n + 1) % 4

    async def _windows_fade_in(self) -> None:
        task = asyncio.create_task(self.fade_in_neopixels())
        try:
            await self.write_multi_to_display(["Hi, I'm Kroki 2.0", "Here we go!"], [1, 3])
            process = await asyncio.create_subprocess_exec(
                "mpg123",
                "/home/techo/music/boot/windows_boot_error.mp3",
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await process.wait()
        finally:
            task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    async def _boot_eyes(self, wait: float = 0.05) -> None:
        colors = np.zeros((self.n_pixels, 4), dtype=int)
        r_array = np.linspace(0, 255, self.n_eye_r, dtype=int)

        t0 = time.monotonic()
        while time.monotonic() - t0 < 5:
            colors[: self.n_eye_r, 0] = r_array
            await self.set_pixels(colors)
            await asyncio.sleep(wait)
            r_array = np.roll(r_array, 1)

    async def _here_we_go(self) -> None:
        await self.write_multi_to_display(["Hi, I'm Kroki 2.0", "Here we go!"], [1, 3])
        task = asyncio.create_task(self.fade_in_neopixels(16, bowtie=True))
        process = await asyncio.create_subprocess_exec(
            "mpg123",
            "/home/techo/music/boot/SuperMario64_HereWeGo.mp3",
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await process.wait()
        await task

    @property
    def button1(self) -> bool:
        """Get the status of button 1 (True: pressed, False: not pressed)."""
        return GPIO.input(self.button1_pin) == GPIO.LOW

    @property
    def flank1(self) -> bool:
        """Detect a flank of button 1 by comparing to the last polled button state."""
        button1 = self.button1
        ret = button1 and not self._prev_button1
        self._prev_button1 = button1
        return ret

    @property
    def button2(self) -> bool:
        """Get the status of button 2 (True: pressed, False: not pressed)."""
        return GPIO.input(self.button2_pin) == GPIO.LOW

    @property
    def flank2(self) -> bool:
        """Detect a flank of button 2 by comparing to the last polled button state."""
        button2 = self.button2
        ret = button2 and not self._prev_button2
        self._prev_button2 = button2
        return ret

    async def read_adc_ch1_percentage(self) -> float:
        loop = asyncio.get_running_loop()
        try:
            await loop.run_in_executor(
                None,
                self.smbus.write_byte,
                self.adc_address,
                self.config_12bit_ch1,
            )
            await asyncio.sleep(0.02)
            data = await loop.run_in_executor(
                None,
                self.smbus.read_i2c_block_data,
                self.adc_address,
                0,
                3,
            )
            raw = (data[0] << 8) | data[1]
            if raw >= 0x800:
                raw -= 0x1000
            return 100 * raw / 2**11
        except OSError:
            return 0.0

    async def get_song_from_adc(self, adc_value) -> Path | str:
        adc_value = np.clip(adc_value, 0, 100)
        for i, path in enumerate(self.music_list):
            if adc_value < (i + 1) * self.adc_spacing:
                return path
        error_message = "Skipping all song options should not be possible"
        raise RuntimeError(error_message)

    async def set_pixels(self, colors: np.ndarray) -> None:
        """Set the NeoPixels to the provided RGBW colors."""
        colors = np.clip(colors, 0, 255).astype(int)
        async with self._pixel_lock:
            for i, color in enumerate(colors):
                self.pixels[i] = tuple([int(c) for c in color])
            self.pixels.show()

    async def write_line_to_display(self, text: str, row: int = 0, prepend: str = "   ") -> None:
        """
        Write a line of text to the display.

        Parameters
        ----------
        text : str
            Text to write.
        row : int
            Which row to write the text to. (Default: 0)
        prepend : str
            Text to prepend to provided text, for example for centering. (Default: "   ")
        """
        async with self._display_lock:
            self.draw.rectangle(
                (0, 0, self.display.width, self.display.height),
                outline=0,
                fill=0,
            )
            self.draw.text((0, 6 * row), prepend + text, font=self.font, fill=255)
            self.display.getbuffer(self.image)
            self.display.ShowImage()

    async def write_multi_to_display(self, text: list[str], rows: list[int], prepend: str = "   ") -> None:
        """
        Write multiple lines of text to the display.

        Parameters
        ----------
        text : list[str]
            Text to write.
        rows : list[int]
            Which rows to write the text to. Need one row per text string.
        prepend : str
            Text to prepend to provided text, for example for centering. (Default: "   ")
        """
        async with self._display_lock:
            self.draw.rectangle(
                (0, 0, self.display.width, self.display.height),
                outline=0,
                fill=0,
            )
            for t, r in zip(text, rows, strict=True):
                self.draw.text((0, 6 * r), prepend + t, font=self.font, fill=255)
            self.display.getbuffer(self.image)
            self.display.ShowImage()

    def _write_servo_position(self) -> None:
        tick = self.min_tick + (self.servo_array[self._set_servo_pos] * (self.max_tick - self.min_tick) // 180)
        self.servo.duty_cycle = tick << 4

    async def set_servo_pos(self, pos: int | None = None) -> None:
        async with self._servo_lock:
            if self.servo is None:
                return
            if pos == -1:
                self.servo.duty_cycle = int(self.min_tick + 0.2 * (self.max_tick - self.min_tick)) << 4
                return
            if pos is not None:
                self._set_servo_pos = pos
            self._write_servo_position()
        if pos is not None:
            await asyncio.sleep(0.01)

    async def drive_servo_rounds(self, n_rounds: int) -> None:
        for _ in range(n_rounds * self.servo_base_len):
            self._set_servo_pos = (self._set_servo_pos + 1) % self.servo_base_len
            await self.set_servo_pos()
            await asyncio.sleep(0.012)

    async def run(self) -> None:
        self._running = True
        logger.info("Kroko running...")
        await asyncio.gather(self._poll_gpio(), self._poll_i2c())

    async def _poll_gpio(self) -> None:
        while self._running:
            if self.flank1:
                if isinstance(self.current_song, Path):
                    asyncio.create_task(self._play_music(self.current_song))
                else:
                    asyncio.create_task(self.take_picture())
            if self.flank2:
                asyncio.create_task(self._handle_button2())
            await asyncio.sleep(0.01)  # 10ms polling

    async def _poll_i2c(self) -> None:
        while self._running:
            percentage = await self.read_adc_ch1_percentage()
            self.current_song = await self.get_song_from_adc(percentage)
            if not (self._mp3_process and self._mp3_process.returncode is None):
                if isinstance(self.current_song, Path):
                    await self.write_multi_to_display(["Choose a song:", self.current_song.stem], [1, 3])
                else:
                    await self.write_line_to_display("Take picture :)", row=2)
            await asyncio.sleep(0.01)

    @property
    def music_playing(self) -> bool:
        return self._mp3_process and self._mp3_process.returncode is None

    async def stop_song(self) -> None:
        async with self._music_lock:
            self._mp3_process.terminate()
        await self._mp3_process.wait()
        if not self._pixel_task.done():
            self._pixel_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._pixel_task
        await self.set_pixels(16 * np.ones((self.n_pixels, 4), dtype=int))

    async def _play_music(self, song_path: Path, *, button_press: bool = True) -> None:
        if self.music_playing:
            await self.stop_song()
            if button_press:
                return
        self._pixel_task = asyncio.create_task(self.lights_for_music(song_path.stem))
        # self._pixel_task = asyncio.create_task(
        #     lights_for_music(
        #         song_path.stem,
        #         self.pixels,
        #         self.n_eye_l,
        #         self.n_eye_r,
        #         self.n_bowtie,
        #         self._pixel_lock,
        #     ),
        # )
        async with self._music_lock:
            self._mp3_process = await asyncio.create_subprocess_exec(
                "mpg123",
                str(song_path),
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
        await self.write_multi_to_display(["Now playing:", song_path.stem], [1, 3])

    async def take_picture(self) -> None:
        if not self.camera.running:
            await self.camera.initialize()
        await self.camera.capture_image()

    async def _handle_button2(self) -> None:
        if self._servo_task and not self._servo_task.done():
            self._servo_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._servo_task
        else:
            self._servo_task = asyncio.create_task(self.drive_servo_rounds(5))

    async def lights_for_music(self, song_name: str) -> None:
        song = song_name.lower()
        if "epic" in song:
            await self.rainbow_cycle()
        elif "jeopardy" in song:
            await self._jeopardy_eyes()
        elif "pedro" in song:
            await self._pedro()
        elif "shooting" in song:
            await self.rainbow_cycle(0.02)
        elif "trololo" in song:
            await self._trololo()
        elif "wii" in song:
            await self._ocean_wave_rgbw()
        elif "street" in song:
            await self._disco_lightshow()
        elif "snap" in song:
            await self._snap1()
        elif "bond" in song:
            await self._bond_lightshow()
        elif "mario" in song:
            await self._super_mario_lightshow()
        elif "pinky" in song:
            await self._pinky_lightshow()
        elif "cantina" in song:
            await self._cantina_lightshow()

    async def rainbow_cycle(self, wait: float = 0.01) -> None:
        pixel_indices = np.arange(self.n_pixels)
        while True:
            for color in range(255):
                idx = (pixel_indices * 256 // self.n_pixels) + color * 5
                idx = idx & 255

                packed = np.array([colorwheel(int(i)) for i in idx], dtype=np.uint32)
                r = (packed >> 16) & 0xFF
                g = (packed >> 8) & 0xFF
                b = packed & 0xFF

                colors = np.stack((r, g, b), axis=1).astype(np.float32)
                colors = colors.astype(np.uint8)
                async with self._pixel_lock:
                    for i in range(self.n_pixels):
                        self.pixels[i] = tuple(colors[i])
                    self.pixels.show()
                await asyncio.sleep(wait)

    async def _jeopardy_eyes(self, wait: float = 0.45) -> None:
        colors = np.zeros((self.n_pixels, 4), dtype=int)
        r_array = np.zeros((self.n_bowtie, 4), dtype=int)
        r_array[0, 0] = 255

        await asyncio.sleep(1.2)
        t0 = time.time()
        trigger_flag = True
        trigger_flag_2 = True
        n = 0
        while True:
            colors[self.n_eyes :] = r_array
            await self.set_pixels(colors)
            await asyncio.sleep(wait)
            r_array = np.roll(r_array, 1, axis=0)
            if trigger_flag and n % 7 == 6:
                r_array = np.roll(r_array, 1, axis=0)
                n = 0
            if trigger_flag and time.time() - t0 >= 7.0:
                trigger_flag = False
                r_array[int(np.argmax(r_array) + self.n_bowtie // 2) % self.n_bowtie, 1] = 255
            if trigger_flag_2 and time.time() - t0 >= 14.5:
                trigger_flag_2 = False
                r_array *= 0
                r_array[::4, 0] = 128
                r_array[1::4, 1] = 128
                r_array[2::4, 2] = 128
                r_array[3::4, 3] = 128
            n += 1

    async def _pedro(self, wait: float = 0.19) -> None:
        colors = np.zeros((self.n_pixels, 4), dtype=int)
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
                    colors_2 = rainbow_array(self.n_pixels)
                    flag = False
                colors_2 = np.roll(colors_2, 2, axis=0)
                colors[n % 2 :: 2, 3] = 0 if n % 2 else 32
            await self.set_pixels(colors)
            await asyncio.sleep(wait)
            n += 1

    async def _trololo(self, wait: float = 0.01, period: float = 2.5) -> None:
        start = time.perf_counter()
        t0 = time.perf_counter()
        base_color = np.array([255, 240, 0], dtype=np.float32)
        bowtie = np.zeros((self.n_bowtie, 4), dtype=int)
        bowtie[::2, 0] = 128
        bowtie[1::2, 2] = 128

        n = 0
        while True:
            t = time.perf_counter() - start
            wave = (np.sin(2 * np.pi * t / period) + 1) / 2
            brightness = 0.1 + 0.9 * wave
            color = (base_color * brightness).astype(np.uint8)
            async with self._pixel_lock:
                for i in range(self.n_eyes):
                    self.pixels[i] = tuple(color)
                for i in range(self.n_bowtie):
                    self.pixels[self.n_eyes + i] = bowtie[i] * (i % 2 == n)
                self.pixels.show()
            if time.perf_counter() - t0 >= period / 4:
                n = 1 - n
                t0 = time.perf_counter()
            await asyncio.sleep(wait)

    async def _ocean_wave_rgbw(self, wait: float = 0.01, period: float = 4.0) -> None:
        start = time.perf_counter()
        pixel_indices = np.arange(self.n_pixels)

        purple = np.array([120, 0, 180], dtype=np.float32)
        teal = np.array([0, 140, 120], dtype=np.float32)
        while True:
            t = time.perf_counter() - start

            phase = 2 * np.pi * t / period + pixel_indices * 0.3
            mix = (np.sin(phase) + 1) / 2

            rgb = purple * (1 - mix[:, None]) + teal * mix[:, None]
            brightness = 0.3 + 0.7 * ((np.sin(2 * np.pi * t / period) + 1) / 2)
            rgb *= brightness

            white = np.min(rgb, axis=1) * 0.5  # tune this factor
            rgb -= white[:, None]

            rgb = rgb.clip(0, 255).astype(np.uint8)
            white = white.clip(0, 255).astype(np.uint8)

            async with self._pixel_lock:
                for i in range(self.n_pixels):
                    r, g, b = rgb[i]
                    w = white[i]
                    self.pixels[i] = (int(r), int(g), int(b), int(w))
                self.pixels.show()
            await asyncio.sleep(wait)

    async def _disco_lightshow(self, wait: float = 0.01, period: float = 1.1, bpm: float = 108.0) -> None:
        start = time.perf_counter()
        pixel_indices = np.arange(self.n_pixels)
        # Base colors
        purple = np.array([180, 0, 255], dtype=np.float32)
        teal = np.array([0, 200, 180], dtype=np.float32)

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

            rgb = np.clip(rgb, 0, 255).astype(np.uint8)
            white = np.clip(white, 0, 255).astype(np.uint8)

            async with self._pixel_lock:
                for i in range(self.n_pixels):
                    r, g, b = rgb[i]
                    w = white[i]
                    self.pixels[i] = (int(r), int(g), int(b), int(w))
                self.pixels.show()
            await asyncio.sleep(wait)

    async def _snap1(self) -> None:
        colors = np.zeros((self.n_pixels, 4), dtype=int)
        colors[:, 0] = 64
        await self.set_pixels(colors)

    async def _bond_lightshow(self, wait: float = 0.02, wave_period: float = 2.0, bpm: float = 140.0) -> None:
        start = time.perf_counter()
        pixel_indices = np.arange(self.n_pixels)

        deep_red = np.array([130, 0, 50], dtype=np.float32)
        midnight_blue = np.array([0, 0, 120], dtype=np.float32)
        shadow_purple = np.array([80, 0, 100], dtype=np.float32)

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

            rgb = np.clip(rgb, 0, 255).astype(np.uint8)
            white = np.clip(white, 0, 255).astype(np.uint8)

            async with self._pixel_lock:
                for i in range(self.n_pixels):
                    r, g, b = rgb[i]
                    w = white[i]
                    self.pixels[i] = (int(r), int(g), int(b), int(w))
                self.pixels.show()
            await asyncio.sleep(wait)

    async def _super_mario_lightshow(self, wait: float = 0.02, bpm: float = 160.0) -> None:
        start = time.perf_counter()
        pixel_indices = np.arange(self.n_pixels)

        beat_period = 60 / bpm
        while True:
            t = time.perf_counter() - start

            phase = 2 * np.pi * t / (beat_period * 2) + pixel_indices * 0.4
            color_indices = ((np.sin(phase) + 1) / 2 * 255).astype(int)
            colors = np.array([colorwheel(c % 255) for c in color_indices], dtype=np.uint32)

            r = ((colors >> 16) & 0xFF).astype(np.float32)
            g = ((colors >> 8) & 0xFF).astype(np.float32)
            b = (colors & 0xFF).astype(np.float32)
            rgb = np.stack([r, g, b], axis=1)

            twinkle = np.random.rand(self.n_pixels) < 0.05  # 5% chance per pixel
            rgb[twinkle] += 50  # brighten twinkle pixels

            rgb = np.clip(rgb, 0, 255)
            white = np.min(rgb, axis=1) * 0.3
            rgb -= white[:, None]
            rgb = rgb.astype(np.uint8)
            white = white.astype(np.uint8)

            async with self._pixel_lock:
                for i in range(self.n_pixels):
                    r, g, b = rgb[i]
                    w = white[i]
                    self.pixels[i] = (int(r), int(g), int(b), int(w))
                self.pixels.show()
            await asyncio.sleep(wait)

    async def _pinky_lightshow(self, wait: float = 0.02, period: float = 2.0) -> None:
        start = time.perf_counter()
        pixel_indices = np.arange(self.n_pixels)

        brain_color = np.array([50, 0, 120], dtype=np.float32)  # Dark purple
        pinky_colors = [
            np.array([255, 105, 180], dtype=np.float32),  # Hot pink
            np.array([255, 255, 0], dtype=np.float32),  # Yellow
            np.array([0, 255, 255], dtype=np.float32),
        ]  # Cyan

        while True:
            t = time.perf_counter() - start
            cycle = int(t / period) % 2  # alternate every `period` seconds
            if cycle == 0:
                phase = 2 * np.pi * t / (period * 2) + pixel_indices * 0.2
                mix = (np.sin(phase) + 1) / 2
                rgb = brain_color * (1 - mix[:, None]) + np.array([0, 0, 80]) * mix[:, None]  # subtle dark sweep
            else:
                indices = ((np.sin(2 * np.pi * t * 3 + pixel_indices * 0.5) + 1) / 2 * 255).astype(int)
                colors = np.array([colorwheel(i % 255) for i in indices], dtype=np.uint32)
                r = ((colors >> 16) & 0xFF).astype(np.float32)
                g = ((colors >> 8) & 0xFF).astype(np.float32)
                b = (colors & 0xFF).astype(np.float32)
                rgb = np.stack([r, g, b], axis=1)

                mask = np.random.rand(self.n_pixels) < 0.3
                for i, m in enumerate(mask):
                    if m:
                        rgb[i] = pinky_colors[np.random.randint(0, len(pinky_colors))]
            white = np.min(rgb, axis=1) * 0.4
            rgb -= white[:, None]
            rgb = np.clip(rgb, 0, 255).astype(np.uint8)
            white = np.clip(white, 0, 255).astype(np.uint8)
            async with self._pixel_lock:
                for i in range(self.n_pixels):
                    r, g, b = rgb[i]
                    w = white[i]
                    self.pixels[i] = (int(r), int(g), int(b), int(w))
                self.pixels.show()
            await asyncio.sleep(wait)

    async def _cantina_lightshow(self, wait: float = 0.02, period: float = 1.0) -> None:
        start = time.perf_counter()
        segments = [
            ("eye_r", self.n_eye_r, np.array([[0, 50, 150], [0, 150, 100], [50, 0, 150]], dtype=np.float32)),
            ("eye_l", self.n_eye_l, np.array([[200, 0, 0], [220, 50, 20], [180, 20, 0]], dtype=np.float32)),
            ("bowtie", self.n_bowtie, np.array([[200, 100, 0], [180, 150, 0], [220, 80, 0]], dtype=np.float32)),
        ]
        start_idx = 0
        segment_info = []
        for _, length, palette in segments:
            segment_info.append((start_idx, length, palette))
            start_idx += length
        while True:
            t = time.perf_counter() - start
            async with self._pixel_lock:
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
                    # ---- Clip & convert ----
                    rgb = np.clip(rgb, 0, 255).astype(np.uint8)
                    white = np.clip(white, 0, 255).astype(np.uint8)
                    # ---- Update pixels ----
                    for i in range(length):
                        r, g, b = rgb[i]
                        w = white[i]
                        self.pixels[start_idx + i] = (int(r), int(g), int(b), int(w))
                self.pixels.show()
            await asyncio.sleep(wait)

    @staticmethod
    async def test_api() -> None:
        """Simple test function for API."""
        logger.info("API request received")

    async def api_play_song(self, song: str | None = None, message: str | None = None) -> None:
        song_path = self.current_song if not song else (self.music_folder / song).with_suffix(".mp3")
        if not song_path.exists():
            raise FileNotFoundError
        await self._play_music(song_path, button_press=False)
        if message:
            await self.write_line_to_display(text=message, row=2)
