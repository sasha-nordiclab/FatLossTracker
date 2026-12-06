#!/usr/bin/env python3
"""Fat Loss Tracker as a standalone macOS app.

Starts the same local server as app.py on a free 127.0.0.1 port and shows the
interface in its own window (the system WebKit via pywebview).
PyInstaller builds "Fat Loss Tracker.app" from this file — see packaging/build.sh.
"""
from __future__ import annotations

import json
import sys
import threading
import urllib.request

import app as server
from flt import __version__, store

def start_server() -> str:
    srv = server.make_server(0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_address[1]}/"


def selftest() -> int:
    """Checks a build without opening a window: resources are present and the server responds."""
    url = start_server()
    page = urllib.request.urlopen(url, timeout=5).read().decode("utf-8")
    state = json.load(urllib.request.urlopen(url + "api/state", timeout=5))
    ok = "<title>" in page and state.get("version") == __version__
    print(f"selftest {'OK' if ok else 'FAILED'}: version {state.get('version')}, "
          f"page {len(page)} chars, data: {store.DATA}")
    return 0 if ok else 1


def main() -> int:
    if "--selftest" in sys.argv:
        return selftest()
    import webview

    url = start_server()
    webview.settings["ALLOW_DOWNLOADS"] = True
    webview.create_window("Fat Loss Tracker", url, width=1320, height=900, min_size=(980, 640),
                          text_select=True, background_color="#f4f5f7")
    webview.start()
    return 0


if __name__ == "__main__":
    sys.exit(main())
