"""Run a steps file against a live app with Playwright and save one frame per step.

Example:
    python record.py steps.json --out walkthrough-frames --html walkthrough.html

For every step it records the screen before and after the action plus the bounding box of the
element acted on, then writes walkthrough.json next to the images. build_player.py turns that
folder into a single HTML file; --html does both in one run.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

from steps import ELEMENT_ACTIONS, TARGET_KINDS, StepsError, describe_target, load_spec

DEFAULT_VIEWPORT = {"width": 1280, "height": 800}
MANIFEST_NAME = "walkthrough.json"


class FrameStore:
    """Writes screenshots once, so identical frames (common between steps) are shared."""

    def __init__(self, out_dir: Path) -> None:
        self.out_dir = out_dir
        self.names: dict[str, str] = {}

    def add(self, data: bytes) -> str:
        digest = hashlib.sha1(data).hexdigest()
        if digest not in self.names:
            name = f"frame-{len(self.names) + 1:03d}.jpg"
            (self.out_dir / name).write_bytes(data)
            self.names[digest] = name
        return self.names[digest]


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Record a walkthrough of a running web app from a steps file.")
    parser.add_argument("steps", type=Path, help="steps JSON file (see references/steps-schema.md)")
    parser.add_argument("--out", type=Path, default=Path("walkthrough-frames"), help="folder for frames and walkthrough.json")
    parser.add_argument("--html", type=Path, default=None, help="also build the player HTML at this path")
    parser.add_argument("--base-url", default=None, help="overrides base_url from the steps file")
    parser.add_argument("--quality", type=int, default=82, help="JPEG quality 1 to 100 (default: 82)")
    parser.add_argument("--scale", type=float, default=1.0,
                        help="device scale factor; 2 gives sharper frames and larger files (default: 1)")
    parser.add_argument("--timeout", type=int, default=10000, help="ms to wait for each element (default: 10000)")
    parser.add_argument("--settle", type=int, default=400, help="ms to wait after each action before the screenshot (default: 400)")
    parser.add_argument("--storage-state", default=None, help="Playwright storage state JSON, to record behind a login")
    parser.add_argument("--headed", action="store_true", help="show the browser while recording")
    args = parser.parse_args(argv)
    if not 1 <= args.quality <= 100:
        parser.error("--quality must be between 1 and 100")
    return args


def resolve_locator(page, target: Any):
    if isinstance(target, str):
        return page.locator(target)
    kind = next(key for key in target if key in TARGET_KINDS)
    value = target[kind]
    exact = target.get("exact")
    if kind == "css":
        locator = page.locator(value)
    elif kind == "role":
        options: dict[str, Any] = {}
        if "name" in target:
            options["name"] = target["name"]
        if exact is not None:
            options["exact"] = exact
        locator = page.get_by_role(value, **options)
    else:
        finders = {"text": page.get_by_text, "label": page.get_by_label, "placeholder": page.get_by_placeholder,
                   "alt": page.get_by_alt_text, "title": page.get_by_title}
        if kind == "testid":
            locator = page.get_by_test_id(value)
        else:
            locator = finders[kind](value, exact=exact) if exact is not None else finders[kind](value)
    if "nth" in target:
        locator = locator.nth(target["nth"])
    return locator


def settle(page, ms: int) -> None:
    # A click can start a navigation or a fetch; give both a moment so the frame shows the result.
    try:
        page.wait_for_load_state("load", timeout=5000)
        page.wait_for_load_state("networkidle", timeout=2000)
    except Exception:
        pass  # long polling or websockets keep the network busy; the fixed wait below still applies
    page.wait_for_timeout(ms)


def screenshot(page, store: FrameStore, quality: int) -> str:
    data = page.screenshot(type="jpeg", quality=quality, animations="disabled", caret="hide")
    return store.add(data)


def to_box(raw: dict[str, float] | None) -> dict[str, float] | None:
    if not raw:
        return None
    return {key: round(raw[key], 1) for key in ("x", "y", "width", "height")}


# scroll_into_view_if_needed does nothing for an element that is already partly visible, which
# is exactly the case for a section heading peeking in at the bottom. Bringing it to the top, with
# room for a sticky header, shows the area the caption is about.
SCROLL_TO_TOP = """element => {
  element.scrollIntoView({block: "start", inline: "nearest", behavior: "instant"});
  window.scrollBy({top: -Math.min(48, window.innerHeight * 0.08), behavior: "instant"});
}"""


def scroll_to(locator, timeout: int) -> None:
    locator.wait_for(state="attached", timeout=timeout)
    locator.evaluate(SCROLL_TO_TOP)
    # Lazy content and smooth scrolling move the layout for a moment after the jump.
    locator.page.wait_for_timeout(250)


def perform_page_action(page, step: dict[str, Any], base_url: str | None, timeout: int) -> None:
    """Runs a step that does not act on a single element: navigation, waits, scrolling, global keys."""
    action = step["action"]
    if action == "goto":
        url = urljoin(base_url, step["url"]) if base_url else step["url"]
        page.goto(url, wait_until="load", timeout=max(timeout, 30000))
    elif action == "wait":
        if "ms" in step:
            page.wait_for_timeout(step["ms"])
        else:
            resolve_locator(page, step["for"]).first.wait_for(state="visible", timeout=timeout)
    elif action == "scroll":
        if "target" in step:
            scroll_to(resolve_locator(page, step["target"]).first, timeout)
        else:
            page.mouse.wheel(0, step["y"])
            page.wait_for_timeout(300)
    elif action == "press" and "target" not in step:
        page.keyboard.press(step["key"])


def act_on_element(page, locator, step: dict[str, Any], timeout: int) -> None:
    action = step["action"]
    if action == "click":
        locator.click(timeout=timeout)
    elif action == "hover":
        locator.hover(timeout=timeout)
    elif action == "fill":
        locator.fill(step["value"], timeout=timeout)
    elif action == "select":
        locator.select_option(step["value"], timeout=timeout)
    elif action == "press":
        locator.press(step["key"], timeout=timeout)


def record_step(page, step: dict[str, Any], args: argparse.Namespace, base_url: str | None,
                store: FrameStore, previous_after: str | None) -> dict[str, Any]:
    entry: dict[str, Any] = {"action": step["action"], "caption": step.get("caption", ""), "box": None}
    if "chapter" in step:
        entry["chapter"] = step["chapter"]
    if step["action"] in ("fill", "select"):
        entry["value"] = step["value"]
        entry["secret"] = bool(step.get("secret", False))
    if step["action"] == "press":
        entry["key"] = step["key"]

    uses_element = step["action"] in ELEMENT_ACTIONS and "target" in step
    if uses_element:
        locator = resolve_locator(page, step["target"])
        locator.wait_for(state="visible", timeout=args.timeout)
        locator.scroll_into_view_if_needed(timeout=args.timeout)
        entry["box"] = to_box(locator.bounding_box())
        entry["before"] = screenshot(page, store, args.quality)
        act_on_element(page, locator, step, args.timeout)
    else:
        entry["before"] = previous_after
        perform_page_action(page, step, base_url, args.timeout)
    settle(page, args.settle)
    if step["action"] == "scroll" and "target" in step:
        # Measured after settling, so the box matches the frame the player shows once the page has moved.
        entry["box"] = to_box(resolve_locator(page, step["target"]).first.bounding_box())
    entry["after"] = screenshot(page, store, args.quality)
    return entry


def record(spec: dict[str, Any], args: argparse.Namespace) -> int:
    from playwright.sync_api import sync_playwright

    out_dir: Path = args.out
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("frame-*.jpg"):
        old.unlink()
    store = FrameStore(out_dir)
    viewport = spec.get("viewport", DEFAULT_VIEWPORT)
    base_url = args.base_url or spec.get("base_url")
    entries: list[dict[str, Any]] = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=not args.headed)
        context = browser.new_context(viewport=viewport, device_scale_factor=args.scale,
                                      storage_state=args.storage_state)
        page = context.new_page()
        try:
            previous_after = None
            for index, step in enumerate(spec["steps"]):
                try:
                    entry = record_step(page, step, args, base_url, store, previous_after)
                except Exception as error:
                    failed = out_dir / f"failed-step-{index + 1}.png"
                    page.screenshot(path=str(failed))
                    target = f" on {describe_target(step['target'])}" if "target" in step else ""
                    print(f"Step {index + 1} ({step['action']}{target}) failed: {str(error).splitlines()[0]}",
                          file=sys.stderr)
                    print(f"Screen at the moment of failure: {failed}", file=sys.stderr)
                    return 1
                entries.append(entry)
                previous_after = entry["after"]
                print(f"step {index + 1}/{len(spec['steps'])} {step['action']}: ok", file=sys.stderr)
        finally:
            context.close()
            browser.close()

    manifest = {"title": spec.get("title", "Walkthrough"), "viewport": viewport, "scale": args.scale,
                "steps": entries}
    (out_dir / MANIFEST_NAME).write_bytes((json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    print(f"Recorded {len(entries)} steps, {len(store.names)} distinct frames in {out_dir}", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        spec = load_spec(args.steps)
    except FileNotFoundError:
        print(f"Steps file not found: {args.steps}", file=sys.stderr)
        return 2
    except StepsError as error:
        print("The steps file has problems:", file=sys.stderr)
        for problem in error.problems:
            print(f"  {problem}", file=sys.stderr)
        return 2
    if not (args.base_url or spec.get("base_url")) and any(
            not step["url"].startswith(("http://", "https://", "file:"))
            for step in spec["steps"] if step["action"] == "goto"):
        print("Relative goto urls need base_url in the steps file or --base-url.", file=sys.stderr)
        return 2
    try:
        code = record(spec, args)
    except Exception as error:
        message = str(error)
        if "Executable doesn't exist" in message:
            message = "Chromium is not installed. Run: python -m playwright install chromium"
        print(f"Recording failed: {message.splitlines()[0]}", file=sys.stderr)
        return 1
    if code == 0 and args.html:
        from build_player import build
        output = build(args.out, args.html)
        print(f"Player written to {output} ({output.stat().st_size / 1024:.0f} KB)")
    return code


if __name__ == "__main__":
    sys.exit(main())
