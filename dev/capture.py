#!/usr/bin/env python3
"""Takes the images of the module page with a headless Edge or Chrome. Standard library only.

It talks to the browser through the DevTools protocol, so nothing has to be installed.
Development helper, not part of the module. Run it against a database that holds made-up data
only (see seed_demo_data.py):

    python dev/capture.py scan   --url http://localhost:8069 --db demo17
    python dev/capture.py shots  --url http://localhost:8069 --db demo17 --out OUT_DIR
    python dev/capture.py assets --out edition_readiness_report/static/description

"scan" runs one scan through the web interface's own RPC calls. "shots" writes the screenshots.
"assets" renders the icon and the cover from dev/assets/.
"""

import argparse
import base64
import hashlib
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
BROWSERS = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/microsoft-edge",
)
PORT = 9333


class WebSocket:
    """The little of RFC 6455 that the DevTools protocol needs."""

    def __init__(self, url):
        parts = urllib.parse.urlparse(url)
        self.sock = socket.create_connection((parts.hostname, parts.port), timeout=60)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall(
            (
                "GET %s HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n"
                % (parts.path, parts.hostname, parts.port, key)
            ).encode()
        )
        reply = b""
        while b"\r\n\r\n" not in reply:
            reply += self.sock.recv(1)
        if b" 101 " not in reply.split(b"\r\n")[0]:
            raise RuntimeError("websocket refused: %r" % reply[:200])
        accept = base64.b64encode(
            hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
        )
        if accept not in reply:
            raise RuntimeError("bad websocket handshake")

    def send(self, text):
        data = text.encode()
        head = b"\x81"
        size = len(data)
        if size < 126:
            head += bytes([0x80 | size])
        elif size < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", size)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", size)
        mask = os.urandom(4)
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _read(self, count):
        buffer = b""
        while len(buffer) < count:
            chunk = self.sock.recv(count - len(buffer))
            if not chunk:
                raise RuntimeError("websocket closed")
            buffer += chunk
        return buffer

    def receive(self):
        message = b""
        while True:
            first, second = self._read(2)
            size = second & 0x7F
            if size == 126:
                size = struct.unpack(">H", self._read(2))[0]
            elif size == 127:
                size = struct.unpack(">Q", self._read(8))[0]
            payload = self._read(size)
            opcode = first & 0x0F
            if opcode == 8:
                raise RuntimeError("websocket closed by the browser")
            if opcode in (1, 0):
                message += payload
                if first & 0x80:
                    return message.decode()


class Browser:
    def __init__(self, width=1280, height=800):
        path = next((p for p in BROWSERS if os.path.exists(p)), None) or shutil.which("chromium")
        if not path:
            raise SystemExit("No Edge, Chrome or Chromium found.")
        self.profile = tempfile.mkdtemp(prefix="readiness-capture-")
        self.process = subprocess.Popen(
            [
                path,
                "--headless=new",
                "--remote-debugging-port=%d" % PORT,
                "--user-data-dir=" + self.profile,
                "--no-first-run",
                "--disable-gpu",
                "--hide-scrollbars",
                "--force-device-scale-factor=1",
                "--window-size=%d,%d" % (width, height),
                "about:blank",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        deadline = time.time() + 30
        while True:
            try:
                with urllib.request.urlopen("http://127.0.0.1:%d/json" % PORT, timeout=2) as reply:
                    targets = [t for t in json.load(reply) if t.get("type") == "page"]
                if targets:
                    break
            except OSError:
                pass
            if time.time() > deadline:
                raise SystemExit("The browser did not start.")
            time.sleep(0.3)
        self.socket = WebSocket(targets[0]["webSocketDebuggerUrl"])
        self.counter = 0
        self.call("Page.enable")
        self.size(width, height)

    def call(self, method, **params):
        self.counter += 1
        number = self.counter
        self.socket.send(json.dumps({"id": number, "method": method, "params": params}))
        while True:
            message = json.loads(self.socket.receive())
            if message.get("id") == number:
                if "error" in message:
                    raise RuntimeError("%s: %s" % (method, message["error"]))
                return message.get("result", {})

    def size(self, width, height, scale=1):
        self.call(
            "Emulation.setDeviceMetricsOverride",
            width=width,
            height=height,
            deviceScaleFactor=scale,
            mobile=False,
        )

    def evaluate(self, expression):
        result = self.call(
            "Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True
        )
        if "exceptionDetails" in result:
            raise RuntimeError(json.dumps(result["exceptionDetails"])[:500])
        return result["result"].get("value")

    def go(self, url, wait_for="document.readyState === 'complete'", seconds=40):
        self.call("Page.navigate", url=url)
        self.wait(wait_for, seconds)

    def wait(self, condition, seconds=40):
        deadline = time.time() + seconds
        while time.time() < deadline:
            try:
                if self.evaluate("Boolean(%s)" % condition):
                    time.sleep(0.6)
                    return
            except RuntimeError:
                pass
            time.sleep(0.3)
        raise SystemExit("Timed out waiting for: %s" % condition)

    def shot(self, path, clip=None, transparent=False):
        if transparent:
            self.call(
                "Emulation.setDefaultBackgroundColorOverride",
                color={"r": 0, "g": 0, "b": 0, "a": 0},
            )
        params = {"format": "png"}
        if clip:
            params["clip"] = dict(clip, scale=1)
        data = self.call("Page.captureScreenshot", **params)["data"]
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(base64.b64decode(data))
        if transparent:
            self.call("Emulation.setDefaultBackgroundColorOverride")
        print("wrote", path)

    def close(self):
        try:
            self.process.terminate()
            self.process.wait(timeout=10)
        except Exception:
            self.process.kill()
        shutil.rmtree(self.profile, ignore_errors=True)


def rpc(browser, url, path, params):
    """A JSON-RPC call made by the page itself, so that it carries the session cookie."""
    script = (
        "fetch(%s, {method: 'POST', headers: {'Content-Type': 'application/json'}, "
        "body: JSON.stringify({jsonrpc: '2.0', method: 'call', params: %s})}).then(r => r.json())"
    ) % (json.dumps(url + path), json.dumps(params))
    reply = browser.evaluate(script)
    if reply.get("error"):
        raise SystemExit("RPC error: %s" % json.dumps(reply["error"])[:800])
    return reply["result"]


def login(browser, url, db, user, password):
    browser.go(url + "/web/login")
    rpc(browser, url, "/web/session/authenticate", {"db": db, "login": user, "password": password})


def call_kw(browser, url, model, method, args, kwargs=None):
    return rpc(
        browser,
        url,
        "/web/dataset/call_kw/%s/%s" % (model, method),
        {"model": model, "method": method, "args": args, "kwargs": kwargs or {}},
    )


def command_scan(args):
    browser = Browser()
    try:
        login(browser, args.url, args.db, args.user, args.password)
        run = call_kw(browser, args.url, "edition.readiness.run", "create", [{}])
        call_kw(browser, args.url, "edition.readiness.run", "action_run_scan", [[run]])
        row = call_kw(
            browser,
            args.url,
            "edition.readiness.run",
            "read",
            [
                [run],
                ["name", "state", "edition", "enterprise_applications_with_data", "effort_display"],
            ],
        )[0]
        print(json.dumps(row))
    finally:
        browser.close()


def command_shots(args):
    out = args.out
    browser = Browser(1280, 800)
    try:
        login(browser, args.url, args.db, args.user, args.password)
        # Odoo 16 and 17 both open an action by its external identifier.
        action = "edition_readiness_report.action_edition_readiness_run"
        runs = call_kw(
            browser,
            args.url,
            "edition.readiness.run",
            "search_read",
            [[["state", "=", "done"]], ["id", "html_attachment_id", "edition"]],
            {"order": "run_date desc, id desc"},
        )
        if not runs:
            raise SystemExit("No finished scan: run the scan first.")
        latest = next((r for r in runs if r["edition"] == "enterprise"), runs[0])

        browser.size(1280, 400)
        browser.go(
            args.url + "/web#action=" + action, "document.querySelector('.o_list_view .o_data_row')"
        )
        browser.shot(os.path.join(out, "scan_history_screenshot.png"))

        browser.size(1280, 860)
        browser.go(
            "%s/web#id=%d&model=edition.readiness.run&view_type=form" % (args.url, latest["id"]),
            "document.querySelector('.o_form_view .o_form_sheet')",
        )
        browser.shot(os.path.join(out, "scan_form_screenshot.png"))

        # Odoo serves an HTML attachment with a policy that drops its styles, so the report is
        # taken as a download, as a user gets it, and opened from the disk.
        html = browser.evaluate(
            "fetch('/web/content/%d?download=true').then(r => r.text())"
            % latest["html_attachment_id"][0]
        )
        report = os.path.join(tempfile.mkdtemp(prefix="readiness-report-"), "report.html")
        with open(report, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(html)
        browser.size(1200, 1090)
        browser.go("file:///" + report.replace("\\", "/"), "document.querySelector('main')")
        browser.shot(os.path.join(out, "report_glance_screenshot.png"))
        shutil.rmtree(os.path.dirname(report), ignore_errors=True)
    finally:
        browser.close()


def command_assets(args):
    browser = Browser(256, 256)
    try:
        browser.size(256, 256)
        browser.go("file:///" + os.path.join(HERE, "assets", "icon.html").replace("\\", "/"))
        browser.shot(os.path.join(args.out, "icon.png"), transparent=True)
        browser.size(1120, 560)
        browser.go("file:///" + os.path.join(HERE, "assets", "cover.html").replace("\\", "/"))
        browser.shot(os.path.join(args.out, "cover.png"))
    finally:
        browser.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("scan", "shots"):
        sub = commands.add_parser(name)
        sub.add_argument("--url", default="http://localhost:8069")
        sub.add_argument("--db", required=True)
        sub.add_argument("--user", default="admin")
        sub.add_argument("--password", default="admin")
        if name == "shots":
            sub.add_argument("--out", required=True)
    assets = commands.add_parser("assets")
    assets.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    {"scan": command_scan, "shots": command_shots, "assets": command_assets}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
