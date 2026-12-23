"""Start the server: `python -m gamer`."""

import argparse

import uvicorn

from gamer.app import create_app


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m gamer", description="Serve two-player browser games."
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="address to listen on (default: %(default)s). There is no login, so "
        "open it to other machines only on a trusted network.",
    )
    parser.add_argument(
        "--port", type=int, default=8000, help="port (default: %(default)s)"
    )
    args = parser.parse_args(argv)
    # Sessions are held in memory, so there must be exactly one worker.
    uvicorn.run(create_app(), host=args.host, port=args.port, workers=1)


if __name__ == "__main__":
    main()
