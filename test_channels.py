import os
import time
from playwright.sync_api import sync_playwright

CHANNELS = {
    "11": "http://kan.org.il/live/",
    "13": "https://13tv.co.il/allshows/2010263/",
    "14": "https://www.c14.co.il/live?s=1",
    "12": "https://www.mako.co.il/news-channel2/Channel-2-Newscast-q3_2019/Article-3bf5c3a8e967f51006.htm",
}

BLOCK_KEYWORDS = [
    "אינו זמין", "מחוץ לישראל", "לא זמין באזורך",
    "access denied", "just a moment", "verify you are human",
    "not available in your country", "geo-blocked", "region",
    "sign in to confirm",
]

os.makedirs("shots", exist_ok=True)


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
                    t: Number(v.currentTime.toFixed(1)),
                    err: v.error ? v.error.code : null
                }));
            }""")
            if vids:
                found.append((frame.url[:70], vids))
        except Exception:
            pass
    return found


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

        for name, url in CHANNELS.items():
            page = context.new_page()
            print(f"\n=== {name} ===")
            try:
                resp = page.goto(url, wait_until="domcontentloaded", timeout=30000)
                status = resp.status if resp else "no-resp"
                time.sleep(12)  # המתנה לטעינת הנגן / בדיקת אזור

                title = page.title()
                try:
                    body_text = page.locator("body").inner_text(timeout=5000).lower()
                except Exception:
                    body_text = ""

                hits = [k for k in BLOCK_KEYWORDS if k in body_text]
                v1 = inspect_videos(page)
                time.sleep(5)
                v2 = inspect_videos(page)

                page.screenshot(path=f"shots/{name}.png")
                print(f"HTTP: {status} | Title: {title}")
                print(f"Block keywords: {hits}")
                print(f"Videos (t=12s): {v1}")
                print(f"Videos (t=17s): {v2}")
            except Exception as e:
                print(f"ERROR: {e}")
                try:
                    page.screenshot(path=f"shots/{name}_err.png")
                except Exception:
                    pass
            finally:
                page.close()

        browser.close()


if __name__ == "__main__":
    main()
