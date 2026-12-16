from __future__ import annotations

import base64
import json
import re
import tempfile
import unittest
from pathlib import Path

from support import tiny_png

import build_player


def extract_data(page: str) -> dict:
    match = re.search(r'<script type="application/json" id="walkthrough-data">(.*?)</script>', page, re.S)
    assert match, "data block not found"
    return json.loads(match.group(1))


def write_recording(folder: Path, steps: list[dict], images: dict[str, bytes]) -> None:
    for name, data in images.items():
        (folder / name).write_bytes(data)
    manifest = {"title": "Create a project", "viewport": {"width": 4, "height": 3}, "steps": steps}
    (folder / "walkthrough.json").write_bytes(json.dumps(manifest).encode())


class ImageTest(unittest.TestCase):
    def test_mime_detection(self) -> None:
        self.assertEqual(build_player.image_mime(tiny_png()), "image/png")
        self.assertEqual(build_player.image_mime(b"\xff\xd8\xff\xe0rest"), "image/jpeg")
        self.assertEqual(build_player.image_mime(b"RIFF\x00\x00\x00\x00WEBPVP8 "), "image/webp")
        with self.assertRaises(ValueError):
            build_player.image_mime(b"GIF89a")

    def test_data_uri_round_trip(self) -> None:
        png = tiny_png()
        uri = build_player.data_uri(png)
        self.assertTrue(uri.startswith("data:image/png;base64,"))
        self.assertEqual(base64.b64decode(uri.split(",", 1)[1]), png)


class BuildTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        self.steps = [
            {"action": "goto", "caption": "Open the projects page.", "box": None, "before": None, "after": "a.png"},
            {"action": "fill", "caption": "Name it.", "box": {"x": 1, "y": 1, "width": 2, "height": 1},
             "before": "a.png", "after": "b.png", "value": "Q3 report", "secret": False},
            {"action": "click", "caption": "Save </script><b>now</b>", "chapter": "Save",
             "box": {"x": 0, "y": 0, "width": 1, "height": 1}, "before": "b.png", "after": "c.png"},
        ]
        write_recording(self.folder, self.steps, {
            "a.png": tiny_png(rgb=(255, 255, 255)), "b.png": tiny_png(rgb=(200, 200, 200)),
            "c.png": tiny_png(rgb=(10, 10, 10)), "unused.png": tiny_png(rgb=(1, 2, 3)),
        })

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def build(self, **kwargs: str) -> str:
        output = build_player.build(self.folder, self.folder / "out" / "walkthrough.html", **kwargs)
        return output.read_text(encoding="utf-8")

    def test_embeds_every_step_and_each_image_once(self) -> None:
        page = self.build()
        data = extract_data(page)
        self.assertEqual(len(data["steps"]), 3)
        self.assertEqual(sorted(data["images"]), ["a.png", "b.png", "c.png"])
        self.assertTrue(all(uri.startswith("data:image/png;base64,") for uri in data["images"].values()))
        self.assertEqual(page.count(data["images"]["a.png"]), 1)

    def test_script_breaking_caption_is_escaped(self) -> None:
        page = self.build()
        self.assertEqual(page.count("</script>"), 2, "only the two real closing tags may appear")
        self.assertEqual(extract_data(page)["steps"][2]["caption"], "Save </script><b>now</b>")

    def test_title_is_escaped_and_can_be_overridden(self) -> None:
        page = self.build(title="Billing & <plans>")
        self.assertIn("<title>Billing &amp; &lt;plans&gt;</title>", page)
        self.assertEqual(extract_data(page)["title"], "Billing & <plans>")

    def test_output_is_self_contained(self) -> None:
        page = self.build()
        self.assertNotIn("__WALKTHROUGH_", page)
        for pattern in (r'src="http', r"href=\"http", r"@import", r"url\(http", r"<link "):
            self.assertIsNone(re.search(pattern, page), pattern)
        self.assertIn("default-src 'none'", page)

    def test_missing_manifest_is_a_clear_error(self) -> None:
        (self.folder / "walkthrough.json").unlink()
        with self.assertRaises(FileNotFoundError):
            self.build()

    def test_cli_exit_codes(self) -> None:
        output = self.folder / "cli.html"
        self.assertEqual(build_player.main([str(self.folder), "-o", str(output)]), 0)
        self.assertTrue(output.is_file())
        empty = self.folder / "empty"
        empty.mkdir()
        import contextlib
        import io
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(build_player.main([str(empty), "-o", str(output)]), 1)

    def test_template_without_markers_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            build_player.render_html({"title": "x"}, "<html></html>")


if __name__ == "__main__":
    unittest.main()
