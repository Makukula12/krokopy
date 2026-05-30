import asyncio
import logging
import signal

from krokopy.controller import KrokoController


def handle_sigterm(signum, frame) -> None:
    print("SIGTERM received → simulating Ctrl+C")
    raise KeyboardInterrupt


signal.signal(signal.SIGTERM, handle_sigterm)


async def main() -> None:
    kroko = None
    try:
        kroko = KrokoController()
        await kroko.startup()
        await kroko.run()
    finally:
        if kroko is not None:
            await kroko.shutdown()


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    asyncio.run(main())
