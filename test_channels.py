import functools
import http.server
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from playwright.sync_api import sync_playwright

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
ENTITLEMENT_URL = "https://mass.mako.co.il/ClicksStatistics/entitlementsServicesV2.jsp?et=egt"
K12_URL = os.environ.get("K12_URL", "").strip()

DIRECT_CHANNELS = {
    "12_keshet": {
        "url": K12_URL,
        "referer": "https://www.mako.co.il/",
        "hide_url": True,
    },
    "99_knesset": {
        "url": "https://kneset.gostreaming.tv/p2-kneset/_definst_/myStream/playlist.m3u8",
        "referer": "https://watch.knesset.tv/",
        "hide_url": False,
    },
    "14_x_live": {
        "url": "https://prod-fastly-p.video.pscp.tv/b/Transcoding/v1/hls/2nQkaZgYqbXYXA/transcode/pdxa/periscope-replays-public/eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCIsInZlcnNpb24iOiIyIn0.eyJFbmNvZGVyU2V0dGluZyI6ImVuY29kZXJfc2V0dGluZ183MjBwMzBfMTAiLCJIZWlnaHQiOjcyMCwiS2JwcyI6Mjc1MCwiV2lkdGgiOjEyODB9.ldktM4fCFRfkP4ZEBfZPKtlAUNAcTPkoz994YJAzWpE/dynamic_playlist.m3u8?type=live",
        "referer": "https://x.com/",
        "hide_url": False,
    },
}

YOUTUBE_URL = "https://www.youtube.com/watch?v=zVKkxlreWO0"

YT_BLOCK_KEYWORDS = [
    "sign in to confirm", "not a bot", "not available in your country",
    "this video is unavailable", "before you continue", "אשר שאינך רובוט",
    "אינו זמין בארצך", "היכנס לחשבון",
]

PLAYER_HTML = """<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <style>
    html, body { margin: 0; padding: 0; width: 100%; height: 100%; background: #000; overflow: hidden; }
    video { width: 100vw; height: 100vh; object-fit: contain; background: #000; }
  </style>
  <script src="https://cdn.jsdelivr.net/npm/hls.js@latest"></script>
</head>
<body>
  <video id="v" autoplay muted playsinline></video>
  <script>
    const src = new URLSearchParams(window.location.search).get('src');
    const video = document.getElementById('v');
    window._hlsStatus = { state: 'init', error: null, fatal: false, code: null };
    if (window.Hls && Hls.isSupported() && src) {
      const hls = new Hls({ enableWorker: true });
      hls.loadSource(src);
      hls.attachMedia(video);
      hls.on(Hls.Events.MANIFEST_PARSED, () => {
        window._hlsStatus.state = 'manifest_parsed';
        video.play().catch(e => { window._hlsStatus.error = 'play: ' + e.message; });
      });
      hls.on(Hls.Events.ERROR, (ev, data) => {
        window._hlsStatus.error = data.type + ' / ' + data.details;
        window._hlsStatus.fatal = Boolean(data.fatal);
        window._hlsStatus.code = data.response ? data.response.code : null;
      });
    } else if (video.canPlayType('application/vnd.apple.mpegurl') && src) {
      video.src = src;
      window._hlsStatus.state = 'native';
      video.play().catch(e => { window._hlsStatus.error = 'play: ' + e.message; });
    } else {
      window._hlsStatus.state = 'unsupported_or_no_src';
    }
  </script>
</body>
</html>
"""

os.makedirs("shots", exist_ok=True)
os.makedirs("player_web", exist_ok=True)
with open("player_web/player.html", "w", encoding="utf-8") as f:
    f.write(PLAYER_HTML)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def start_local_server():
    handler = functools.partial(QuietHandler, directory="player_web")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, port


def redact(text):
    if K12_URL:
        text = text.replace(K12_URL, "[K12_URL_REDACTED]")
    text = re.sub(r"(hdntl|hdnea)(?:=|%3d)[^/\s\"'&]+", r"\1=[REDACTED]", text, flags=re.I)
    text = re.sub(
        r"(hmac|_uid|_did|dxu|user_id|visit_id|ppid|dxseg|cust_params)(?:=|%3d)[^&\s\"']+",
        r"\1=[REDACTED]",
        text,
        flags=re.I,
    )
    return text


def check_entitlement(label, referer=None):
    print(f"\n=== {label} ===")
    headers = {"User-Agent": UA}
    if referer:
        headers["Referer"] = referer
        headers["Origin"] = referer.rstrip("/")
    req = urllib.request.Request(ENTITLEMENT_URL, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read(600).decode("utf-8", errors="replace")
            low = raw.lower()
            is_block = any(k in low for k in ("radware", "captcha", "anomaly detected", "<html", "access denied"))
            print(f"  HTTP: {resp.status} | CT: {resp.headers.get('Content-Type')} | Length(<=600): {len(raw)}")
            print(f"  CORS (ACAO): {resp.headers.get('Access-Control-Allow-Origin')}")
            print(f"  Looks like block/HTML page: {is_block}")
            print(f"  Plain token-like response: {not is_block and len(raw.strip()) > 10}")
    except urllib.error.HTTPError as e:
        print(f"  HTTPError: {e.code}")
    except Exception as e:
        print(f"  ERROR: {e}")


def check_m3u8_direct(url, referer=None, hide_url=False):
    headers = {"User-Agent": UA}
    if referer:
        headers["Referer"] = referer
        parsed = urllib.parse.urlparse(referer)
        headers["Origin"] = f"{parsed.scheme}://{parsed.netloc}"

    mode = f"with referer ({referer})" if referer else "no referer"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read(350).decode("utf-8", errors="replace").replace("\n", " | ")
            preview = redact(raw) if hide_url else raw
            print(
                f"  [HTTP {mode}] {resp.status} | CT: {resp.headers.get('Content-Type')} "
                f"| CORS: {resp.headers.get('Access-Control-Allow-Origin')}"
            )
            print(f"    Preview: {preview[:260]}")
    except urllib.error.HTTPError as e:
        cors = e.headers.get("Access-Control-Allow-Origin") if e.headers else None
        print(f"  [HTTP {mode}] HTTPError {e.code} | CORS: {cors}")
    except Exception as e:
        msg = redact(str(e)) if hide_url else str(e)
        print(f"  [HTTP {mode}] ERROR: {msg}")


def verify_hls_playback(context, port, name, url, hide_url=False):
    print(f"  [hls.js test] {name}")
    player_url = f"http://127.0.0.1:{port}/player.html?src={urllib.parse.quote(url, safe='')}"
    page = context.new_page()
    console_errors = []
    bad_statuses = []

    def on_console(msg):
        if msg.type == "error":
            txt = msg.text[:160]
            console_errors.append(redact(txt) if hide_url else txt)

    def on_response(resp):
        try:
            if resp.status >= 400 and "127.0.0.1" not in resp.url:
                bad_statuses.append(resp.status)
        except Exception:
            pass

    page.on("console", on_console)
    page.on("response", on_response)
    try:
        page.goto(player_url, wait_until="domcontentloaded", timeout=20000)
        time.sleep(10)
        js = """() => {
            const v = document.getElementById('v');
            return {
                hls: window._hlsStatus,
                readyState: v.readyState,
                paused: v.paused,
                w: v.videoWidth,
                h: v.videoHeight,
                t: Number((v.currentTime || 0).toFixed(1)),
                err: v.error ? v.error.code : null
            };
        }"""
        s1 = page.evaluate(js)
        time.sleep(5)
        s2 = page.evaluate(js)
        page.screenshot(path=f"shots/hls_{name}.png")
        print(f"    t=10s: {s1}")
        print(f"    t=15s: {s2}")
        if bad_statuses:
            print(f"    HTTP >=400 statuses: {bad_statuses[:10]}")
        if console_errors:
            print(f"    Console errors: {console_errors[:3]}")
    except Exception as e:
        msg = redact(str(e)) if hide_url else str(e)
        print(f"    hls.js ERROR: {msg}")
    finally:
        page.close()


def check_youtube_live(context, url):
    print("\n=== Testing 14_youtube ===")
    page = context.new_page()
    try:
        resp = page.goto(url, wait_until="domcontentloaded", timeout=30000)
        print("  HTTP:", resp.status if resp else "no-resp")
        time.sleep(10)
        print("  Title:", page.title())

        try:
            body_text = page.locator("body").inner_text(timeout=5000).lower()
        except Exception:
            body_text = ""

        hits = [k for k in YT_BLOCK_KEYWORDS if k in body_text]
        print("  Block keywords:", hits)

        js = """() => [...document.querySelectorAll('video')].map(v => ({
            readyState: v.readyState,
            paused: v.paused,
            w: v.videoWidth,
            h: v.videoHeight,
            t: Number((v.currentTime || 0).toFixed(1)),
            err: v.error ? v.error.code : null
        }))"""

        v1 = page.evaluate(js)
        if not any(v["readyState"] >= 2 and not v["paused"] and v["w"] > 0 for v in v1):
            for sel in [".ytp-large-play-button", "button.ytp-play-button", "video"]:
                loc = page.locator(sel).first
                try:
                    if loc.count() > 0 and loc.is_visible():
                        loc.click(force=True, timeout=2000)
                        print(f"  Clicked {sel}")
                        break
                except Exception:
                    pass
            time.sleep(8)
            v1 = page.evaluate(js)

        time.sleep(5)
        v2 = page.evaluate(js)
        page.screenshot(path="shots/14_youtube.png")
        print(f"  Videos (check 1): {v1}")
        print(f"  Videos (check 2): {v2}")
    except Exception as e:
        print(f"  YouTube ERROR: {e}")
        try:
            page.screenshot(path="shots/14_youtube_err.png")
        except Exception:
            pass
    finally:
        page.close()


def main():
    check_entitlement("Mako entitlements (no referer)")
    check_entitlement("Mako entitlements (with mako referer)", referer="https://www.mako.co.il/")

    server, port = start_local_server()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                channel="chrome",
                headless=False,
                args=[
                    "--no-sandbox",
                    "--disable-gpu",
                    "--disable-dev-shm-usage",
                    "--autoplay-policy=no-user-gesture-required",
                    "--mute-audio",
                    "--window-size=1280,720",
                ],
            )
            context = browser.new_context(
                viewport={"width": 1280, "height": 720},
                locale="he-IL",
            )

            for name, cfg in DIRECT_CHANNELS.items():
                url = cfg["url"]
                if not url:
                    print(f"\n=== Skipping {name} (K12_URL secret not set) ===")
                    continue
                print(f"\n=== Direct M3U8 Check: {name} ===")
                check_m3u8_direct(url, referer=None, hide_url=cfg["hide_url"])
                check_m3u8_direct(url, referer=cfg["referer"], hide_url=cfg["hide_url"])
                verify_hls_playback(context, port, name, url, hide_url=cfg["hide_url"])

            check_youtube_live(context, YOUTUBE_URL)
            browser.close()
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
