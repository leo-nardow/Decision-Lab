"""Exercise the deploy folder over real HTTP, at root and a GitHub Pages prefix."""

import functools
import hashlib
import json
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen

from tests.check_decision_browser import main as check_dashboard
from src.lyon.deploy import build_deploy
from src.utils.downloader import file_hash

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "/mobility-decision-lab/"


class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith(PREFIX):
            self.path = "/" + self.path[len(PREFIX):]
        super().do_GET()

    def log_message(self, *_):
        pass


def main():
    folder = build_deploy(ROOT)
    manifest = json.loads((folder / "manifest.json").read_text())
    for name, meta in manifest.items():
        path = folder.joinpath(*name.split("/"))
        assert file_hash(path) == meta["sha256"], name
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=str(folder)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    output = ROOT / "data" / "metadata" / "deploy_ui_validation"
    try:
        for suffix, label in (("/", "root"), (PREFIX, "subpath")):
            for name in manifest:
                with urlopen(f"http://127.0.0.1:{server.server_port}{suffix}{name}") as response:
                    assert response.status == 200, name
                    assert hashlib.sha256(response.read()).hexdigest() == manifest[name]["sha256"], name
            check_dashboard(
                f"http://127.0.0.1:{server.server_port}{suffix}index.html", output / label)
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
    print("deploy: HTTP racine et sous-chemin, cinq vues et historique, exports, mode hors tuiles OK")


if __name__ == "__main__":
    main()
