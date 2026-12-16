"""Open a built walkthrough in Chromium and save screenshots of chosen moments, to check it renders.

Example:
    python preview.py walkthrough.html --at 0.5 --out preview.png
    python preview.py walkthrough.html --step 3 --step 5 --at 0.9 --out preview.png

--at is a fraction of the total duration; --step jumps to a step (1 based) and a little into it,
so the cursor and caption are on screen. Both can be repeated: the browser starts once and every
moment gets its own file (preview-step-3.png, preview-at-0.9.png). With a single moment the
screenshot is written to --out as given.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

Moment = tuple[str, float]

# 1.6 s into a step the cursor has reached its target and the caption is fully visible.
STEP_OFFSET_MS = 1600


class MomentAction(argparse.Action):
    """Collects --at and --step into one list, so screenshots follow the command line order."""

    def __call__(self, parser, namespace, value, option_string=None) -> None:
        moments = list(getattr(namespace, self.dest, None) or [])
        moments.append((self.const, value))
        setattr(namespace, self.dest, moments)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Screenshot a walkthrough player at one or more moments.")
    parser.add_argument("html", type=Path, help="player HTML built by build_player.py or record.py --html")
    parser.add_argument("--at", dest="moments", action=MomentAction, const="at", type=float,
                        help="fraction of the duration, 0 to 1; repeatable (default: 0.5)")
    parser.add_argument("--step", dest="moments", action=MomentAction, const="step", type=int,
                        help="step number, 1 based; repeatable")
    parser.add_argument("--out", type=Path, default=Path("walkthrough-preview.png"),
                        help="screenshot path; with several moments, the stem for their names")
    parser.add_argument("--width", type=int, default=1440, help="browser width (default: 1440)")
    parser.add_argument("--height", type=int, default=900, help="browser height (default: 900)")
    args = parser.parse_args(argv)
    if not args.moments:
        args.moments = [("at", 0.5)]
    for kind, value in args.moments:
        if kind == "at" and not 0 <= value <= 1:
            parser.error("--at must be between 0 and 1")
        if kind == "step" and value < 1:
            parser.error("--step counts from 1")
    return args


def output_paths(out: Path, moments: list[Moment]) -> list[Path]:
    if len(moments) == 1:
        return [out]
    paths: list[Path] = []
    for kind, value in moments:
        path = out.with_name(f"{out.stem}-{kind}-{value:g}{out.suffix}")
        counter = 2
        while path in paths:
            path = out.with_name(f"{out.stem}-{kind}-{value:g}-{counter}{out.suffix}")
            counter += 1
        paths.append(path)
    return paths


def seek_script(moment: Moment) -> str:
    kind, value = moment
    if kind == "step":
        return f"window.walkthrough.goToStep({int(value) - 1}); window.walkthrough.seek(window.walkthrough.time + {STEP_OFFSET_MS})"
    return f"window.walkthrough.seek(window.walkthrough.duration * {float(value)})"


def wait_until_ready(page, timeout_ms: int = 30000) -> None:
    # wait_for_function compiles its predicate inside the page, which the player's CSP (no
    # unsafe-eval) can refuse; page.evaluate goes through the debugger protocol and is not affected.
    for _ in range(timeout_ms // 200):
        if page.evaluate("Boolean(window.walkthrough && window.walkthrough.ready)"):
            return
        page.wait_for_timeout(200)
    raise TimeoutError(f"the player was not ready after {timeout_ms / 1000:.0f} s")


def capture(html: Path, shots: list[tuple[Moment, Path]], width: int, height: int) -> dict[str, Any]:
    """Takes every screenshot in one browser session and returns facts callers can assert on."""
    from playwright.sync_api import sync_playwright

    errors: list[str] = []
    requests: list[str] = []
    taken: list[dict[str, Any]] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": width, "height": height})
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
            page.on("request", lambda request: requests.append(request.url))
            # The player decodes its own frames and reports ready; waiting for "load" on top of that
            # only adds a second, stricter timeout on slow machines.
            page.goto(html.resolve().as_uri(), wait_until="domcontentloaded", timeout=60000)
            wait_until_ready(page)
            page.evaluate("window.walkthrough.pause()")
            # The paused overlay would cover the frame; a preview should show what a viewer sees mid-play.
            page.add_style_tag(content=".bigplay { display: none !important; }")
            count = page.evaluate("window.walkthrough.stepCount")
            for (kind, value), _ in shots:
                if kind == "step" and not 1 <= value <= count:
                    raise ValueError(f"--step must be between 1 and {count}")
            for moment, out in shots:
                page.evaluate(seek_script(moment))
                page.wait_for_timeout(250)
                out.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(out))
                taken.append({"path": str(out), "time": page.evaluate("window.walkthrough.time")})
            info = page.evaluate("({duration: window.walkthrough.duration, steps: window.walkthrough.stepCount})")
        finally:
            browser.close()
    external = [url for url in requests if not url.startswith(("file:", "data:", "blob:"))]
    return {**info, "errors": errors, "external_requests": external, "screenshots": taken}


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if not args.html.is_file():
        print(f"Not found: {args.html}", file=sys.stderr)
        return 2
    try:
        shots = list(zip(args.moments, output_paths(args.out, args.moments)))
        info = capture(args.html, shots, args.width, args.height)
    except Exception as error:
        print(f"Preview failed: {str(error).splitlines()[0]}", file=sys.stderr)
        return 1
    print(f"{info['steps']} steps, {info['duration'] / 1000:.1f} s")
    for shot in info["screenshots"]:
        print(f"frame at {shot['time'] / 1000:.1f} s saved to {shot['path']}")
    problems = info["errors"] + [f"external request: {url}" for url in info["external_requests"]]
    for problem in problems:
        print(f"problem: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
