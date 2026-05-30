import asyncio
import signal

from krokopy.controller import KrokoController


def handle_sigterm(signum, frame):
    print("SIGTERM received → simulating Ctrl+C")
    raise KeyboardInterrupt


signal.signal(signal.SIGTERM, handle_sigterm)


if __name__ == "__main__":
    try:
        with KrokoController() as kroko:
            asyncio.run(kroko.run())
    except KeyboardInterrupt:
        pass
