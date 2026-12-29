"""Read Chrome DevTools' list of open pages (JSON on stdin) and print the address of the WiWiPhotography window, if it is up.

Used by smoke_test_mac.sh: an Electron app started with --remote-debugging-port lists its windows at /json.
Prints nothing while the window is still showing the "Starting…" screen or is not open yet.
"""
import json
import sys
from urllib.parse import urlsplit

try:
    pages = json.load(sys.stdin)
except ValueError:
    pages = []
for page in pages:
    url = page.get("url", "")
    parts = urlsplit(url)
    if page.get("type") == "page" and parts.hostname == "127.0.0.1" and page.get("title") == "WiWiPhotography":
        print(f"{parts.scheme}://{parts.netloc}/")
        break
