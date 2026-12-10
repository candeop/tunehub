"""Run the fake Zenodo service directly with ``python -m fakenodo``."""

import argparse
import os

from fakenodo.server import create_server


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Fakenodo development service.")
    parser.add_argument("--host", default=os.getenv("FAKENODO_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.getenv("FAKENODO_PORT", "8000")))
    args = parser.parse_args()

    server = create_server(args.host, args.port)
    host, port = server.server_address[:2]
    print(f"Fakenodo listening on http://{host}:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
