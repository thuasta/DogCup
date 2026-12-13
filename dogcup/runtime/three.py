"""Private offscreen renderer. No scene state is served to a camera-mode client."""

import sys
from contextlib import asynccontextmanager


def snapshot(match, seat, lens):
    scene = match.scene
    robots = {}
    for key, plant in scene.plants.items():
        start = plant.binding.root_qpos_address
        robots[key] = {"q": scene.data.qpos[start : start + 19].tolist()}
    return {
        "rules": match.rules.public(),
        "seat": seat,
        "camera": lens,
        "robots": robots,
        "ball": {"q": scene.data.joint("ball_free").qpos.tolist()},
    }


@asynccontextmanager
async def offscreen(address, match, lens):
    try:
        from playwright.async_api import Error, async_playwright
    except ImportError as exc:
        raise ValueError("Install dogcup[camera] and run playwright install chromium") from exc

    async with async_playwright() as playwright:
        args = ["--use-angle=metal", "--enable-gpu"] if sys.platform == "darwin" else []
        try:
            browser = await playwright.chromium.launch(args=args)
            page = await browser.new_page()
            # This private page never connects to /ws. Only Playwright passes it poses.
            await page.route(
                "**/sensor.html",
                lambda route: route.fulfill(content_type="text/html", body="<canvas></canvas>"),
            )
            await page.goto(address + "sensor.html")
            await page.evaluate("""async () => {
                const { field } = await import('./field.js');
                window.capture = await field(document.querySelector('canvas'), {sensor: true});
            }""")

            async def capture(current, seat):
                try:
                    return await page.evaluate(
                        "packet => window.capture(packet)", snapshot(current, seat, lens)
                    )
                except Error as exc:
                    raise RuntimeError(f"Three.js camera: {exc}") from exc

            await capture(match, next(iter(match.plants)))
        except (Error, RuntimeError) as exc:
            raise ValueError(
                f"Three.js camera startup failed. Run playwright install chromium: {exc}"
            ) from exc
        try:
            yield capture
        finally:
            await browser.close()
