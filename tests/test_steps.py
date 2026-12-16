from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import support  # noqa: F401  (puts scripts/ on the import path)
from steps import StepsError, describe_target, load_spec, validate_spec


def spec_with(*steps: dict) -> dict:
    return {"steps": [{"action": "goto", "url": "/"}, *steps]}


class ValidSpecTest(unittest.TestCase):
    def test_full_example_is_valid(self) -> None:
        spec = {
            "title": "Create a project",
            "base_url": "http://localhost:3000",
            "viewport": {"width": 1280, "height": 800},
            "steps": [
                {"action": "goto", "url": "/projects", "caption": "Open projects.", "chapter": "Start"},
                {"action": "fill", "target": {"label": "Project name"}, "value": "Q3 report"},
                {"action": "fill", "target": {"label": "Password"}, "value": "hunter22", "secret": True},
                {"action": "click", "target": {"role": "button", "name": "Create", "exact": True}},
                {"action": "select", "target": "#owner", "value": "maria"},
                {"action": "hover", "target": {"text": "Q3 report", "nth": 0}},
                {"action": "press", "key": "Escape"},
                {"action": "press", "target": {"placeholder": "Search"}, "key": "Enter"},
                {"action": "wait", "ms": 500},
                {"action": "wait", "for": {"testid": "toast"}},
                {"action": "scroll", "y": 600},
                {"action": "scroll", "target": {"css": "footer"}},
            ],
        }
        self.assertEqual(validate_spec(spec), [])


class InvalidSpecTest(unittest.TestCase):
    def assert_problem(self, spec: object, fragment: str) -> None:
        problems = validate_spec(spec)
        self.assertTrue(any(fragment in problem for problem in problems), f"{fragment!r} not in {problems}")

    def test_not_an_object(self) -> None:
        self.assert_problem([], "JSON object")

    def test_empty_steps(self) -> None:
        self.assert_problem({"steps": []}, "non-empty list")

    def test_first_step_must_be_goto(self) -> None:
        self.assert_problem({"steps": [{"action": "click", "target": "#a"}]}, "step 1 must be a goto")

    def test_unknown_action(self) -> None:
        self.assert_problem(spec_with({"action": "drag", "target": "#a"}), "action must be one of")

    def test_unknown_keys_are_reported(self) -> None:
        self.assert_problem(spec_with({"action": "click", "target": "#a", "captoin": "typo"}), "unknown keys: captoin")
        self.assert_problem({**spec_with(), "speed": 2}, "unknown top level keys: speed")

    def test_missing_target_and_value(self) -> None:
        self.assert_problem(spec_with({"action": "click"}), "target is required")
        self.assert_problem(spec_with({"action": "fill", "target": "#a"}), "value must be a string")

    def test_bad_targets(self) -> None:
        self.assert_problem(spec_with({"action": "click", "target": {}}), "exactly one of")
        self.assert_problem(spec_with({"action": "click", "target": {"css": "a", "text": "b"}}), "exactly one of")
        self.assert_problem(spec_with({"action": "click", "target": {"text": "a", "name": "b"}}), "only applies together with role")
        self.assert_problem(spec_with({"action": "click", "target": {"text": "a", "color": "b"}}), "unknown target keys")
        self.assert_problem(spec_with({"action": "click", "target": ""}), "selector string")

    def test_wait_needs_exactly_one_form(self) -> None:
        self.assert_problem(spec_with({"action": "wait"}), "either ms or for")
        self.assert_problem(spec_with({"action": "wait", "ms": 1, "for": "#a"}), "either ms or for")
        self.assert_problem(spec_with({"action": "wait", "ms": -5}), "between 0 and 60000")

    def test_scroll_needs_exactly_one_form(self) -> None:
        self.assert_problem(spec_with({"action": "scroll"}), "either target or y")
        self.assert_problem(spec_with({"action": "scroll", "y": "down"}), "number of pixels")

    def test_viewport_bounds(self) -> None:
        self.assert_problem({**spec_with(), "viewport": {"width": 50, "height": 800}}, "viewport width and height")
        self.assert_problem({**spec_with(), "viewport": {"width": 800}}, "width and height")

    def test_every_problem_is_collected(self) -> None:
        spec = spec_with({"action": "click"}, {"action": "fill", "target": "#a"}, {"action": "wait"})
        self.assertGreaterEqual(len(validate_spec(spec)), 3)


class LoadSpecTest(unittest.TestCase):
    def test_load_reports_json_position(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "steps.json"
            path.write_bytes(b'{"steps": [\n  {"action": "goto",}\n]}')
            with self.assertRaises(StepsError) as caught:
                load_spec(path)
            self.assertIn("line 2", str(caught.exception))

    def test_load_valid_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "steps.json"
            path.write_bytes(json.dumps(spec_with()).encode())
            self.assertEqual(load_spec(path)["steps"][0]["action"], "goto")

    def test_describe_target(self) -> None:
        self.assertEqual(describe_target("#save"), "#save")
        self.assertEqual(describe_target({"role": "button", "name": "Save"}), "role='button' name='Save'")


if __name__ == "__main__":
    unittest.main()
