import hashlib, json, os, re, secrets, shutil, socket, subprocess, sys, threading, time, webbrowser
import urllib.request
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse, parse_qs

HERE = Path(__file__).parent
DOWNLOADS = HERE / "firmware"
KEYFILE = HERE / ".key"
if not KEYFILE.exists():
    KEYFILE.write_text(secrets.token_urlsafe(16))
KEY = KEYFILE.read_text().strip()
PORT = 8765
jobs = {}
updates = {"n": 0}

def fingerprint(name):
    return hashlib.sha256((HERE / name).read_bytes()).hexdigest()

STARTED = {n: fingerprint(n) for n in ("index.html", "app.py")}
updates["site"] = STARTED["index.html"]

REPO = "https://raw.githubusercontent.com/amirizadiiran-eng/os-switcher/main/"

def pull_from_github():
    print("Checking GitHub for a newer OS Switcher...")
    try:
        new = {}
        for name in ("index.html", "app.py"):
            req = urllib.request.Request(REPO + name, headers={"User-Agent": "OSSwitcher"})
            with urllib.request.urlopen(req, timeout=20) as r:
                data = r.read()
            if data.replace(b"\r\n", b"\n") != (HERE / name).read_bytes().replace(b"\r\n", b"\n"):
                new[name] = data
        if not new:
            return print("Your files match GitHub.")
        if "app.py" in new:
            compile(new["app.py"], "app.py", "exec")
        print("GitHub has different files:", ", ".join(new))
        print("Install them? Type y and press Enter.")
        if sys.stdin.readline().strip().lower() != "y":
            return print("Nothing changed.")
        for name, data in new.items():
            (HERE / (name + ".bak")).write_bytes((HERE / name).read_bytes())
            (HERE / name).write_bytes(data)
        print("Installed. The old files were saved as .bak")
    except Exception as e:
        print("Could not update from GitHub:", e)

def check_updates():
    pull_from_github()
    print("Checking website files...")
    if fingerprint("app.py") != STARTED["app.py"]:
        print("app.py changed: close this window and run start.bat again.")
    if fingerprint("index.html") != STARTED["index.html"]:
        STARTED["index.html"] = fingerprint("index.html")
        updates["site"] = STARTED["index.html"]
        print("Website updated: the open page will reload by itself.")
    else:
        print("No new website files in this folder.")
    print("Checking for the latest versions...")
    devices = detect()["devices"]
    if not devices:
        print("No phone detected. Plug it in and type update again.")
    for d in devices:
        try:
            if d["os"] == "iOS":
                items = [i for i in firmware(d["model"])["items"] if i["signed"]]
                items.sort(key=lambda i: [int(n) for n in i["version"].split(".")], reverse=True)
            else:
                items = sorted(lineage(d["codename"])["items"], key=lambda i: i["date"], reverse=True)
            print(f"{d['model']}: latest available is {items[0]['version'] if items else 'none found'}")
        except Exception as e:
            print(f"{d['model']}: could not check ({e})")
    updates["n"] += 1
    print("Done. The open page will refresh its list.")

def console():
    for line in iter(sys.stdin.readline, ""):
        if line.strip().lower() == "update":
            try:
                check_updates()
            except Exception as e:
                print("Update check failed:", e)
        elif line.strip():
            print("Type update to check for new versions.")

def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=20)

def detect():
    devices, notes = [], []
    adb = shutil.which("adb")
    if not adb:
        notes.append("Android: adb not found. Install Google's SDK Platform-Tools and add it to PATH.")
    else:
        for line in run([adb, "devices"]).stdout.splitlines()[1:]:
            p = line.split()
            if len(p) < 2:
                continue
            if p[1] != "device":
                notes.append(f"Android found but {p[1]}. Unlock it and allow USB debugging.")
                continue
            get = lambda k: run([adb, "-s", p[0], "shell", "getprop", k]).stdout.strip()
            devices.append({"os": "Android", "maker": get("ro.product.manufacturer"),
                            "model": get("ro.product.model"), "codename": get("ro.product.device"), "version": get("ro.build.version.release")})
    try:
        r = run([sys.executable, "-m", "pymobiledevice3", "usbmux", "list"])
        if r.returncode:
            raise RuntimeError
        for d in json.loads(r.stdout):
            devices.append({"os": "iOS", "maker": "Apple", "model": d.get("ProductType"),
                            "version": d.get("ProductVersion")})
    except Exception:
        notes.append("iPhone: detection unavailable. Run 'pip install pymobiledevice3', install Apple Devices from the Microsoft Store, unlock the phone and tap Trust.")
    return {"devices": devices, "notes": notes}

def firmware(model):
    if not re.fullmatch(r"(iPhone|iPad|iPod)\d+,\d+", model):
        raise ValueError("Enter an Apple identifier such as iPhone15,2")
    req = urllib.request.Request(f"https://api.ipsw.me/v4/device/{model}?type=ipsw",
                                 headers={"User-Agent": "OSSwitcher/0.1"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.load(r)
    return {"name": data["name"], "checked": time.strftime("%Y-%m-%d %H:%M"), "items": data["firmwares"]}

def lineage(device):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", device):
        raise ValueError("Enter a device codename such as cheetah")
    req = urllib.request.Request(f"https://download.lineageos.org/api/v2/devices/{device}/builds",
                                 headers={"User-Agent": "OSSwitcher/0.2"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.load(r)
    items = []
    for b in data:
        for f in b["files"]:
            if f["filename"].endswith(".zip"):
                items.append({"version": b["version"], "date": b["date"], "filename": f["filename"],
                              "url": f["url"], "sha256sum": f["sha256"], "filesize": f["size"]})
    return {"checked": time.strftime("%Y-%m-%d %H:%M"), "items": items}

def lineage_url(url):
    u = urlparse(url)
    return u.scheme == "https" and (u.hostname or "").endswith(".lineageos.org")

def apple_url(url):
    u = urlparse(url)
    return u.scheme == "https" and (u.hostname or "").endswith((".apple.com", ".cdn-apple.com"))

def download(job, item, model, first=apple_url, final_ok=apple_url):
    try:
        if not first(item["url"]):
            raise ValueError("Refused: the link is not an official server")
        want = item.get("sha256sum")
        if not want:
            raise ValueError("Refused: no SHA-256 checksum to verify against")
        folder = DOWNLOADS / model.replace(",", "_") / item["version"]
        folder.mkdir(parents=True, exist_ok=True)
        final = folder / Path(urlparse(item["url"]).path).name
        part = final.with_suffix(".part")
        if not final.exists():
            have = part.stat().st_size if part.exists() else 0
            if have < item["filesize"]:
                req = urllib.request.Request(item["url"], headers={"Range": f"bytes={have}-"} if have else {})
                with urllib.request.urlopen(req, timeout=60) as r:
                    if not final_ok(r.geturl()):
                        raise ValueError("Refused: unsafe redirect")
                    if r.status != 206:
                        have = 0
                    with open(part, "ab" if have else "wb") as f:
                        while chunk := r.read(1 << 20):
                            f.write(chunk)
                            have += len(chunk)
                            job["percent"] = int(have * 100 / item["filesize"])
            job["state"] = "Verifying"
        source = final if final.exists() else part
        h = hashlib.sha256()
        with open(source, "rb") as f:
            while chunk := f.read(1 << 20):
                h.update(chunk)
        if h.hexdigest().lower() != want.lower():
            source.unlink()
            raise ValueError("Checksum mismatch, so the file was deleted. Try again.")
        if source == part:
            part.rename(final)
        job.update(state="Verified", percent=100, path=str(final))
    except Exception as e:
        job.update(state="Failed", error=str(e))

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, body, code=200, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/":
            return self.send((HERE / "index.html").read_bytes(), kind="text/html; charset=utf-8")
        if not secrets.compare_digest(q.get("k", "").encode(), KEY.encode()):
            return self.send({"error": "Open the full link shown in the PC window."}, 403)
        local = self.client_address[0] == "127.0.0.1"
        try:
            if u.path == "/api/updates":
                self.send(updates)
            elif u.path == "/api/detect":
                self.send(detect())
            elif u.path == "/api/firmware":
                self.send(firmware(q.get("model", "")))
            elif u.path == "/api/lineage":
                self.send(lineage(q.get("device", "")))
            elif u.path == "/api/lineage_download":
                if not local:
                    return self.send({"error": "Start downloads on the PC."}, 403)
                device, name = q["device"], q["file"]
                item = next(i for i in lineage(device)["items"] if i["filename"] == name)
                if name not in jobs or jobs[name]["state"] in ("Failed", "Verified"):
                    jobs[name] = {"state": "Downloading", "percent": 0}
                    https = lambda x: urlparse(x).scheme == "https"
                    threading.Thread(target=download, args=(jobs[name], item, device, lineage_url, https), daemon=True).start()
                self.send(jobs[name])
            elif u.path == "/api/download":
                if not local:
                    return self.send({"error": "Start downloads on the PC."}, 403)
                model, build = q["model"], q["build"]
                item = next(i for i in firmware(model)["items"] if i["buildid"] == build)
                if not item["signed"]:
                    raise ValueError("Apple no longer signs this version")
                if build not in jobs or jobs[build]["state"] in ("Failed", "Verified"):
                    jobs[build] = {"state": "Downloading", "percent": 0}
                    threading.Thread(target=download, args=(jobs[build], item, model), daemon=True).start()
                self.send(jobs[build])
            elif u.path == "/api/job":
                self.send(jobs.get(q.get("build"), {"state": "None"}))
            else:
                self.send({"error": "Not found"}, 404)
        except Exception as e:
            self.send({"error": str(e) or "Request failed"}, 500)

if __name__ == "__main__":
    phone = "--phone" in sys.argv
    server = ThreadingHTTPServer(("0.0.0.0" if phone else "127.0.0.1", PORT), Handler)
    link = f"http://127.0.0.1:{PORT}/?k={KEY}"
    print("On this PC:", link)
    if phone:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        print(f"On your iPhone (same Wi-Fi): http://{s.getsockname()[0]}:{PORT}/?k={KEY}")
        s.close()
    webbrowser.open(link)
    print("Type update and press Enter to check for new versions.")
    threading.Thread(target=console, daemon=True).start()
    server.serve_forever()
