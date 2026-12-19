"""BioPhDTracker: a small desktop window on top of a private local server."""
import argparse
import base64
import http.server
import json
import os
import re
import secrets
import sys
import threading
import time
import webbrowser

import tracker as tracker_mod

UI = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "ui")
FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/style.css": ("style.css", "text/css"),
         "/logo.png": ("logo.png", "image/png")}


def downloads():
    d = os.path.expanduser("~/Downloads")
    return d if os.path.isdir(d) else os.path.expanduser("~")


def save_png(data_url, folder, name="interviews"):
    m = re.fullmatch(r"data:image/png;base64,([A-Za-z0-9+/=]+)", data_url or "")
    raw = base64.b64decode(m.group(1)) if m else b""
    if not raw.startswith(b"\x89PNG"):
        raise ValueError("The image could not be created.")
    stem = time.strftime(f"phd-{'acceptances' if name == 'offers' else 'interviews'}-%Y-%m-%d")
    for n in range(1, 1000):
        path = os.path.join(folder, f"{stem}{'' if n == 1 else f'-{n}'}.png")
        try:
            with open(path, "xb") as f:
                f.write(raw)
            return path
        except FileExistsError:
            continue
    raise ValueError("Too many images with today's date in that folder.")


def make_server(tr, port=0, image_dir=None):
    token = secrets.token_urlsafe(24)
    drawn = {"event": threading.Event(), "report": None}
    pages = set()  # open connections, one for each tab showing the app

    def call(name, b):
        if name == "state":
            return tr.state()
        if name == "drawn":
            drawn["report"] = b
            drawn["event"].set()
            return {}
        if name == "catalog":
            return tr.catalog()
        if name == "add":
            pid = tr.add(b.get("university"), b.get("program"), kind=b.get("kind"))
            if pid in tr.unchecked():
                tr.look_up(pid)
            return {"id": pid}
        if name == "examples":
            for u, p, also, note in tracker_mod.EXAMPLES:
                try:
                    tr.add(u, p, also, tracker_mod.NOTE + note, b.get("kind"))
                except ValueError:
                    pass  # already listed
                if b.get("mine"):
                    try:
                        tr.check_add(u, p)
                    except ValueError:
                        pass  # already there
            tr.look_up(*tr.unchecked())
            return {}
        if name == "remove":
            return tr.remove(b.get("id"), b.get("kind"))
        if name == "clear":
            return tr.clear(b.get("section"))
        if name == "check_add":
            pid = tr.check_add(b.get("university"), b.get("program"), not b.get("from_charts"))
            if pid in tr.unchecked():
                tr.look_up(pid)
            return {"id": pid}
        if name == "check_remove":
            return tr.check_remove(b.get("id"))
        if name == "item_add":
            return tr.item_add(b.get("id"), b.get("label"))
        if name == "item_edit":
            return tr.item_edit(b.get("id"), b.get("item"), b.get("done"), b.get("date"), bool(b.get("remove")))
        if name == "undo":
            return tr.undo()
        if name == "edit":
            if tr.edit(b.get("id"), b.get("changes") or {}):
                tr.look_up(b.get("id"))
            return {}
        if name == "refresh":
            tr.refresh(b.get("id"))
            return {}
        if name == "sheets":
            return tr.set_sheets(b.get("sheets") or [])
        if name == "image":
            return {"path": save_png(b.get("png"), image_dir or downloads(), b.get("kind"))}
        if name == "open":
            if not re.match(r"https?://", b.get("url") or ""):
                raise ValueError("That link can't be opened.")
            webbrowser.open(b["url"])
            return {}
        raise ValueError("Unknown request.")

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, code, body, kind="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data: blob:; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def local(self):
            return self.headers.get("Host") in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}")

        def alive(self):
            """Trickle bytes to a tab for as long as it stays open."""
            self.send_response(200)
            self.end_headers()
            pages.add(self)
            try:
                while True:
                    self.wfile.write(b".")
                    time.sleep(1)
            except OSError:
                pass  # the tab was closed
            finally:
                pages.discard(self)

        def do_GET(self):
            hit = FILES.get(self.path.split("?")[0])
            if not self.local() or not hit:
                return self.send(404, b"Not found", "text/plain")
            with open(os.path.join(UI, hit[0]), "rb") as f:
                self.send(200, f.read(), hit[1])

        def do_POST(self):
            # The token stops other web pages and programs from driving the app.
            if not self.local() or not secrets.compare_digest(self.headers.get("X-Token", ""), token):
                return self.send(403, b'{"error":"Not allowed."}')
            if self.path == "/api/alive":
                return self.alive()
            try:
                size = int(self.headers.get("Content-Length", 0))
                if size > 30_000_000:
                    raise ValueError("That is too large.")
                body = json.loads(self.rfile.read(size) or b"{}")
                result = call(self.path.removeprefix("/api/"), body)
                self.send(200, json.dumps(result or {}).encode())
            except ValueError as e:
                self.send(400, json.dumps({"error": str(e)}).encode())
            except OSError as e:
                self.send(500, json.dumps({"error": f"Could not save: {e.strerror}"}).encode())

    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    server.drawn, server.pages = drawn, pages
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}/#{token}"


def only_copy(folder):
    """Hold a lock so two windows never overwrite each other's list."""
    f = open(os.path.join(folder, "app.lock"), "a+")
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        return None


def window_toolkit():
    """The library that draws the app's own window, or None where the web browser is the better choice."""
    if sys.platform.startswith("linux"):
        return None  # window toolkits differ between Linux versions; every desktop has a browser
    try:
        import webview
        if os.name == "nt":
            from webview.platforms import winforms
            if winforms.renderer != "edgechromium":
                return None  # only the Internet Explorer engine is here, and it can't show the page
        return webview
    except Exception:
        return None


def open_in_browser(url):
    if getattr(sys, "frozen", False) and sys.platform.startswith("linux"):
        # the packaged app points programs at its own libraries, which would break the browser
        old = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
        os.environ.pop("LD_LIBRARY_PATH", None)
        if old:
            os.environ["LD_LIBRARY_PATH"] = old
    webbrowser.open(url)


def wait_for_pages(pages, first=120, last=10):
    """Return once every browser tab showing the app has been closed. Reloading a tab takes less than `last` seconds."""
    seen, empty = False, time.monotonic()
    while time.monotonic() - empty < (last if seen else first):
        if pages:
            seen, empty = True, time.monotonic()
        time.sleep(.5)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--browser", action="store_true", help="use your web browser instead of a window")
    ap.add_argument("--port", type=int, default=0, help="keep running on this port until stopped")
    ap.add_argument("--data-dir")
    ap.add_argument("--self-test", action="store_true", help="draw the page once, write self-test.json and quit")
    args, _ = ap.parse_known_args()
    tr = tracker_mod.Tracker(args.data_dir)
    address = os.path.join(tr.folder, "open.url")  # lets a second launch find the tab that is already open
    lock = only_copy(tr.folder)
    if not lock:
        if os.path.exists(address):
            with open(address, encoding="utf-8") as f:
                open_in_browser(f.read())
        sys.exit("BioPhDTracker is already open.")
    if os.path.exists(address):
        os.remove(address)
    server, url = make_server(tr, args.port)
    if not args.self_test:
        tr.look_up(*tr.unchecked())
    webview = None if args.browser else window_toolkit()
    drawn = server.drawn
    if webview:
        window = webview.create_window("BioPhDTracker", url, width=1180, height=820, min_size=(720, 520), hidden=args.self_test)

        def close_when_drawn():
            drawn["event"].wait(60)
            window.destroy()
        webview.start(close_when_drawn if args.self_test else None)
    else:
        with open(os.open(address, os.O_WRONLY | os.O_CREAT, 0o600), "w", encoding="utf-8") as f:
            f.write(url)
        print(url, flush=True)
        try:
            if args.port:
                threading.Event().wait()
            open_in_browser(url)
            drawn["event"].wait(60) if args.self_test else wait_for_pages(server.pages)
        except KeyboardInterrupt:
            pass
        os.remove(address)
    if args.self_test:
        report = {"mode": "window" if webview else "browser", **(drawn["report"] or {"error": "the page did not draw"})}
        with open(os.path.join(tr.folder, "self-test.json"), "w", encoding="utf-8") as f:
            json.dump(report, f)
        print(json.dumps(report), flush=True)
    # The window toolkit can leave a thread that never finishes, which would keep a hidden copy running and
    # block the next launch. Every change is already saved, so let any write finish and then leave at once.
    tr.lock.acquire(timeout=3)
    os._exit(1 if args.self_test and not drawn["report"] else 0)


if __name__ == "__main__":
    main()
