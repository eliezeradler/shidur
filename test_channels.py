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

X14_URL = "https://prod-fastly-p.video.pscp.tv/b/Transcoding/v1/hls/2nQkaZgYqbXYXA/transcode/pdxa/periscope-replays-public/eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCIsInZlcnNpb24iOiIyIn0.eyJFbmNvZGVyU2V0dGluZyI6ImVuY29kZXJfc2V0dGluZ183MjBwMzBfMTAiLCJIZWlnaHQiOjcyMCwiS2JwcyI6Mjc1MCwiV2lkdGgiOjEyODB9.ldktM4fCFRfkP4ZEBfZPKtlAUNAcTPkoz994YJAzWpE/dynamic_playlist.m3u8?type=live"
K12_URL = os.environ.get("K12_URL", "").strip()

os.makedirs("shots", exist_ok=True)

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
    }
  </script>
</body>
</html>
"""


def rewrite_m3u8(text, base_url):
    def wrap(uri):
        full = urllib.parse.urljoin(base_url, uri)
        return "/proxy?url=" + urllib.parse.quote(full, safe="")

    out = []
    for line in text.splitlines():
        s = line.strip()
        if not s:
            out.append(line)
        elif s.startswith("#"):
            out.append(re.sub(r'URI="([^"]+)"', lambda m: f'URI="{wrap(m.group(1))}"', line))
        else:
            out.append(wrap(s))
    return "\n".join(out) + "\n"


def make_handler(referer):
    parsed_ref = urllib.parse.urlparse(referer)
    origin = f"{parsed_ref.scheme}://{parsed_ref.netloc}"

    class ProxyHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
                return

            if parsed.path == "/player.html":
                data = PLAYER_HTML.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            if parsed.path == "/proxy":
                qs = urllib.parse.parse_qs(parsed.query)
                target = qs.get("url", [""])[0]
                if not target.startswith(("http://", "https://")):
                    self.send_response(400)
                    self.end_headers()
                    return

                req = urllib.request.Request(
                    target,
                    headers={
                        "User-Agent": UA,
                        "Referer": referer,
                        "Origin": origin,
                    },
                )
                try:
                    with urllib.request.urlopen(req, timeout=15) as resp:
                        raw = resp.read()
                        ct = resp.headers.get("Content-Type", "application/octet-stream")
                        is_m3u8 = (
                            "mpegurl" in ct.lower()
                            or urllib.parse.urlparse(target).path.lower().endswith(".m3u8")
                        )
                        if is_m3u8:
                            rewritten = rewrite_m3u8(raw.decode("utf-8", errors="replace"), target)
                            raw = rewritten.encode("utf-8")
                            ct = "application/vnd.apple.mpegurl"

                        self.send_response(200)
                        self.send_header("Content-Type", ct)
                        self.send_header("Access-Control-Allow-Origin", "*")
                        self.send_header("Cache-Control", "no-cache")
                        self.send_header("Content-Length", str(len(raw)))
                        self.end_headers()
                        self.wfile.write(raw)
                except urllib.error.HTTPError as e:
                    print(f"  [PROXY] HTTP {e.code} for {urllib.parse.urlparse(target).path[-50:]}")
                    self.send_response(e.code)
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.end_headers()
                except Exception as e:
                    print(f"  [PROXY] ERROR: {type(e).__name__}: {e}")
                    self.send_response(502)
                    self.end_headers()
                return

            self.send_response(404)
            self.end_headers()

    return ProxyHandler


def check_k12_secret_meta():
    print("=== K12_URL Secret Sanity Check ===")
    if not K12_URL:
        print("  K12_URL is empty.")
        return
    u = urllib.parse.unquote(K12_URL)
    if "hdntl=" in u:
        print("  Token type: hdntl (24h)")
    elif "hdnea=" in u:
        print("  Token type: hdnea (15m!)")
    else:
        print("  Token type: unknown")
    m = re.search(r"exp=(\d{10})", u)
    if m:
        exp_ts = int(m.group(1))
        diff = int(exp_ts - time.time())
        print(f"  Expires in: {diff}s (expired={diff <= 0})")
    path = urllib.parse.urlparse(K12_URL).path
    print("  Manifest filename:", os.path.basename(path))


def main():
    check_k12_secret_meta()

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), make_handler("https://x.com/"))
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    try:
        proxied_src = f"http://127.0.0.1:{port}/proxy?url=" + urllib.parse.quote(X14_URL, safe="")
        player_url = f"http://127.0.0.1:{port}/player.html?src=" + urllib.parse.quote(proxied_src, safe="")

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
            context = browser.new_context(viewport={"width": 1280, "height": 720}, locale="he-IL")
            page = context.new_page()

            bad_statuses = []
            page.on("response", lambda r: bad_statuses.append(r.status) if r.status >= 400 else None)

            print("\n=== Testing 14_x_live via local proxy ===")
            page.goto(player_url, wait_until="domcontentloaded", timeout=20000)
            time.sleep(12)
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
            page.screenshot(path="shots/hls_14_x_proxy.png")
            print("  t=12s:", s1)
            print("  t=17s:", s2)
            if bad_statuses:
                print("  HTTP >=400 statuses:", bad_statuses[:10])
            page.close()
            browser.close()
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
