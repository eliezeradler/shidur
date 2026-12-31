import os
import time
from playwright.sync_api import sync_playwright

CHANNEL_URL = "https://13tv.co.il/allshows/2010263/"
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
                    t: Number((v.currentTime || 0).toFixed(1)),
                    err: v.error ? v.error.code : null,
                    src: (v.currentSrc || '').slice(0, 60)
                }));
            }""")
            if vids:
                found.append((frame.url[:80], vids))
        except Exception:
            pass
    return found


def click_play_if_found(page):
    selectors = [
        "button[aria-label*='play' i]",
        "button[aria-label*='נגן']",
        ".vjs-big-play-button",
        ".play-button",
        ".playBtn",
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
            print("=== Testing Reshet 13 ===")
            resp = page.goto(CHANNEL_URL, wait_until="domcontentloaded", timeout=30000)
            print("HTTP:", resp.status if resp else "no-resp")
            time.sleep(8)

            print("Frames:", [f.url[:80] for f in page.frames])
            print("Videos (initial):", inspect_videos(page))

            # גלילה למטה כדי להכניס את הנגן למסך מתחת לבאנר הפרסומת
            page.mouse.wheel(0, 600)
            time.sleep(5)
            page.screenshot(path="shots/13_scrolled.png", full_page=True)

            # ניסיון לחיצה על כפתור Play או על שכבת הנגן
            clicked = click_play_if_found(page)
            print("Play clicked:", clicked)

            # דגימה כפולה כדי לבדוק אם זמן הווידאו מתקדם בפועל
            time.sleep(15)
            v1 = inspect_videos(page)
            time.sleep(5)
            v2 = inspect_videos(page)

            page.screenshot(path="shots/13_after_click.png")
            print("Videos (t=+15s):", v1)
            print("Videos (t=+20s):", v2)

            try:
                body_text = page.locator("body").inner_text(timeout=5000)
                for kw in ["אינו זמין", "מחוץ לישראל", "לא זמין", "אזור", "חסום", "אישור", "עוגיות"]:
                    if kw in body_text:
                        print(f"Found text keyword: {kw}")
            except Exception:
                pass
        except Exception as e:
            print("ERROR:", e)
            try:
                page.screenshot(path="shots/13_err.png")
            except Exception:
                pass
        finally:
            page.close()
            browser.close()


if __name__ == "__main__":
    main()
