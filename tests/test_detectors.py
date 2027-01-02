import errno
import json
import os
from pathlib import Path
import stat
import unittest
from unittest.mock import patch

from test_support import Workspace, load_tool


class DetectorTests(Workspace):
    def setUp(self):
        super().setUp()
        self.tool = load_tool()

    def scan(self):
        return self.tool.scan(str(self.root))

    def codes(self, result):
        return {item["code"] for item in result["issues"]}

    def test_empty_root_and_envelope(self):
        result = self.scan()
        self.assertEqual(set(result), {
            "schemaVersion", "scopeVersion", "toolVersion", "target", "coverage",
            "surfaces", "summary", "findings", "issues", "fatalError", "exitCode",
        })
        self.assertEqual(result["schemaVersion"], 1)
        self.assertEqual(result["exitCode"], 0)
        self.assertEqual(result["summary"], {"findingCount": 0, "reviewRequiredCount": 0, "issueCount": 0})
        self.assertTrue(result["coverage"]["complete"])
        self.assertEqual(len(result["surfaces"]), 14)
        self.assertTrue(all(s["status"] == "absent" for s in result["surfaces"]))
        self.assertEqual(result["coverage"]["exclusions"], sorted(set(result["coverage"]["exclusions"])))

    def test_all_ten_lifecycle_keys(self):
        keys = [
            "preinstall", "install", "postinstall", "prepublish",
            "preprepare", "prepare", "postprepare",
            "predependencies", "dependencies", "postdependencies",
        ]
        self.put("package.json", json.dumps({"scripts": dict.fromkeys(keys, "SYNTHETIC_SECRET")}))
        result = self.scan()
        self.assertEqual(result["exitCode"], 1)
        self.assertEqual(len(result["findings"]), 10)
        self.assertEqual({f["location"]["selector"] for f in result["findings"]}, {"/scripts/" + k for k in keys})
        self.assertNotIn("SYNTHETIC_SECRET", json.dumps(result))
        self.assertTrue(all(f["activation"] == "conditional" and f["contentOmitted"] for f in result["findings"]))

    def test_dependencies_lifecycle_alone_triggers_finding(self):
        for key in ("predependencies", "dependencies", "postdependencies"):
            with self.subTest(key=key):
                self.put("package.json", json.dumps({"scripts": {key: "inert"}}))
                result = self.scan()
                self.assertEqual(result["exitCode"], 1)
                self.assertEqual([f["location"]["selector"] for f in result["findings"]], [f"/scripts/{key}"])

    def test_manual_scripts_empty_and_whitespace_ignored(self):
        self.put("package.json", '{"scripts":{"test":"exit 9","build":"bad","install":"  ","prepare":""}}')
        self.assertEqual(self.scan()["exitCode"], 0)

    def test_invalid_scripts_shape_and_value(self):
        for value in ([], None, "wrong", {"install": 3}, {"install": None}):
            with self.subTest(value=value):
                self.put("package.json", json.dumps({"scripts": value}))
                result = self.scan()
                self.assertEqual(result["exitCode"], 2)
                self.assertIn("invalid-configuration", self.codes(result))

    def test_invalid_json_top_level(self):
        for text in ("[]", "null", "7", '""', "", " "):
            with self.subTest(text=text):
                self.put("package.json", text)
                self.assertEqual(self.scan()["exitCode"], 2)

    def test_json_duplicate_nan_and_jsonc_not_allowed_in_package(self):
        for text, code in [
            ('{"scripts":{},"scripts":{}}', "duplicate-key"),
            ('{"x":NaN}', "invalid-json"),
            ('{"x":Infinity}', "invalid-json"),
            ('{"x":1e9999}', "invalid-json"),
            ('{/*comment*/"scripts":{}}', "invalid-json"),
            ('{"scripts":{},}', "invalid-json"),
        ]:
            with self.subTest(text=text):
                self.put("package.json", text)
                self.assertIn(code, self.codes(self.scan()))

    def test_jsonc_strings_comments_trailing_comma_and_dependency_only_task(self):
        self.put(".vscode/tasks.json", r'''{
          // https://example.invalid/comment
          "version": "2.0.0",
          "tasks": [
            {"label":"https://example.invalid/a/*not-comment*/",
             "dependsOn":["compile"],"runOptions":{"runOn":"folderOpen",},},
            {"command":"a \"quote\" \\ // literal","runOptions":{"runOn":"default"}},
          ],
        }''')
        result = self.scan()
        self.assertEqual(result["exitCode"], 1)
        self.assertEqual(len(result["findings"]), 1)
        item = result["findings"][0]
        self.assertEqual(item["location"]["selector"], "/tasks/0/runOptions/runOn")
        self.assertEqual(item["ruleId"], "vscode.folder-open-task")
        self.assertIn("workspace trust", " ".join(item["trigger"]["requiredConditions"]).lower())

    def test_invalid_jsonc(self):
        for text in ("{/*", "{'version':'2.0.0'}", "{,}", "[,]", '{"a":1,,}', '{"a":1,"a":2}'):
            with self.subTest(text=text):
                self.put(".vscode/tasks.json", text)
                self.assertEqual(self.scan()["exitCode"], 2)

    def test_tasks_shape_and_version(self):
        for data, code in [
            ({"version":"1.0","tasks":[]}, "unsupported-version"),
            ({"version":"2.0.0","tasks":{}}, "invalid-configuration"),
            ({"version":"2.0.0","tasks":[{"runOptions":[]} ]}, "invalid-configuration"),
            ({"version":"2.0.0","tasks":[False]}, "invalid-configuration"),
            ({"version":"2.0.0","tasks":[{"runOptions":{"runOn":17}}]}, "invalid-configuration"),
        ]:
            with self.subTest(data=data):
                self.put(".vscode/tasks.json", json.dumps(data))
                self.assertIn(code, self.codes(self.scan()))

    def test_invalid_task_collection_cannot_amplify_issues(self):
        self.put(".vscode/tasks.json", json.dumps({
            "version": "2.0.0", "tasks": [False] * 10000,
        }))
        self.put("package.json", '{"scripts":{"install":"unused"}}')
        result = self.scan()
        self.assertEqual(result["exitCode"], 2)
        self.assertEqual(len(result["issues"]), 1)
        self.assertEqual(result["issues"][0]["location"]["selector"], "/tasks/0")
        self.assertEqual(result["summary"]["reviewRequiredCount"], 1)

    def test_git_metadata_no_body_reads(self):
        expected_hooks = (
            "pre-commit", "prepare-commit-msg", "commit-msg", "post-commit",
            "pre-push", "post-checkout", "post-merge", "pre-rebase",
            "post-rewrite", "pre-merge-commit", "post-index-change",
            "reference-transaction", "applypatch-msg", "pre-applypatch",
            "post-applypatch", "pre-auto-gc",
        )
        for name in expected_hooks:
            self.put(".git/hooks/" + name, b"x")
        self.put(".git/hooks/not-in-scope", b"x")
        self.put(".git/hooks/pre-commit.sample", b"x")
        read = self.tool.Reader.read
        def guarded(reader, path):
            if path.startswith(".git/hooks/"):
                self.fail("Hook body read")
            return read(reader, path)
        with patch.object(self.tool.Reader, "read", new=guarded):
            result = self.scan()
        self.assertEqual(result["exitCode"], 1)
        self.assertEqual(len(result["findings"]), 16)
        self.assertTrue(all(f["confidence"] == "inferred" for f in result["findings"]))

    def test_empty_hook_and_sample_ignored(self):
        self.put(".git/hooks/pre-commit", b"")
        self.put(".git/hooks/pre-push.sample", b"x")
        self.assertEqual(self.scan()["exitCode"], 0)

    def test_directory_hook_partial_not_finding(self):
        (self.root / ".git/hooks/pre-commit").mkdir(parents=True)
        result = self.scan()
        self.assertIn("non-regular-entry", self.codes(result))
        self.assertEqual(result["findings"], [])

    def test_git_pointer_not_followed(self):
        self.put(".git", "gitdir: ../../outside")
        result = self.scan()
        self.assertIn("git-worktree-unresolved", self.codes(result))
        self.assertEqual(result["exitCode"], 2)

    def test_python_backend_notice_and_path_review(self):
        self.put("pyproject.toml", '[build-system]\nrequires = []\nbuild-backend = "vendor.backend"\n')
        notice = self.scan()
        self.assertEqual(notice["exitCode"], 0)
        self.assertEqual(notice["summary"]["findingCount"], 1)
        self.put("pyproject.toml", '[build-system]\nrequires = []\nbuild-backend = "vendor.backend"\nbackend-path = ["."]\n')
        result = self.scan()
        self.assertEqual(result["exitCode"], 1)
        self.assertEqual(len(result["findings"]), 2)

    def test_python_empty_paths_and_no_declared_backend(self):
        self.put("pyproject.toml", '[project]\nname = "example"\n')
        self.assertEqual(self.scan()["findings"], [])
        self.put("pyproject.toml", '[build-system]\nrequires=[]\nbackend-path=[]\n')
        self.assertEqual(self.scan()["exitCode"], 0)

    def test_python_invalid_fields_and_missing_backend_for_path(self):
        for body in ('requires="wrong"', 'requires=[1]', 'requires=[]\nbuild-backend=3',
                     'requires=[]\nbackend-path="."',
                     'requires=[]\nbackend-path=["."]', 'build-backend="a.b"'):
            with self.subTest(body=body):
                self.put("pyproject.toml", "[build-system]\n" + body + "\n")
                self.assertIn("invalid-configuration", self.codes(self.scan()))

    def test_large_toml_integer_is_partial_not_internal_fatal(self):
        self.put("pyproject.toml", "large = " + "9" * 5000)
        report, _, _ = self.tool.run(["--json", str(self.root)])
        self.assertEqual(report["exitCode"], 2)
        self.assertIn("invalid-toml", self.codes(report))

    def test_partial_read_failure_counts_consumed_bytes(self):
        self.put("package.json", b'{"x":0}')
        reader = self.tool.Reader(self.root)
        real = self.tool.os.read
        calls = 0
        def interrupted(fd, count):
            nonlocal calls
            calls += 1
            if calls == 1:
                return real(fd, min(count, 2))
            raise OSError(errno.EIO, "SYNTHETIC_SECRET")
        with patch.object(self.tool.os, "read", side_effect=interrupted):
            with self.assertRaises(self.tool.ScanIssue) as raised:
                reader.read("package.json")
        self.assertEqual(raised.exception.code, "read-failed")
        self.assertEqual(reader.total, 2)

    def test_file_growth_is_partial_and_prefix_is_not_parsed(self):
        target = self.put("package.json", "{}")
        real = self.tool.os.read
        def growing(fd, count):
            chunk = real(fd, count)
            with target.open("ab") as writer:
                writer.write(b" changed")
            return chunk
        with patch.object(self.tool.os, "read", side_effect=growing):
            result = self.scan()
        self.assertIn("filesystem-changed", self.codes(result))
        self.assertEqual(result["exitCode"], 2)

    def test_toml_duplicate_is_invalid_toml(self):
        self.put("pyproject.toml", "x=1\nx=2")
        self.assertIn("invalid-toml", self.codes(self.scan()))

    def test_presence_only_does_not_read_payload(self):
        for path in (".mcp.json", ".claude/settings.json", ".codex/hooks.json"):
            self.put(path, b"\xffSYNTHETIC_SECRET")
        read = self.tool.Reader.read
        def guarded(reader, path):
            if path in (".mcp.json", ".claude/settings.json", ".codex/hooks.json"):
                self.fail("Presence body read")
            return read(reader, path)
        with patch.object(self.tool.Reader, "read", new=guarded):
            result = self.scan()
        self.assertEqual(result["exitCode"], 2)
        self.assertEqual(len(result["issues"]), 3)
        self.assertEqual(self.codes(result), {"unsupported-surface"})
        self.assertNotIn("SYNTHETIC_SECRET", json.dumps(result))

    def test_encoding_utf8_bom_supported_and_invalid_rejected(self):
        self.put("package.json", b"\xef\xbb\xbf{}")
        self.assertEqual(self.scan()["exitCode"], 0)
        for body in (b"\xff\xfe{\x00}", b"\xff", b"\xef\xbb\xbf\xef\xbb\xbf{}"):
            with self.subTest(body=body):
                self.put("package.json", body)
                self.assertEqual(self.scan()["exitCode"], 2)

    def test_nesting_exact_64_and_65_limit(self):
        self.put("package.json", '{"x":' + "[" * 63 + "0" + "]" * 63 + "}")
        self.assertEqual(self.scan()["exitCode"], 0)
        self.put("package.json", '{"x":' + "[" * 64 + "0" + "]" * 64 + "}")
        self.assertIn("nesting-limit", self.codes(self.scan()))

    def test_nesting_brackets_in_strings_do_not_count(self):
        self.put("package.json", json.dumps({"x": "[" * 100}))
        self.assertEqual(self.scan()["exitCode"], 0)

    def test_file_limit_exact_and_one_above(self):
        maximum = self.tool.MAX_FILE_BYTES
        self.put("package.json", b"{}" + b" " * (maximum - 2))
        self.assertEqual(self.scan()["exitCode"], 0)
        self.put("package.json", b"{}" + b" " * (maximum - 1))
        self.assertIn("file-too-large", self.codes(self.scan()))

    def test_total_budget_exact_and_over(self):
        self.put("package.json", b"{}" + b" " * (self.tool.MAX_FILE_BYTES - 2))
        tasks = b'{"version":"2.0.0","tasks":[]}'
        self.put(".vscode/tasks.json", tasks + b" " * (self.tool.MAX_FILE_BYTES - len(tasks)))
        self.assertEqual(self.scan()["exitCode"], 0)
        self.put("pyproject.toml", b"#")
        result = self.scan()
        self.assertIn("total-read-limit", self.codes(result))
        self.assertEqual(result["exitCode"], 2)

    def test_finding_limit_keeps_partial_and_stable_ids(self):
        tasks = [{"runOptions":{"runOn":"folderOpen"}} for _ in range(513)]
        self.put(".vscode/tasks.json", json.dumps({"version":"2.0.0","tasks":tasks}))
        result = self.scan()
        self.assertEqual(len(result["findings"]), 512)
        self.assertIn("finding-limit", self.codes(result))
        self.assertEqual(result["exitCode"], 2)
        self.assertEqual([f["id"] for f in result["findings"]], ["f" + str(i) for i in range(1, 513)])

    def test_partial_overrides_finding_and_retains_other_surface(self):
        self.put("package.json", '{"scripts":{"install":"secret"}}')
        self.put("pyproject.toml", "invalid TOML !!!")
        result = self.scan()
        self.assertEqual(result["exitCode"], 2)
        self.assertEqual(result["summary"]["reviewRequiredCount"], 1)

    def test_permission_error_is_partial_not_absent(self):
        real = self.tool.os.lstat
        def denied(path, *args, **kwargs):
            if str(path).endswith("package.json"):
                raise PermissionError(errno.EACCES, "SYNTHETIC_SECRET")
            return real(path, *args, **kwargs)
        with patch.object(self.tool.os, "lstat", side_effect=denied):
            result = self.scan()
        self.assertIn("access-denied", self.codes(result))
        self.assertEqual(result["exitCode"], 2)
        self.assertNotIn("SYNTHETIC_SECRET", json.dumps(result))

    def test_cross_api_ctime_difference_is_not_a_file_change(self):
        # Windows lstat and descriptor stat can expose different ctime epochs.
        from types import SimpleNamespace
        self.put("package.json", "{}")
        real = self.tool.os.fstat
        def descriptor_stat(fd):
            info = real(fd)
            return SimpleNamespace(**{
                key: getattr(info, key) + (1000000 if key == "st_ctime_ns" else 0)
                for key in ("st_dev", "st_ino", "st_mode", "st_size", "st_mtime_ns", "st_ctime_ns")
            })
        with patch.object(self.tool.os, "fstat", side_effect=descriptor_stat):
            self.assertEqual(self.tool.Reader(self.root).read("package.json"), b"{}")

    def test_fstat_identity_change(self):
        self.put("package.json", "{}")
        real = self.tool.os.fstat
        def changed(fd):
            old = real(fd)
            fields = list(old)
            fields[1] += 1
            return os.stat_result(fields)
        with patch.object(self.tool.os, "fstat", side_effect=changed):
            result = self.scan()
        self.assertIn("filesystem-changed", self.codes(result))

    def test_windows_reparse_attribute_is_rejected_before_open(self):
        class Reparse:
            st_mode = stat.S_IFREG | 0o644
            st_file_attributes = 0x400
        with patch.object(self.tool.os, "lstat", return_value=Reparse()):
            reader = self.tool.Reader(self.root)
            with self.assertRaises(self.tool.ScanIssue) as raised:
                reader.probe("package.json")
        self.assertEqual(raised.exception.code, "symlink-skipped")

    def test_lexical_network_and_device_roots_rejected_before_syscall(self):
        for root in (r"\\server\share", r"\\?\C:\long", r"\\.\NUL", "//server/share"):
            with self.subTest(root=root), patch.object(self.tool.os, "lstat", side_effect=AssertionError("probe")):
                self.assertEqual(self.tool.scan(root)["fatalError"]["code"], "invalid-root")

    def test_internal_exception_not_swallowed(self):
        with patch.object(self.tool, "scan", side_effect=RuntimeError("SYNTHETIC_SECRET")):
            report, json_mode, special = self.tool.run(["--json", str(self.root)])
        self.assertEqual(report["exitCode"], 3)
        self.assertEqual(report["fatalError"]["code"], "internal-error")
        self.assertNotIn("SYNTHETIC_SECRET", json.dumps(report))

    def test_json_pointer_escape_helper(self):
        self.assertEqual(self.tool.pointer("a~/b"), "a~0~1b")

    def test_symlink_file_outside_not_read(self):
        outside = Path(self.temp.name) / "outside.json"
        outside.write_text('{"scripts":{"install":"SYNTHETIC_SECRET"}}', encoding="utf-8")
        try:
            os.symlink(outside, self.root / "package.json")
        except OSError as error:
            self.skipTest("File symlink unavailable: " + str(error.errno))
        result = self.scan()
        self.assertIn("symlink-skipped", self.codes(result))
        self.assertEqual(result["findings"], [])

    @unittest.skipUnless(hasattr(os, "mkfifo"), "POSIX FIFO only")
    def test_fifo_not_opened(self):
        os.mkfifo(self.root / "package.json")
        result = self.scan()
        self.assertIn("non-regular-entry", self.codes(result))

    def test_determinism_summary_and_issue_references(self):
        self.put("package.json", '{"scripts":{"prepare":"a","install":"a"}}')
        self.put(".mcp.json", "{}")
        first = self.scan()
        self.assertEqual(first, self.scan())
        self.assertEqual(first["summary"]["findingCount"], len(first["findings"]))
        issues = {i["id"] for i in first["issues"]}
        for surface in first["surfaces"]:
            self.assertTrue(set(surface["issueIds"]) <= issues)
        self.assertEqual(first["coverage"]["reasonCodes"], sorted(self.codes(first)))


if __name__ == "__main__":
    unittest.main()
