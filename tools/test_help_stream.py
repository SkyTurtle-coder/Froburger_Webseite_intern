"""Real Chromium playback checks using local HLS assets; no production requests."""
import functools
import http.server
import os
from pathlib import Path
import sys
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django
django.setup()
from django.template.loader import render_to_string
from django.test import override_settings
from playwright.sync_api import sync_playwright


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                      ".m3u8": "application/vnd.apple.mpegurl", ".ts": "video/mp2t"}

    def copyfile(self, source, outputfile):
        try:
            super().copyfile(source, outputfile)
        except (ConnectionResetError, BrokenPipeError):
            pass  # Browser stopped buffering or closed the page.

    def log_message(self, *args):
        pass


with override_settings(DEBUG=True):
    html = render_to_string("registration/help.html", {"link_valid_hours": 2, "session_hours": 8, "administrators": []})
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=str(ROOT)))
threading.Thread(target=server.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{server.server_port}/accounts/hilfe/"
try:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for scenario in ("native", "hls-js", "fallback"):
            fallback = scenario == "fallback"
            page = browser.new_page(viewport={"width": 390, "height": 844})
            media = []
            page.on("request", lambda request: media.append(request.url) if "/media/" in request.url else None)
            page.route("**/accounts/hilfe/", lambda route: route.fulfill(body=html, content_type="text/html"))
            if fallback:
                page.route("**/*.m3u8", lambda route: route.fulfill(status=404))
            page.goto(url)
            page.evaluate("""() => {
                window.Hls = new Proxy(window.Hls, {construct(target, args) {
                    window.testHls = new target(...args); return window.testHls;
                }});
            }""")
            if scenario != "native":
                page.locator(".help-video video").evaluate("""v => {
                    const original = v.canPlayType.bind(v);
                    v.canPlayType = type => type.includes('mpegurl') ? '' : original(type);
                }""")
            assert not media, media
            page.locator(".help-video summary").click()
            assert not media, media
            page.locator(".help-video__play").click()
            page.wait_for_function("document.querySelector('.help-video video').currentTime > 1", timeout=45000)
            if fallback:
                assert page.locator(".help-video video").evaluate("v => v.currentSrc.endsWith('/fallback.mp4')")
                print("MP4 fallback plays after HLS request failure.", flush=True)
            elif scenario == "hls-js":
                assert page.evaluate("window.testHls.levels.length") == 3
                page.evaluate("window.testHls.autoLevelCapping = -1; window.testHls.currentLevel = 2")
                page.wait_for_function("window.testHls.currentLevel === 2 && document.querySelector('.help-video video').videoHeight === 1080", timeout=30000)
                page.evaluate("window.testHls.currentLevel = -1")
                page.locator(".help-video summary").click()
                page.wait_for_function("document.querySelector('.help-video video').paused")
                page.locator(".help-video summary").click()
                page.locator(".help-video video").evaluate("v => v.play()")
                page.wait_for_function("!document.querySelector('.help-video video').paused")
                print("Three levels playable; 1080p switch, auto mode, collapse/pause and resume passed.", flush=True)
            else:
                assert page.locator(".help-video video").evaluate("v => v.currentSrc.endsWith('/master.m3u8')")
                print("Native HLS playback passed.", flush=True)
            assert page.locator(".help-video__error").is_hidden()
            page.close()
        browser.close()
finally:
    server.shutdown()
