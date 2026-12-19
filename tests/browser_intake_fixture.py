"""Disposable loopback intake workspace for desktop gstack checks."""
from __future__ import annotations

import argparse
import importlib
import sys
import tempfile
import threading
from pathlib import Path

from stock_predict_mailer.core import Config
from stock_predict_mailer.upload_server import make_server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8788)
    parser.add_argument("--stop-on-stdin-eof", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="intake-browser-") as folder:
        with make_server(Config(Path(folder)), args.port) as server:
            if args.stop_on_stdin_eof:
                # On Windows the first NumPy import via PyArrow can wait for a
                # blocking stdin read. Load it before the fixture watches its parent.
                if sys.platform == "win32":
                    importlib.import_module("numpy")

                def stop_when_parent_exits():
                    sys.stdin.buffer.read()
                    server.shutdown()

                threading.Thread(target=stop_when_parent_exits, daemon=True).start()
            print(f"Disposable browser fixture: http://127.0.0.1:{server.server_port} (synthetic intake only)", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
