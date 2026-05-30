"""Module for async capturing of images."""

import asyncio
import contextlib
import logging
import time

import cv2
from picamera2 import Picamera2

logger = logging.getLogger(__name__)


class AsyncCamera:
    """Asynchronous camera controller."""

    def __init__(self) -> None:
        self.picam2 = None
        self.running = False
        self._lock = asyncio.Lock()

    async def initialize(self) -> None:
        """Initialize the camera asynchronously."""
        with contextlib.suppress(IndexError):
            async with self._lock:
                if self.running:
                    return

                self.picam2 = await asyncio.to_thread(Picamera2)
                await asyncio.to_thread(
                    self.picam2.configure,
                    self.picam2.create_still_configuration(),
                )
                await asyncio.to_thread(self.picam2.start)
                self.running = True

    async def capture_image(self, filename: str | None = None) -> str | None:
        """Capture an image asynchronously."""
        async with self._lock:
            if not self.running:
                logger.error("Camera not initialized, image could not be captured.")
                return None

            filename: str = filename or f"/home/techo/images/image_{int(time.time())}.jpg"
            frame = await asyncio.to_thread(self.picam2.capture_array)
        frame = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
        frame = cv2.rotate(frame, cv2.ROTATE_90_CLOCKWISE)
        await asyncio.to_thread(cv2.imwrite, filename, frame)
        return filename

    async def stop(self) -> None:
        """Stop the camera."""
        async with self._lock:
            if self.picam2:
                await asyncio.to_thread(self.picam2.stop)
                self.running = False
