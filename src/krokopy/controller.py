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
from RPi import GPIO
from smbus2 import SMBus

from .camera import AsyncCamera
from .pixel_routines import lights_for_music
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
            if not self.music_playing:
                await self._reset_pixels()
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

    async def _reset_pixels(self):
        if self._pixel_task and not self._pixel_task.done():
            self._pixel_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._pixel_task
        await self.set_pixels(16 * np.ones((self.n_pixels, 4), dtype=int))

    async def stop_song(self) -> None:
        async with self._music_lock:
            self._mp3_process.terminate()
        await self._mp3_process.wait()

    async def _play_music(self, song_path: Path, *, button_press: bool = True) -> None:
        if self.music_playing:
            await self.stop_song()
            if button_press:
                return
        # self._pixel_task = asyncio.create_task(self.lights_for_music(song_path.stem))
        self._pixel_task = asyncio.create_task(
            lights_for_music(
                song_path.stem,
                self.pixels,
                self.n_eye_l,
                self.n_eye_r,
                self.n_bowtie,
                self._pixel_lock,
            ),
        )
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
