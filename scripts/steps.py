"""Load and validate walkthrough step files.

The schema is documented in references/steps-schema.md. Validation collects every problem
instead of stopping at the first, so a long steps file can be fixed in one pass.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ELEMENT_ACTIONS = {"click", "fill", "hover", "select", "press"}
ACTIONS = ELEMENT_ACTIONS | {"goto", "wait", "scroll"}
TARGET_KINDS = {"css", "text", "role", "label", "placeholder", "testid", "alt", "title"}
TOP_LEVEL_KEYS = {"title", "base_url", "viewport", "steps"}
COMMON_STEP_KEYS = {"action", "caption", "chapter"}
STEP_KEYS: dict[str, set[str]] = {
    "goto": {"url"},
    "click": {"target"},
    "hover": {"target"},
    "fill": {"target", "value", "secret"},
    "select": {"target", "value"},
    "press": {"target", "key"},
    "wait": {"ms", "for"},
    "scroll": {"target", "y"},
}
MIN_VIEWPORT, MAX_VIEWPORT = 200, 4000


class StepsError(ValueError):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


def _is_text(value: Any) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate_target(target: Any, where: str) -> list[str]:
    if _is_text(target):
        return []
    if not isinstance(target, dict):
        return [f"{where}: target must be a selector string or an object such as {{\"role\": \"button\", \"name\": \"Save\"}}"]
    kinds = [key for key in target if key in TARGET_KINDS]
    extras = [key for key in target if key not in TARGET_KINDS | {"name", "exact", "nth"}]
    problems: list[str] = []
    if len(kinds) != 1:
        problems.append(f"{where}: target needs exactly one of {', '.join(sorted(TARGET_KINDS))}")
    elif not _is_text(target[kinds[0]]):
        problems.append(f"{where}: target.{kinds[0]} must be a non-empty string")
    if extras:
        problems.append(f"{where}: unknown target keys: {', '.join(sorted(extras))}")
    if "name" in target and target.get("role") is None:
        problems.append(f"{where}: target.name only applies together with role")
    if "nth" in target and not (isinstance(target["nth"], int) and not isinstance(target["nth"], bool)):
        problems.append(f"{where}: target.nth must be an integer")
    return problems


def validate_step(step: Any, index: int) -> list[str]:
    where = f"step {index + 1}"
    if not isinstance(step, dict):
        return [f"{where}: must be an object"]
    action = step.get("action")
    if action not in ACTIONS:
        return [f"{where}: action must be one of {', '.join(sorted(ACTIONS))}, got {action!r}"]
    where = f"step {index + 1} ({action})"
    problems: list[str] = []
    unknown = set(step) - COMMON_STEP_KEYS - STEP_KEYS[action]
    if unknown:
        problems.append(f"{where}: unknown keys: {', '.join(sorted(unknown))}")
    for key in ("caption", "chapter"):
        if key in step and not isinstance(step[key], str):
            problems.append(f"{where}: {key} must be a string")

    if action == "goto" and not _is_text(step.get("url")):
        problems.append(f"{where}: url is required")
    if action in {"click", "hover", "fill", "select"}:
        if "target" not in step:
            problems.append(f"{where}: target is required")
        else:
            problems.extend(validate_target(step["target"], where))
    if action in {"fill", "select"} and not isinstance(step.get("value"), str):
        problems.append(f"{where}: value must be a string")
    if "secret" in step and not isinstance(step["secret"], bool):
        problems.append(f"{where}: secret must be true or false")
    if action == "press":
        if not _is_text(step.get("key")):
            problems.append(f"{where}: key is required, for example \"Enter\"")
        if "target" in step:
            problems.extend(validate_target(step["target"], where))
    if action == "wait":
        has_ms, has_for = "ms" in step, "for" in step
        if has_ms == has_for:
            problems.append(f"{where}: give either ms or for")
        elif has_ms and not (_is_number(step["ms"]) and 0 <= step["ms"] <= 60000):
            problems.append(f"{where}: ms must be a number between 0 and 60000")
        elif has_for:
            problems.extend(validate_target(step["for"], where))
    if action == "scroll":
        has_target, has_y = "target" in step, "y" in step
        if has_target == has_y:
            problems.append(f"{where}: give either target or y")
        elif has_target:
            problems.extend(validate_target(step["target"], where))
        elif not _is_number(step["y"]):
            problems.append(f"{where}: y must be a number of pixels")
    return problems


def validate_spec(spec: Any) -> list[str]:
    if not isinstance(spec, dict):
        return ["the steps file must contain a JSON object"]
    problems: list[str] = []
    unknown = set(spec) - TOP_LEVEL_KEYS
    if unknown:
        problems.append(f"unknown top level keys: {', '.join(sorted(unknown))}")
    if "title" in spec and not isinstance(spec["title"], str):
        problems.append("title must be a string")
    if "base_url" in spec and not _is_text(spec["base_url"]):
        problems.append("base_url must be a non-empty string")
    viewport = spec.get("viewport")
    if viewport is not None:
        if not isinstance(viewport, dict) or set(viewport) != {"width", "height"}:
            problems.append("viewport must be an object with width and height")
        elif not all(isinstance(viewport[k], int) and MIN_VIEWPORT <= viewport[k] <= MAX_VIEWPORT
                     for k in ("width", "height")):
            problems.append(f"viewport width and height must be integers from {MIN_VIEWPORT} to {MAX_VIEWPORT}")
    steps = spec.get("steps")
    if not isinstance(steps, list) or not steps:
        problems.append("steps must be a non-empty list")
        return problems
    for index, step in enumerate(steps):
        problems.extend(validate_step(step, index))
    if steps and isinstance(steps[0], dict) and steps[0].get("action") != "goto":
        problems.append("step 1 must be a goto, so the walkthrough starts on a known page")
    return problems


def load_spec(path: Path) -> dict[str, Any]:
    try:
        spec = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise StepsError([f"{path}: invalid JSON at line {error.lineno}, column {error.colno}: {error.msg}"])
    problems = validate_spec(spec)
    if problems:
        raise StepsError(problems)
    return spec


def describe_target(target: Any) -> str:
    if isinstance(target, str):
        return target
    kind = next(key for key in target if key in TARGET_KINDS)
    text = f"{kind}={target[kind]!r}"
    if "name" in target:
        text += f" name={target['name']!r}"
    return text
