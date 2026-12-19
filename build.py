"""Build BioPhDTracker for the computer this runs on, and pack it ready to share.
Usage: python build.py [--out FOLDER] [--check]"""
import argparse, json, os, platform, subprocess, sys, tarfile, tempfile, time, urllib.request, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
MAC, WINDOWS = sys.platform == "darwin", os.name == "nt"
UNUSED = ("asyncio", "curses", "doctest", "ensurepip", "multiprocessing", "pdb", "pydoc", "pydoc_data", "sqlite3", "tkinter", "unittest", "xmlrpc")


def build(out):
    """Returns the program to run and the packed file to share."""
    work = os.path.join(out, "build-files")
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--name", "BioPhDTracker",
           "--add-data", os.path.join(HERE, "ui") + os.pathsep + "ui", "--collect-data", "certifi", "--optimize", "2",
           "--distpath", out, "--workpath", work, "--specpath", work]
    for name in UNUSED:
        cmd += ["--exclude-module", name]
    if not WINDOWS:
        cmd += ["--strip"]
    if MAC:
        cmd += ["--osx-bundle-identifier", "local.biophdtracker", "--icon", os.path.join(HERE, "assets", "icon.icns")]
    else:
        cmd += ["--onefile"]
    if WINDOWS:
        cmd += ["--icon", os.path.join(HERE, "assets", "icon.ico")]
    subprocess.run(cmd + [os.path.join(HERE, "app.py")], check=True)

    system = "Mac" if MAC else "Windows" if WINDOWS else "Linux"
    chip = "ARM" if platform.machine().lower() in ("arm64", "aarch64") else "Intel"
    pack = os.path.join(out, f"BioPhDTracker-{system}-{chip}" + (".zip" if MAC or WINDOWS else ".tar.gz"))
    if MAC:  # ditto keeps the links and signature inside the app
        app = os.path.join(out, "BioPhDTracker.app")
        subprocess.run(["ditto", "-c", "-k", "--keepParent", app, pack], check=True)
        return os.path.join(app, "Contents", "MacOS", "BioPhDTracker"), pack
    program = os.path.join(out, "BioPhDTracker" + (".exe" if WINDOWS else ""))
    if WINDOWS:
        with zipfile.ZipFile(pack, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(program, "BioPhDTracker.exe")
    else:  # a tar file remembers that the program may be run
        with tarfile.open(pack, "w:gz") as t:
            t.add(program, "BioPhDTracker")
    return program, pack


def check(program):
    """Open the finished app a few times, then see whether it can reach its sources."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        for _ in range(3):
            subprocess.run([program, "--self-test", "--data-dir", d], check=True, timeout=120)
            with open(os.path.join(d, "self-test.json"), encoding="utf-8") as f:
                report = json.load(f)
            print("Opened and closed:", report)
            assert report["landing"] == "about" and report["logo"], "the page is incomplete"
            assert report["mode"] == ("window" if MAC or WINDOWS else "browser"), "the app did not open the expected way"
        p = subprocess.Popen([program, "--browser", "--port", "8799", "--data-dir", d])
        try:
            address = os.path.join(d, "open.url")
            for _ in range(120):
                if os.path.exists(address) and os.path.getsize(address):
                    break
                time.sleep(.5)
            with open(address, encoding="utf-8") as f:
                base, token = f.read().split("/#")
            ask = urllib.request.Request(base + "/api/catalog", b"{}", {"X-Token": token})
            found = json.load(urllib.request.urlopen(ask, timeout=180))
            # a website being down is worth reporting but is not a fault in the build
            print(f"Programs found online: {len(found['entries'])}. Problems: {found['errors'] or 'none'}")
        finally:
            if WINDOWS:  # the one-file program runs as two processes
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
            p.terminate()
            p.wait()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "dist"))
    ap.add_argument("--check", action="store_true", help="also open the finished app and test it")
    a = ap.parse_args()
    program, pack = build(os.path.abspath(a.out))
    if a.check:
        check(program)
    print("Ready to share:", pack)
