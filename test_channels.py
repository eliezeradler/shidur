import os
import time
from playwright.sync_api import sync_playwright

CHANNEL_URL = "https://www.knesset.tv/"
os.makedirs("shots", exist_ok=True)

BLOCK_KEYWORDS = [
    "אינו זמין", "מחוץ לישראל", "לא זמין", "אזורך",
    "ביצוע אימות אבטחה", "רק רגע", "radware", "block page",
    "anomaly detected", "access denied", "just a moment",
    "verify you are human", "not available in your country",
    "geo-blocked", "sign in to confirm",
]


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
            print("=== Testing Knesset TV ===")
            resp = page.goto(CHANNEL_URL, wait_until="domcontentloaded", timeout=30000)
            print("HTTP:", resp.status if resp else "no-resp")
            time.sleep(10)

            print("Final URL:", page.url)
            print("Title:", page.title())
            print("Frames:", [f.url[:100] for f in page.frames])

            try:
                body_text = page.locator("body").inner_text(timeout=5000).lower()
            except Exception:
                body_text = ""

            hits = [k for k in BLOCK_KEYWORDS if k in body_text]
            print("Block keywords:", hits)

            v0 = inspect_videos(page)
            print("Videos (initial):", v0)
            page.screenshot(path="shots/knesset_before.png")
            try:
                page.screenshot(path="shots/knesset_full.png", full_page=True)
            except Exception as e:
                print("Full screenshot skipped:", e)

            # לחיצה על Play רק אם אף וידאו עדיין לא מנגן
            if not is_playing(v0):
                page.mouse.wheel(0, 400)
                time.sleep(2)
                clicked = click_play_if_found(page)
                print("Play clicked:", clicked)
                time.sleep(12)
            else:
                print("Video is already playing, skipping click.")

            v1 = inspect_videos(page)
            time.sleep(5)
            v2 = inspect_videos(page)

            page.screenshot(path="shots/knesset_after.png")
            print("Videos (check 1):", v1)
            print("Videos (check 2):", v2)

            # איתור קישורים לעמוד שידור חי אם הנגן אינו בעמוד הראשי
            try:
                live_links = page.evaluate("""() => {
                    return [...document.querySelectorAll('a[href]')]
                        .filter(a => /שידור חי|live/i.test((a.innerText || '') + ' ' + a.href))
                        .slice(0, 10)
                        .map(a => ({ text: (a.innerText || '').trim().slice(0, 40), href: a.href }));
                }""")
                print("Live links found:", live_links)
            except Exception:
                pass
        except Exception as e:
            print("ERROR:", e)
            try:
                page.screenshot(path="shots/knesset_err.png")
            except Exception:
                pass
        finally:
            page.close()
            browser.close()


if __name__ == "__main__":
    main()
