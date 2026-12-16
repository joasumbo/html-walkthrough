"""Records the fixture app in Chromium, builds the player and plays it back in the browser."""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

from support import FixtureServer, chromium_available

import preview
import record

HAS_BROWSER = chromium_available()

STEPS = {
    "title": "Create a project",
    "viewport": {"width": 1024, "height": 640},
    "steps": [
        {"action": "goto", "url": "/app.html", "caption": "The projects page lists what already exists.",
         "chapter": "Open"},
        {"action": "fill", "target": {"label": "Project name"}, "value": "Quarterly report",
         "caption": "Type a name for the new project.", "chapter": "Create"},
        {"action": "click", "target": {"role": "button", "name": "Create project"},
         "caption": "Create it."},
        {"action": "wait", "for": {"text": "Project created"}, "caption": "A confirmation appears and the list updates."},
        {"action": "hover", "target": {"text": "Quarterly report", "exact": True}},
        {"action": "scroll", "target": {"text": "End of the list"}, "caption": "Older projects are further down.",
         "chapter": "Browse"},
    ],
}


@unittest.skipUnless(HAS_BROWSER, "Chromium for Playwright is not installed")
class RecordAndPlayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = FixtureServer().start()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.folder = Path(cls.tmp.name)
        steps_path = cls.folder / "steps.json"
        steps_path.write_bytes(json.dumps(STEPS).encode())
        cls.frames = cls.folder / "frames"
        cls.html = cls.folder / "walkthrough.html"
        cls.exit_code = record.main([str(steps_path), "--out", str(cls.frames), "--html", str(cls.html),
                                     "--base-url", cls.server.base_url, "--settle", "150"])

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.stop()
        cls.tmp.cleanup()

    def test_recording_succeeded(self) -> None:
        self.assertEqual(self.exit_code, 0)

    def test_manifest_has_boxes_for_element_steps(self) -> None:
        manifest = json.loads((self.frames / "walkthrough.json").read_text(encoding="utf-8"))
        steps = manifest["steps"]
        self.assertEqual(len(steps), len(STEPS["steps"]))
        for step in steps:
            self.assertTrue((self.frames / step["after"]).is_file())
            if step["action"] in ("fill", "click", "hover"):
                self.assertIsNotNone(step["box"])
                self.assertGreater(step["box"]["width"], 0)
                self.assertTrue((self.frames / step["before"]).is_file())
        self.assertIsNone(steps[0]["box"])

    def test_scroll_to_target_records_its_box_near_the_top(self) -> None:
        manifest = json.loads((self.frames / "walkthrough.json").read_text(encoding="utf-8"))
        box = manifest["steps"][-1]["box"]
        self.assertIsNotNone(box, "the player needs the box to move the cursor and zoom to the new area")
        self.assertGreaterEqual(box["y"], 0)
        self.assertLess(box["y"], STEPS["viewport"]["height"] / 3)

    def test_html_contains_one_frame_per_step(self) -> None:
        page = self.html.read_text(encoding="utf-8")
        data = json.loads(re.search(r'id="walkthrough-data">(.*?)</script>', page, re.S).group(1))
        self.assertEqual(len(data["steps"]), len(STEPS["steps"]))
        self.assertTrue(all(uri.startswith("data:image/jpeg;base64,") for uri in data["images"].values()))

    def test_player_renders_mid_play_without_errors(self) -> None:
        shots = [(("step", 2), self.folder / "step-2.png"), (("at", 0.9), self.folder / "late.png")]
        info = preview.capture(self.html, shots, width=1280, height=800)
        self.assertEqual(info["steps"], len(STEPS["steps"]))
        self.assertGreater(info["duration"], 5000)
        self.assertEqual(info["errors"], [])
        self.assertEqual(info["external_requests"], [])
        self.assertEqual(len(info["screenshots"]), 2)
        for _, path in shots:
            self.assertGreater(path.stat().st_size, 10_000)
        times = [shot["time"] for shot in info["screenshots"]]
        self.assertLess(times[0], times[1])

    def test_camera_keeps_the_frame_filled_and_the_target_in_view(self) -> None:
        width, height = STEPS["viewport"]["width"], STEPS["viewport"]["height"]
        boxes = [
            {"x": width - 150, "y": 4, "width": 140, "height": 22},
            {"x": 2, "y": height - 30, "width": 24, "height": 24},
            {"x": 300, "y": 280, "width": 80, "height": 30},
            {"x": 20, "y": 200, "width": width - 40, "height": 60},
            {"x": 0, "y": 0, "width": width, "height": height},
        ]
        from playwright.sync_api import sync_playwright
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            try:
                page = browser.new_page()
                page.goto(self.html.resolve().as_uri())
                preview.wait_until_ready(page)
                cameras = [page.evaluate("box => window.walkthrough.cameraFor(box)", box) for box in boxes]
            finally:
                browser.close()
        for box, cam in zip(boxes, cameras):
            with self.subTest(box=box):
                s, tx, ty = cam["s"], cam["tx"], cam["ty"]
                self.assertGreaterEqual(s, 1)
                # The scaled image must cover the whole stage: no empty band at any edge.
                self.assertLessEqual(tx, 1e-6)
                self.assertLessEqual(ty, 1e-6)
                self.assertGreaterEqual(tx + s * width, width - 1e-6)
                self.assertGreaterEqual(ty + s * height, height - 1e-6)
                # The target stays fully on screen.
                self.assertGreaterEqual(tx + s * box["x"], -1e-6)
                self.assertGreaterEqual(ty + s * box["y"], -1e-6)
                self.assertLessEqual(tx + s * (box["x"] + box["width"]), width + 1e-6)
                self.assertLessEqual(ty + s * (box["y"] + box["height"]), height + 1e-6)
        self.assertGreater(cameras[2]["s"], 1, "a small element in the middle gets a zoom")
        self.assertEqual(cameras[3]["s"], 1, "an element almost as wide as the screen gets none")
        self.assertEqual(cameras[4]["s"], 1)

    def test_failing_selector_reports_the_step(self) -> None:
        bad = dict(STEPS, steps=[STEPS["steps"][0], {"action": "click", "target": {"text": "No such button"}}])
        steps_path = self.folder / "bad.json"
        steps_path.write_bytes(json.dumps(bad).encode())
        import contextlib
        import io
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = record.main([str(steps_path), "--out", str(self.folder / "bad"), "--base-url",
                                self.server.base_url, "--timeout", "1500"])
        self.assertEqual(code, 1)
        self.assertIn("Step 2 (click on text='No such button') failed", stderr.getvalue())
        self.assertTrue((self.folder / "bad" / "failed-step-2.png").is_file())


if __name__ == "__main__":
    unittest.main()
