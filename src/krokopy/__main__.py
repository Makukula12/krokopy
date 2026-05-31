import argparse
import logging

import uvicorn

from .api.app import create_app


def _config_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="krokopy", description="Krokopy CLI")
    parser.add_argument("--skip-long-init", action="store_true", help="Skip the initial controller routine")
    return parser


def main() -> None:
    """Start Kroko controller and API server."""
    parser = _config_parser()
    args = parser.parse_args()

    app = create_app(skip_long_init=args.skip_long_init)

    uvicorn.run(app, host="0.0.0.0", port=8000)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    main()
