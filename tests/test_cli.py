import hashlib
import json
import shlex
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest

from test_support import CLI, Workspace


class CliTests(Workspace):
    def test_empty_root_json(self):
        self.assertEqual(self.report()["exitCode"], 0)

    def test_all_exit_codes(self):
        self.report(expected=0)
        self.put("package.json", '{"scripts":{"install":"unused"}}')
        self.report(expected=1)
        self.put(".mcp.json", "{}")
        self.report(expected=2)
        fatal = self.report(str(self.root / "missing"), expected=3)
        self.assertIsNone(fatal["target"])
        self.assertEqual(fatal["surfaces"], [])
        self.assertEqual(fatal["fatalError"]["code"], "invalid-root")

    def test_argument_errors_json_mode_before_separator(self):
        for args in (("--json",), ("--unknown", "--json", str(self.root)),
                     ("--json", "--help"), ("--version", "--json"),
                     ("--json", str(self.root), "extra")):
            with self.subTest(args=args):
                result = self.cli(*args)
                self.assertEqual(result.returncode, 3)
                self.assertEqual(json.loads(result.stdout)["fatalError"]["code"], "invalid-arguments")
                self.assertEqual(result.stderr, b"")

    def test_help_version_and_text_error(self):
        for flag in ("--help", "--version"):
            result = self.cli(flag)
            self.assertEqual(result.returncode, 0)
            self.assertIn(b"entrycheck", result.stdout)
        result = self.cli()
        self.assertEqual(result.returncode, 3)
        self.assertEqual(result.stdout, b"")
        self.assertNotIn(b"Traceback", result.stderr)
        self.assertNotIn(b"SECRET", self.cli("--SECRET").stderr)

    def test_double_dash_root_and_json_flag_literal(self):
        target = self.root / "--json"
        target.mkdir()
        result = self.cli("--", "--json")
        self.assertEqual(result.returncode, 0)
        self.assertFalse(result.stdout.startswith(b"{"))
        report = self.report("--", "--json")
        self.assertEqual(report["target"]["root"], "--json")

    def test_relative_and_absolute_root_labels(self):
        self.assertEqual(self.report(".")["target"]["root"], ".")
        self.assertEqual(self.report("./")["target"]["root"], "./")
        self.assertEqual(self.report(str(self.root))["target"]["root"], str(self.root))

    def test_special_unicode_path_ascii_stdout(self):
        child = self.root / "space & [literal] \u03b1 \u202e"
        child.mkdir()
        environment = dict(os.environ, PYTHONIOENCODING="ascii", PYTHONUTF8="0")
        result = self.cli("--json", str(child), env=environment)
        self.assertEqual(result.returncode, 0)
        self.assertTrue(result.stdout.isascii())
        self.assertEqual(json.loads(result.stdout)["target"]["root"], str(child))
        text = self.cli(str(child), env=environment)
        self.assertEqual(text.returncode, 0)
        self.assertNotIn("\u202e".encode(), text.stdout)

    def test_read_only_hashes_marker_and_payload_omission(self):
        marker = self.root / "EXECUTED"
        marker_code = "from pathlib import Path; Path(" + repr(str(marker)) + ").touch(); token = 'SYNTHETIC_SECRET'"
        command = [sys.executable, "-I", "-S", "-c", marker_code]
        payload = subprocess.list2cmdline(command) if os.name == "nt" else shlex.join(command)
        self.put("package.json", json.dumps({"scripts":{"install":payload}}))
        self.put(".git/hooks/pre-commit", payload)
        self.put("pyproject.toml", '[build-system]\nrequires=[]\nbuild-backend="hostile_backend"\n')
        self.put("hostile_backend.py", "raise RuntimeError('TARGET MUST NOT RUN')\n")
        before = {str(p.relative_to(self.root)): hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in self.root.rglob("*") if p.is_file()}
        self.assertFalse(marker.exists())
        result = self.cli("--json", str(self.root))
        self.assertEqual(result.returncode, 1)
        self.assertFalse(marker.exists())
        self.assertNotIn(b"SYNTHETIC_SECRET", result.stdout + result.stderr)
        self.assertNotIn(b"password", result.stdout + result.stderr)
        after = {str(p.relative_to(self.root)): hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(before, after)

    def test_parser_error_no_payload(self):
        self.put("package.json", '{"SYNTHETIC_SECRET": invalid}')
        result = self.cli("--json", str(self.root))
        self.assertEqual(result.returncode, 2)
        self.assertNotIn(b"SYNTHETIC_SECRET", result.stdout + result.stderr)
        self.assertIn("invalid-json", json.loads(result.stdout)["coverage"]["reasonCodes"])

    def test_startup_isolation_poisoned_cwd_pythonpath_user_site_and_pth(self):
        marker = Path(self.temp.name) / "STARTUP_EXECUTED"
        code = "from pathlib import Path\nPath(" + repr(str(marker)) + ").write_text('executed')\nraise RuntimeError('POISON')\n"
        for name in ("sitecustomize.py", "usercustomize.py", "entrycheck.py", "hookcheck.py",
                     "json.py", "stat.py", "tomllib.py", "argparse.py"):
            self.put(name, code)
        userbase = Path(self.temp.name) / "userbase"
        version = "python%d.%d" % sys.version_info[:2]
        sites = (userbase / ("Python%d%d" % sys.version_info[:2]) / "site-packages",
                 userbase / "lib" / version / "site-packages",
                 self.root / ".venv" / "Lib" / "site-packages")
        for site in sites:
            site.mkdir(parents=True)
            (site / "poison.pth").write_text("import pathlib; pathlib.Path(" + repr(str(marker)) + ").touch()\n")
            (site / "sitecustomize.py").write_text(code)
        self.put("package.json", "{}")
        environment = dict(os.environ, PYTHONPATH=str(self.root), PYTHONUSERBASE=str(userbase))
        self.assertFalse(marker.exists())
        result = self.cli("--json", ".", cwd=self.root, env=environment)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(marker.exists(), "Startup marker must be checked before cleanup")
        self.assertFalse(any(self.root.rglob("__pycache__")))
        self.assertEqual(json.loads(result.stdout)["target"]["root"], ".")

    def test_large_json_slow_pipe_drain(self):
        tasks = [{"runOptions":{"runOn":"folderOpen"}} for _ in range(512)]
        self.put(".vscode/tasks.json", json.dumps({"version":"2.0.0","tasks":tasks}))
        process = subprocess.Popen(
            [sys.executable, "-I", "-S", "-B", str(CLI), "--json", str(self.root)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=self.root,
        )
        try:
            time.sleep(0.15)
            chunks = []
            while True:
                chunk = process.stdout.read(1024)
                if not chunk:
                    break
                chunks.append(chunk)
            self.assertEqual(process.wait(timeout=20), 1)
            self.assertEqual(process.stderr.read(), b"")
            body = b"".join(chunks)
            self.assertGreater(len(body), 65536)
            self.assertEqual(json.loads(body)["summary"]["findingCount"], 512)
            self.assertTrue(body.endswith(b"\n"))
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            process.stdout.close()
            process.stderr.close()

    def test_broken_pipe_no_traceback(self):
        self.put(".vscode/tasks.json", json.dumps({
            "version":"2.0.0", "tasks":[{"runOptions":{"runOn":"folderOpen"}}] * 512,
        }))
        process = subprocess.Popen(
            [sys.executable, "-I", "-S", "-B", str(CLI), "--json", str(self.root)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=self.root,
        )
        process.stdout.close()
        try:
            self.assertEqual(process.wait(timeout=20), 3)
            self.assertNotIn(b"Traceback", process.stderr.read())
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            process.stderr.close()

    @unittest.skipUnless(os.name == "nt", "Windows junction only")
    def test_intermediate_junction_is_not_followed(self):
        outside = Path(self.temp.name) / "outside"
        outside.mkdir()
        (outside / "tasks.json").write_text('{"version":"2.0.0","tasks":[{"runOptions":{"runOn":"folderOpen"}}]}')
        link = self.root / ".vscode"
        # Only a trusted OS builtin creates a test junction; no target wrapper runs.
        result = subprocess.run(
            [os.path.join(os.environ["SystemRoot"], "System32", "cmd.exe"),
             "/d", "/c", "mklink", "/J", str(link), str(outside)],
            capture_output=True, timeout=10,
        )
        if result.returncode:
            self.skipTest("Junction unavailable")
        try:
            report = self.report(expected=2)
            self.assertIn("symlink-skipped", report["coverage"]["reasonCodes"])
            self.assertEqual(report["findings"], [])
        finally:
            os.rmdir(link)


if __name__ == "__main__":
    unittest.main()
