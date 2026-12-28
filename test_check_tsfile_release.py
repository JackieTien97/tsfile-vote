#!/usr/bin/env python3
"""Tests for check_tsfile_release.py (standard library only).

Run with: python3 -m unittest -v
"""

import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import check_tsfile_release as cr

# Verbatim stdout of `mvn help:evaluate -Dexpression=project.version -q -DforceStdout`
# inside the Apache TsFile 1.1.5 RC1 source tree: the Develocity Maven extension
# appends its Terms of Use prompt to stdout, with no separator after the version.
BUILD_SCAN_PROMPT = (
    "Publishing a Build Scan to Develocity at gradle.com requires accepting "
    "the Gradle Terms of Use defined at https://gradle.com/help/legal-terms-of-use. "
    "Do you accept these terms? (yes/no): "
)


def run_release_check(testcase, version, evaluate_stdout):
    """Run source inspection + build on a fake source tree.

    Only the external processes (unzip / mvn) are replaced; everything else is real.
    Returns (checker, list of commands that were run).
    """
    tmp = tempfile.TemporaryDirectory()
    testcase.addCleanup(tmp.cleanup)
    work_dir = Path(tmp.name) / f"tsfile-release-check-{version}-rc1"
    source_dir = work_dir / f"apache-tsfile-{version}"
    source_dir.mkdir(parents=True)
    (source_dir / "LICENSE").write_text("Apache License\nVersion 2.0")
    (source_dir / "NOTICE").write_text("Apache TsFile")
    (source_dir / "pom.xml").write_text("<project></project>")

    checker = cr.ReleaseChecker(version, "rc1")
    checker.work_dir = work_dir
    commands = []

    def fake_run(cmd, **_kwargs):
        commands.append(cmd)
        if cmd[0] == "mvn" and "help:evaluate" in cmd:
            return subprocess.CompletedProcess(cmd, 0, evaluate_stdout, "")
        if cmd[0] in ("unzip", "mvn"):
            return subprocess.CompletedProcess(cmd, 0, "", "")
        raise AssertionError(f"unexpected external command: {cmd}")

    with mock.patch.object(cr.subprocess, "run", side_effect=fake_run), \
            contextlib.redirect_stdout(io.StringIO()):
        checker.build_source(checker.inspect_source())
    return checker, commands


class PomVersionCheckTest(unittest.TestCase):
    def test_version_followed_by_stdout_noise_passes(self):
        cases = [
            # (release version, stdout of mvn help:evaluate)
            ("1.1.5", "1.1.5\n"),
            ("1.1.5", "1.1.5" + BUILD_SCAN_PROMPT),
            ("1.1.5-beta1", "1.1.5-beta1" + BUILD_SCAN_PROMPT),
        ]
        for version, stdout in cases:
            with self.subTest(version=version):
                checker, _ = run_release_check(self, version, stdout)
                self.assertEqual(checker.fail_items, [])

    def test_different_version_is_still_reported(self):
        cases = [
            ("1.1.5", "1.1.50\n"),
            ("1.1.5", "1.1.50" + BUILD_SCAN_PROMPT),
            ("1.1.5", "1.1.5.1" + BUILD_SCAN_PROMPT),
            ("1.1.5", ""),
        ]
        for version, stdout in cases:
            with self.subTest(stdout=stdout):
                checker, _ = run_release_check(self, version, stdout)
                self.assertEqual(len(checker.fail_items), 1, checker.fail_items)


class BuildScanPublishingTest(unittest.TestCase):
    def test_mvn_commands_disable_build_scan_publishing(self):
        _, commands = run_release_check(self, "1.1.5", "1.1.5\n")
        mvn_commands = [cmd for cmd in commands if cmd[0] == "mvn"]
        for goal in ("help:evaluate", "apache-rat:check", "install"):
            with self.subTest(goal=goal):
                matching = [cmd for cmd in mvn_commands if goal in cmd]
                self.assertEqual(len(matching), 1, mvn_commands)
                self.assertIn("-Dscan=false", matching[0])


if __name__ == "__main__":
    unittest.main()
