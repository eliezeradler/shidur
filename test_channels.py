import os
import time
import urllib.error
import urllib.request
from playwright.sync_api import sync_playwright

M3U8_URL = "https://kneset.gostreaming.tv/p2-kneset/_definst_/myStream/playlist.m3u8"
WATCH_URL = f"https://watch.knesset.tv/?src={M3U8_URL}"

os.makedirs("shots", exist_ok=True)


def check_m3u8(label, headers):
    print(f"\n=== M3U8 Direct Check: {label} ===")
    req = urllib.request.Request(M3U8_URL, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = resp.read(500).decode("utf-8", errors="replace")
            print("HTTP:", resp.status)
            print("Content-Type:", resp.headers.get("Content-Type"))
            print("CORS (ACAO):", resp.headers.get("Access-Control-Allow-Origin"))
            print("Body preview:\n" + body)
    except urllib.error.HTTPError as e:
        body = e.read(200).decode("utf-8", errors="replace")
        print("HTTPError:", e.code)
        print("CORS (ACAO):", e.headers.get("Access-Control-Allow-Origin") if e.headers else None)
        print("Body preview:", body)
    except Exception as e:
        print("ERROR:", e)


def inspect_videos(page):
    found = []
    for frame in page.frames:
        try:
            vids = frame.evaluate("""() => {
                return [...document.querySelectorAll('video')].map(v => ({
                    readyState: v.readyState,
                    paused: v.paused,
                    w: v.videoWidth,
                    h: v.videoHeight,
                    t: Number((v.currentTime || 0).toFixed(1)),
                    err: v.error ? v.error.code : null,
                    src: (v.currentSrc || '').slice(0, 80)
                }));
            }""")
            if vids:
                found.append((frame.url[:80], vids))
        except Exception:
            pass
    return found


def is_playing(videos_info):
    for _, vids in videos_info:
        for v in vids:
            if v["readyState"] >= 2 and not v["paused"] and v["w"] > 0:
                return True
    return False


def click_play_if_found(page):
    selectors = [
        "button[aria-label*='play' i]",
        "button[aria-label*='נגן']",
        ".vjs-big-play-button",
        ".play-button",
        ".playBtn",
        "[class*='play' i][role='button']",
        "video",
    ]
    for frame in page.frames:
        for sel in selectors:
            try:
                loc = frame.locator(sel).first
                if loc.count() > 0 and loc.is_visible():
                    loc.click(force=True, timeout=2000)
                    print(f"Clicked '{sel}' in frame: {frame.url[:80]}")
                    return True
            except Exception:
                pass
    return False


def main():
    ua = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
    check_m3u8("no referer", {"User-Agent": ua})
    check_m3u8(
        "with watch.knesset.tv referer",
        {
            "User-Agent": ua,
            "Referer": "https://watch.knesset.tv/",
            "Origin": "https://watch.knesset.tv",
        },
    )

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
        page = context.new_page()

        try:
            print("\n=== Testing watch.knesset.tv directly ===")
            resp = page.goto(WATCH_URL, wait_until="domcontentloaded", timeout=30000)
            print("HTTP:", resp.status if resp else "no-resp")
            time.sleep(10)

            print("Title:", page.title())
            print("Frames:", [f.url[:100] for f in page.frames])
            v0 = inspect_videos(page)
            print("Videos (t=10s):", v0)
            page.screenshot(path="shots/watch_t10.png")

            if not is_playing(v0):
                clicked = click_play_if_found(page)
                print("Play clicked:", clicked)
                time.sleep(12)
                page.screenshot(path="shots/watch_after_click.png")

            v1 = inspect_videos(page)
            time.sleep(5)
            v2 = inspect_videos(page)
            page.screenshot(path="shots/watch_final.png")
            print("Videos (check 1):", v1)
            print("Videos (check 2):", v2)
        except Exception as e:
            print("ERROR:", e)
            try:
                page.screenshot(path="shots/watch_err.png")
            except Exception:
                pass
        finally:
            page.close()
            browser.close()


if __name__ == "__main__":
    main()
