page.set_viewport_size({"width": 1280, "height": 1000})
page.goto("https://13tv.co.il/allshows/2010263/", wait_until="domcontentloaded", timeout=30000)
time.sleep(8)

# גלילה מטה כדי להכניס את הנגן למסך ולשבור lazy-loading
page.mouse.wheel(0, 600)
time.sleep(5)
page.screenshot(path="shots/13_scrolled.png", full_page=True)

# ניסיון לחיצה על כפתור play / שכבת הנגן אם קיימים
for sel in [
    "button[aria-label*='play' i]",
    "button[aria-label*='נגן']",
    ".vjs-big-play-button",
    ".play-button",
    "video",
]:
    loc = page.locator(sel).first
    try:
        if loc.count() > 0 and loc.is_visible():
            loc.click(force=True, timeout=2000)
            print(f"Clicked {sel}")
            break
    except Exception:
        pass

time.sleep(15)
page.screenshot(path="shots/13_after_click.png")
print("Videos after click:", inspect_videos(page))
