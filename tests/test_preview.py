"""Argument handling for preview.py; the browser part is covered by test_integration.py."""

from __future__ import annotations

import contextlib
import io
import unittest
from pathlib import Path

import support  # noqa: F401  (puts scripts/ on the import path)

import preview


def parse(*argv: str):
    with contextlib.redirect_stderr(io.StringIO()):
        return preview.parse_args(["walkthrough.html", *argv])


class MomentsTest(unittest.TestCase):
    def test_default_is_the_middle(self) -> None:
        self.assertEqual(parse().moments, [("at", 0.5)])

    def test_several_moments_keep_command_line_order(self) -> None:
        args = parse("--step", "3", "--at", "0.9", "--step", "5")
        self.assertEqual(args.moments, [("step", 3), ("at", 0.9), ("step", 5)])

    def test_out_of_range_fraction_is_rejected(self) -> None:
        with self.assertRaises(SystemExit):
            parse("--step", "2", "--at", "1.5")

    def test_step_must_be_positive(self) -> None:
        with self.assertRaises(SystemExit):
            parse("--step", "0")


class OutputPathsTest(unittest.TestCase):
    def test_one_moment_uses_out_as_given(self) -> None:
        self.assertEqual(preview.output_paths(Path("shots/p.png"), [("step", 3)]), [Path("shots/p.png")])

    def test_several_moments_get_their_own_names(self) -> None:
        paths = preview.output_paths(Path("shots/p.png"), [("step", 3), ("at", 0.25), ("step", 12)])
        self.assertEqual(paths, [Path("shots/p-step-3.png"), Path("shots/p-at-0.25.png"), Path("shots/p-step-12.png")])

    def test_repeated_moment_is_not_written_twice(self) -> None:
        paths = preview.output_paths(Path("p.png"), [("step", 3), ("step", 3)])
        self.assertEqual(len(set(paths)), 2)


if __name__ == "__main__":
    unittest.main()
