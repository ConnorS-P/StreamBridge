# SPDX-License-Identifier: GPL-2.0-or-later
"""Manual hardware tests. No service, database, provider account or production IPC."""
import ctypes as C
from ctypes import wintypes as W
from datetime import datetime, timezone
import functools
import http.server
import json
import os
from pathlib import Path
import subprocess
import threading
import time
import uuid

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

ADDON = xbmcaddon.Addon()
ROOT = Path(xbmcvfs.translatePath(ADDON.getAddonInfo("path")))
PROFILE = Path(xbmcvfs.translatePath(ADDON.getAddonInfo("profile")))
OVERRIDE = "externalvideo.override"
ALPHA = "externalvideo.backgroundalpha"
HELPER = ROOT / "bin" / "StreamBridge.Playground.exe"


def log(event, **data):
    PROFILE.mkdir(parents=True, exist_ok=True)
    line = json.dumps({"utc": datetime.now(timezone.utc).isoformat(),
                       "event": event, **data}, default=str)
    xbmc.log("StreamBridge Playground: " + line, xbmc.LOGINFO)
    with (PROFILE / "playground.jsonl").open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def setting(name):
    result = json.loads(xbmc.executeJSONRPC(json.dumps({
        "jsonrpc": "2.0", "id": 1, "method": "Settings.GetSettingValue",
        "params": {"setting": name}})))
    return result.get("result", {}).get("value", result.get("error"))


class Windows:
    def __init__(self):
        self.u = C.WinDLL("user32", use_last_error=True)
        self.callback = C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
        self.enum = self.api("EnumWindows", W.BOOL, self.callback, W.LPARAM)
        self.pid = self.api("GetWindowThreadProcessId", W.DWORD, W.HWND, C.POINTER(W.DWORD))
        self.get_title = self.api("GetWindowTextW", C.c_int, W.HWND, W.LPWSTR, C.c_int)
        self.get_class = self.api("GetClassNameW", C.c_int, W.HWND, W.LPWSTR, C.c_int)
        self.visible = self.api("IsWindowVisible", W.BOOL, W.HWND)
        self.is_window = self.api("IsWindow", W.BOOL, W.HWND)
        self.client = self.api("GetClientRect", W.BOOL, W.HWND, C.POINTER(W.RECT))
        self.screen = self.api("ClientToScreen", W.BOOL, W.HWND, C.POINTER(W.POINT))
        self.pos = self.api("SetWindowPos", W.BOOL, W.HWND, W.HWND,
                            C.c_int, C.c_int, C.c_int, C.c_int, W.UINT)
        self.foreground = self.api("GetForegroundWindow", W.HWND)
        self.post = self.api("PostMessageW", W.BOOL, W.HWND, W.UINT, W.WPARAM, W.LPARAM)

    def api(self, name, result, *args):
        fn = getattr(self.u, name)
        fn.restype, fn.argtypes = result, args
        return fn

    def title(self, hwnd):
        buf = C.create_unicode_buffer(1024)
        self.get_title(hwnd, buf, len(buf))
        return buf.value

    def windows(self):
        result = []
        @self.callback
        def visit(hwnd, _):
            if self.visible(hwnd):
                pid = W.DWORD()
                cls = C.create_unicode_buffer(256)
                self.pid(hwnd, C.byref(pid))
                self.get_class(hwnd, cls, len(cls))
                result.append((hwnd, pid.value, cls.value, self.title(hwnd)))
            return True
        self.enum(visit, 0)
        return result

    def kodi(self):
        for hwnd, pid, cls, title in self.windows():
            if pid == os.getpid() and ("kodi" in cls.lower() or title.lower() == "kodi"):
                return hwnd
        raise RuntimeError("Cannot identify this Kodi instance")

    def rect(self, hwnd):
        r, p = W.RECT(), W.POINT(0, 0)
        if not self.client(hwnd, C.byref(r)) or not self.screen(hwnd, C.byref(p)):
            raise C.WinError(C.get_last_error())
        return p.x, p.y, r.right - r.left, r.bottom - r.top

    def place(self, hwnd, after, kodi):
        if not self.pos(hwnd, after, *self.rect(kodi), 0x0010 | 0x0040):
            raise C.WinError(C.get_last_error())


class MediaHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.path.split("?", 1)[0] not in ("/external.html", "/probe.mp4", "/hdr10.mp4"):
            self.send_error(404)
            return
        super().do_GET()


class External:
    def __init__(self, win, kodi, mode):
        self.win, self.kodi, self.mode = win, kodi, mode
        self.server = self.process = self.stream = self.hwnd = None
        self.token = "SBProbe-" + uuid.uuid4().hex[:12]

    def start(self):
        self.server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(MediaHandler, directory=str(ROOT)))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{self.server.server_port}/external.html?mode={self.mode}&token={self.token}"
        self.stream = (PROFILE / "native-helper.log").open("wb")
        self.process = subprocess.Popen([str(HELPER), url, str(self.kodi)],
                                        stdout=self.stream, stderr=self.stream,
                                        creationflags=subprocess.CREATE_NO_WINDOW)
        log("native_launch", pid=self.process.pid, hwnd=self.kodi, url=url)

    def wait_ready(self, monitor):
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            if monitor.abortRequested():
                raise RuntimeError("Test cancelled")
            if self.process.poll() is not None:
                raise RuntimeError(f"Native helper exited: {self.process.returncode}. See native-helper.log.")
            for hwnd, pid, cls, title in self.win.windows():
                if pid == self.process.pid and cls == "StreamBridgeWebViewHostClass":
                    self.hwnd = hwnd
                    if "ERROR" in title:
                        raise RuntimeError(title)
                    if self.token in title and "PLAYING" in title:
                        log("native_ready", hwnd=hwnd, title=title)
                        return
            monitor.waitForAbort(.25)
        raise RuntimeError("WebView2 not ready. See native-helper.log.")

    def reference(self):
        self.win.place(self.hwnd, -1, self.kodi)  # HWND_TOPMOST, no activation

    def behind(self):
        # Demote first: a topmost HWND otherwise cannot reliably go below Kodi.
        self.win.place(self.hwnd, -2, self.kodi)
        self.win.place(self.hwnd, self.kodi, self.kodi)

    def snapshot(self):
        order = [w[0] for w in self.win.windows()]
        return {"title": self.win.title(self.hwnd), "rect": self.win.rect(self.hwnd),
                "below_kodi": (order.index(self.kodi) < order.index(self.hwnd)
                               if self.kodi in order and self.hwnd in order else None)}

    def close(self):
        try:
            if self.hwnd and self.win.is_window(self.hwnd):
                self.win.post(self.hwnd, 0x0010, 0, 0)
            if self.process and self.process.poll() is None:
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.process.terminate()
                    self.process.wait(timeout=5)
        finally:
            if self.server:
                self.server.shutdown()
                self.server.server_close()
            if self.stream:
                self.stream.close()


def diagnostics():
    try:
        r = subprocess.run([str(HELPER), "--diagnose"], capture_output=True,
                           text=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
        return json.loads(r.stdout) if r.returncode == 0 else {"error": r.stderr}
    except Exception as exc:
        return {"error": str(exc)}


def main():
    dialog, player, monitor = xbmcgui.Dialog(), xbmc.Player(), xbmc.Monitor()
    if player.isPlaying():
        dialog.ok("Playground", "Stop current playback first.")
        return
    if os.name != "nt" or not HELPER.is_file():
        dialog.ok("Playground", "Install the packaged Windows x64 playground ZIP from CI.")
        return
    mode = dialog.select("StreamBridge Playground", ["Original Kodi-only override",
                         "Native WebView2 — SDR", "Native WebView2 — 4K HDR10",
                         "Display / decoder diagnostics", "In-process D3D — SDR", "In-process D3D — HDR PQ"])
    if mode < 0:
        return
    if mode == 3:
        report = diagnostics()
        log("diagnostics", report=report)
        dialog.textviewer("Display diagnostics", json.dumps(report, indent=2))
        return
    requested = dialog.select("Requested presentation mode", ["Borderless fullscreen",
                              "Exclusive fullscreen (control)", "Windowed"])
    if requested < 0:
        return
    alpha = os.environ.get("KODI_EXTERNAL_VIDEO_ALPHA") == "1"
    fake = setting("videoscreen.fakefullscreen")
    if requested == 1 and (alpha or fake is True):
        dialog.ok("Exclusive control", "Launch without the alpha variable and disable Use fullscreen window.")
        return
    if mode in (2, 5) and not dialog.yesno("HDR10", "Enable Windows HDR on the test display. Check the TV's HDR indicator. Continue?"):
        return
    win = Windows()
    external = None
    started = False
    window = xbmcgui.Window(12005)
    clip = str(ROOT / "probe.mp4")
    try:
        PROFILE.mkdir(parents=True, exist_ok=True)
        kodi = win.kodi()
        log("start", requested=["borderless", "exclusive-control", "windowed"][requested],
            alpha_startup=alpha, fakefullscreen=fake, screenmode=setting("videoscreen.screenmode"),
            source=["original", "sdr", "hdr", "diagnostics", "in-process-sdr", "in-process-hdr"][mode], display=diagnostics(),
            actual_mode="not independently verified", kodi_rect=win.rect(kodi))
        window.clearProperty(OVERRIDE)
        window.clearProperty(ALPHA)
        window.clearProperty("externalvideo.probe")
        window.clearProperty("externalvideo.probestatus")
        if mode in (1, 2):
            external = External(win, kodi, ["original", "sdr", "hdr"][mode])
            external.start()
            external.wait_ready(monitor)
            external.reference()
            log("reference", external=external.snapshot())
            if monitor.waitForAbort(8):
                return
            external.behind()
        player.play(clip)
        started = True
        deadline = time.monotonic() + 20
        while not (player.isPlayingVideo() and xbmcgui.getCurrentWindowId() == 12005):
            if monitor.waitForAbort(.2):
                return
            if time.monotonic() > deadline:
                raise RuntimeError("Kodi fullscreen video window did not open")
        phases = [(False, "255", "1 / Stock video"), (True, "0", "2 / Alpha 0"),
                  (True, "128", "3 / Alpha 128"), (True, "255", "4 / Alpha 255"),
                  (False, "255", "5 / Restored video")]
        if mode in (4, 5):
            phases = [(False, "255", "1 / Stock video"),
                      (True, "0", "2 / In-process pattern"),
                      (True, "128", "3 / In-process pattern + OSD"),
                      (True, "255", "4 / In-process pattern"),
                      (False, "255", "5 / Restored video")]
            window.setProperty("externalvideo.probe", "hdr" if mode == 5 else "sdr")
        for enabled, value, label in phases:
            if external:
                external.behind()
            window.setProperty(ALPHA, value)
            window.setProperty(OVERRIDE, "true" if enabled else "false")
            dialog.notification("Playground", label, xbmcgui.NOTIFICATION_INFO, 3000, False)
            t = time.monotonic()
            for point in ("start", "end"):
                log("phase", label=label, point=point, kodi_time=player.getTime(),
                    kodi_foreground=win.foreground() == kodi,
                    probe_status=window.getProperty("externalvideo.probestatus"),
                    external=external.snapshot() if external else None)
                if point == "start":
                    while time.monotonic() - t < 12:
                        if monitor.waitForAbort(.25) or not player.isPlayingVideo():
                            return
                        if xbmcgui.getCurrentWindowId() != 12005:
                            # Do not keep an external window above unrelated Kodi windows.
                            return
            if monitor.abortRequested():
                return
        log("completed", display=diagnostics())
    except Exception as exc:
        log("error", message=str(exc))
        dialog.ok("Playground", str(exc))
    finally:
        window.clearProperty(OVERRIDE)
        window.clearProperty(ALPHA)
        window.clearProperty("externalvideo.probe")
        window.clearProperty("externalvideo.probestatus")
        if started and player.isPlayingVideo():
            try:
                if os.path.normcase(player.getPlayingFile()) == os.path.normcase(clip):
                    player.stop()
            except Exception:
                pass
        if external:
            external.close()
        log("cleanup")


if __name__ == "__main__":
    main()
