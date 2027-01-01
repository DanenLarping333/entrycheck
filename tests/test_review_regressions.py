import io
import json
import os
from pathlib import Path
import stat
import sys
import unittest
from unittest.mock import patch

from test_support import Workspace, load_tool


class ReviewRegressions(Workspace):
    def setUp(self):
        super().setUp()
        self.tool = load_tool()

    def tasks(self, values, **extra):
        self.put(".vscode/tasks.json", json.dumps({"version": "2.0.0", "tasks": values, **extra}))
        return self.tool.scan(str(self.root))

    def test_malformed_task_does_not_hide_later_folder_open(self):
        for malformed in (False, {"runOptions": None}, {"runOptions": False},
                          {"runOptions": {"runOn": "manual"}}):
            with self.subTest(malformed=malformed):
                result = self.tasks([malformed, {"runOptions": {"runOn": "folderOpen"}}])
                self.assertEqual(result["exitCode"], 2)
                self.assertEqual(len(result["issues"]), 1)
                self.assertEqual([f["location"]["selector"] for f in result["findings"]],
                                 ["/tasks/1/runOptions/runOn"])

    def test_many_invalid_tasks_keep_one_issue_and_later_finding(self):
        result = self.tasks([False] * 10000 + [{"runOptions": {"runOn": "folderOpen"}}])
        self.assertEqual(result["exitCode"], 2)
        self.assertEqual(len(result["issues"]), 1)
        self.assertEqual(result["summary"]["reviewRequiredCount"], 1)
        self.assertEqual(result["findings"][0]["location"]["selector"],
                         "/tasks/10000/runOptions/runOn")

    def test_task_os_run_options_are_explicitly_unsupported(self):
        # Do not invent a valid runtime task from an unverified OS variant.
        for platform in ("windows", "osx", "linux"):
            with self.subTest(platform=platform):
                result = self.tasks([{platform: {"runOptions": {"runOn": "folderOpen"}}}])
                self.assertEqual(result["exitCode"], 2)
                self.assertFalse(result["coverage"]["complete"])
                self.assertIn("unsupported-surface", result["coverage"]["reasonCodes"])
                self.assertEqual(result["findings"], [])
                self.assertEqual(result["issues"][0]["location"]["selector"],
                                 "/tasks/0/" + platform)

    def test_top_level_os_tasks_and_run_options_partial(self):
        for platform in ("windows", "osx", "linux"):
            for block in ({"tasks": [{"runOptions": {"runOn": "folderOpen"}}]},
                          {"runOptions": {"runOn": "folderOpen"}}):
                with self.subTest(platform=platform, block=block):
                    result = self.tasks([], **{platform: block})
                    self.assertEqual(result["exitCode"], 2)
                    self.assertIn("unsupported-surface", result["coverage"]["reasonCodes"])

    def test_os_command_only_override_does_not_invent_or_suppress_finding(self):
        result = self.tasks([{"runOptions": {"runOn": "folderOpen"},
                              "windows": {"command": "SYNTHETIC_SECRET"}}])
        self.assertEqual(result["exitCode"], 1)
        self.assertEqual(result["summary"]["findingCount"], 1)
        self.assertNotIn("SYNTHETIC_SECRET", json.dumps(result))

    def test_variant_issue_budget_and_later_base_task(self):
        variants = [{"windows": {"runOptions": {"runOn": "folderOpen"}}}] * 10000
        result = self.tasks(variants + [{"runOptions": {"runOn": "folderOpen"}}])
        self.assertEqual(result["exitCode"], 2)
        self.assertEqual(len(result["issues"]), 1)
        self.assertEqual(result["summary"]["findingCount"], 1)

    @unittest.skipUnless(os.name == "nt", "Windows root policy")
    def test_windows_incomplete_or_nonletter_drive_roots_rejected_before_probe(self):
        for value in (r"\Windows", "/Users", "/", "1:/foo", "1:\\foo", "C:foo"):
            with self.subTest(root=value), patch.object(self.tool.Path, "resolve",
                                                       side_effect=AssertionError("root was probed")):
                self.assertTrue(self.tool.unsafe_root(value))
                result = self.tool.scan(value)
                self.assertEqual(result["fatalError"]["code"], "invalid-root")

    @unittest.skipUnless(os.name == "nt", "Windows root policy")
    def test_windows_explicit_local_and_relative_roots_still_allowed(self):
        for value in ("C:/repo", "z:\\repo", ".", "./repo", "relative path"):
            with self.subTest(root=value):
                self.assertFalse(self.tool.unsafe_root(value))

    def test_intermediate_regular_file_locations(self):
        for directory, expected_surface in ((".vscode", "vscode-folder-open"),
                                            (".claude", "claude-hooks-presence")):
            with self.subTest(directory=directory):
                path = self.put(directory, "not a directory")
                result = self.tool.scan(str(self.root))
                issue = next(i for i in result["issues"] if i["surfaceId"] == expected_surface)
                self.assertEqual(issue["code"], "non-regular-entry")
                self.assertEqual(issue["location"]["path"], directory)
                path.unlink()

    def test_git_reparse_metadata_reports_failing_component(self):
        from types import SimpleNamespace
        real = self.tool.os.lstat
        root = Path(os.path.realpath(self.root))
        def reparse(path, *args, **kwargs):
            if Path(path) == root / ".git":
                return SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_file_attributes=0x400)
            return real(path, *args, **kwargs)
        with patch.object(self.tool.os, "lstat", side_effect=reparse):
            result = self.tool.scan(str(self.root))
        issue = next(i for i in result["issues"] if i["surfaceId"] == "git-default-hooks")
        self.assertEqual(issue["code"], "symlink-skipped")
        self.assertEqual(issue["location"]["path"], ".git")

    def test_json_negative_depth_rejected_before_stdlib_parser(self):
        for jsonc in (False, True):
            with self.subTest(jsonc=jsonc), patch.object(
                    self.tool.json, "loads", side_effect=AssertionError("negative depth reached parser")):
                with self.assertRaises(self.tool.ScanIssue) as caught:
                    self.tool.parse_json("]" * 1000 + "[" * 1000, jsonc=jsonc)
                self.assertEqual(caught.exception.code, "invalid-jsonc" if jsonc else "invalid-json")

    def test_missing_binary_stream_returns_fatal_without_attribute_error(self):
        for args in (["--json", str(self.root)], [], ["--help"]):
            with self.subTest(args=args), patch.object(self.tool.sys, "stdout", io.StringIO()), \
                    patch.object(self.tool.sys, "stderr", io.StringIO()):
                self.assertEqual(self.tool.main(args), 3)

    def test_large_json_integer_and_deep_toml_are_partial(self):
        self.put("package.json", '{"value":' + "9" * 5000 + "}")
        report = self.tool.scan(str(self.root))
        self.assertEqual(report["exitCode"], 2)
        self.assertIn("invalid-json", report["coverage"]["reasonCodes"])
        (self.root / "package.json").unlink()
        for text in ("value=" + "[" * 2000 + "0" + "]" * 2000,
                     "value=" + "{x=" * 2000 + "0" + "}" * 2000):
            with self.subTest(kind=text[:10]):
                self.put("pyproject.toml", text)
                report = self.tool.scan(str(self.root))
                self.assertEqual(report["exitCode"], 2)
                self.assertIn("invalid-toml", report["coverage"]["reasonCodes"])

    def test_real_git_component_links_never_followed(self):
        outside = Path(self.temp.name) / "outside"
        outside.mkdir()
        capability = self.root / "symlink-capability"
        payload = outside / "payload"
        payload.write_text("SYNTHETIC_SECRET", encoding="utf-8")
        try:
            os.symlink(payload, capability)
        except OSError as error:
            self.skipTest("Real symlink unavailable: " + str(error.errno))
        capability.unlink()
        for relative, is_directory in ((".git", True), (".git/commondir", False),
                                        (".git/hooks/pre-commit", False)):
            with self.subTest(relative=relative):
                destination = self.root / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                target = outside if is_directory else outside / "payload"
                if not is_directory:
                    target.write_text("SYNTHETIC_SECRET", encoding="utf-8")
                try:
                    os.symlink(target, destination, target_is_directory=is_directory)
                except OSError as error:
                    self.skipTest("Real symlink unavailable: " + str(error.errno))
                try:
                    result = self.tool.scan(str(self.root))
                    issue = next(i for i in result["issues"] if i["code"] == "symlink-skipped")
                    self.assertEqual(issue["location"]["path"], relative)
                    self.assertEqual(result["findings"], [])
                    self.assertNotIn("SYNTHETIC_SECRET", json.dumps(result))
                finally:
                    destination.unlink()
                    # Only remove empty directories created for this test case.
                    if relative != ".git":
                        parent = destination.parent
                        while parent != self.root:
                            parent.rmdir()
                            parent = parent.parent

    def test_start_file_does_not_execute_with_site_disabled(self):
        marker = Path(self.temp.name) / "START_FILE_EXECUTED"
        site = self.root / ".venv" / "Lib" / "site-packages"
        site.mkdir(parents=True)
        payload = "from pathlib import Path\n\ndef activate():\n    Path(" + repr(str(marker)) + ").touch()\n"
        (site / "entrycheck_start_poison.py").write_text(payload, encoding="utf-8")
        (site / "poison.start").write_text("entrycheck_start_poison:activate\n", encoding="utf-8")
        self.put("poison.start", "entrycheck_start_poison:activate\n")
        # Use the actual CLI and poison import paths. -S must suppress site startup.
        environment = dict(os.environ, PYTHONPATH=str(site), PYTHONUSERBASE=str(self.root))
        before = {str(p.relative_to(self.root)): p.read_bytes()
                  for p in self.root.rglob("*") if p.is_file()}
        result = self.cli("--json", ".", env=environment)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["target"]["root"], ".")
        self.assertFalse(marker.exists(), "Check before cleanup")
        self.assertEqual(before, {str(p.relative_to(self.root)): p.read_bytes()
                                  for p in self.root.rglob("*") if p.is_file()})


    def test_text_issues_include_code_and_fixed_selector_without_payload(self):
        secret = "SYNTHETIC_PRIVATE_TASK_LABEL"
        self.tasks([{"label": secret, "runOptions": {"runOn": secret}}])
        result = self.cli(str(self.root))
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stderr, b"")
        self.assertIn(b"issue: .vscode/tasks.json:/tasks/0/runOptions/runOn [invalid-configuration]", result.stdout)
        self.assertNotIn(secret.encode(), result.stdout)
        self.assertNotIn(b"Traceback", result.stdout)

    def test_json_output_survives_short_writes_and_flushes(self):
        class ShortWriter:
            def __init__(self):
                self.body = bytearray()
                self.flushed = False

            def write(self, value):
                count = min(3, len(value))
                self.body.extend(value[:count])
                return count

            def flush(self):
                self.flushed = True

        binary = ShortWriter()
        stream = type("Output", (), {"buffer": binary})()
        with patch.object(self.tool.sys, "stdout", stream):
            status = self.tool.main(["--json", str(self.root)])
        self.assertEqual(status, 0)
        self.assertTrue(binary.flushed)
        self.assertTrue(binary.body.endswith(b"\n"))
        self.assertNotIn(b"\r", binary.body)
        report = json.loads(binary.body)
        self.assertEqual(report["exitCode"], 0)
        self.assertTrue(report["coverage"]["complete"])
        self.assertEqual(report["target"]["root"], str(self.root))


    def test_output_failure_without_fileno_returns_three_and_closes_cleanup_fd(self):
        for failure in ("raise", "zero"):
            with self.subTest(failure=failure):
                class FailedWriter:
                    def write(self, value):
                        if failure == "raise":
                            raise OSError("SYNTHETIC_OUTPUT_FAILURE")
                        return 0

                    def flush(self):
                        raise AssertionError("Failed writes must not reach flush")

                stream = type("Output", (), {"buffer": FailedWriter()})()
                original_close = self.tool.os.close
                with patch.object(self.tool.sys, "stdout", stream), \
                        patch.object(self.tool.os, "close", wraps=original_close) as close:
                    status = self.tool.main(["--json", str(self.root)])
                self.assertEqual(status, 3)
                close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
