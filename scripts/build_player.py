"""Build a single self-contained HTML player from a recorded walkthrough folder.

Example:
    python build_player.py walkthrough-frames -o walkthrough.html

The output embeds every frame as a base64 data URI and carries its own CSS and JavaScript,
so it plays offline, can be attached to a message, and makes no network requests.
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import sys
from pathlib import Path
from typing import Any

TEMPLATE_PATH = Path(__file__).resolve().parent.parent / "assets" / "player.html"
MANIFEST_NAME = "walkthrough.json"
DATA_MARKER = "__WALKTHROUGH_DATA__"
TITLE_MARKER = "__WALKTHROUGH_TITLE__"


def image_mime(data: bytes) -> str:
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    raise ValueError("unsupported image format (expected JPEG, PNG or WebP)")


def data_uri(data: bytes) -> str:
    return f"data:{image_mime(data)};base64,{base64.b64encode(data).decode('ascii')}"


def load_manifest(frames_dir: Path) -> dict[str, Any]:
    path = frames_dir / MANIFEST_NAME
    if not path.is_file():
        raise FileNotFoundError(f"{path} not found; run record.py first")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if not manifest.get("steps"):
        raise ValueError(f"{path} has no steps")
    return manifest


def build_data(manifest: dict[str, Any], frames_dir: Path) -> dict[str, Any]:
    """Collects the frames the steps refer to and inlines them, each image once."""
    images: dict[str, str] = {}
    for step in manifest["steps"]:
        for key in ("before", "after"):
            name = step.get(key)
            if name and name not in images:
                images[name] = data_uri((frames_dir / name).read_bytes())
    if not manifest["steps"][0].get("after"):
        raise ValueError("the first step has no frame")
    return {
        "title": manifest.get("title") or "Walkthrough",
        "viewport": manifest["viewport"],
        "steps": manifest["steps"],
        "images": images,
    }


def embed_json(data: dict[str, Any]) -> str:
    # Escaping "<" keeps a caption such as "</script>" from closing the data block early.
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return text.replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def render_html(data: dict[str, Any], template: str) -> str:
    if DATA_MARKER not in template or TITLE_MARKER not in template:
        raise ValueError("player template is missing its placeholders")
    page = template.replace(TITLE_MARKER, html.escape(data["title"]))
    return page.replace(DATA_MARKER, embed_json(data))


def build(frames_dir: Path, output: Path, title: str | None = None) -> Path:
    manifest = load_manifest(frames_dir)
    if title:
        manifest["title"] = title
    data = build_data(manifest, frames_dir)
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(render_html(data, template).encode("utf-8"))
    return output


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build a self-contained HTML player from recorded frames.")
    parser.add_argument("frames_dir", type=Path, help="folder written by record.py")
    parser.add_argument("-o", "--output", type=Path, default=Path("walkthrough.html"), help="HTML file to write")
    parser.add_argument("--title", default=None, help="replace the title from the steps file")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        output = build(args.frames_dir, args.output, args.title)
    except (OSError, ValueError) as error:
        print(f"Could not build the player: {error}", file=sys.stderr)
        return 1
    print(f"Player written to {output} ({output.stat().st_size / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
