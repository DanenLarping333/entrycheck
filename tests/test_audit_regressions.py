import subprocess
import sys

from test_support import CLI, Workspace


class AuditRegressions(Workspace):
    def partial(self, path, content="{}"):
        target = self.put(path, content)
        report = self.report(expected=2)
        target.unlink()
        return report

    def test_presence_only_auto_execution_files(self):
        for path in ("setup.py", "binding.gyp", ".devcontainer/devcontainer.json",
                     ".devcontainer.json", ".vscode/mcp.json", ".claude/settings.local.json"):
            with self.subTest(path=path):
                report = self.partial(path)
                self.assertEqual([(i["code"], i["location"]["path"]) for i in report["issues"]],
                                 [("unsupported-surface", path)])

    def test_git_config_execution_keys_without_values(self):
        for config in ("[core]\n\tfsmonitor = SECRETCMD\n", "[core]\n\thooksPath = SECRETCMD\n",
                       "[CORE] sshCommand = SECRETCMD\n", "[include]\n\tpath = SECRETCMD\n",
                       '[includeIf "gitdir:x"]\n\tpath = SECRETCMD\n'):
            with self.subTest(config=config):
                report = self.partial(".git/config", config)
                self.assertEqual(report["issues"][0]["location"]["path"], ".git/config")
                self.assertNotIn("SECRETCMD", str(report))

    def test_benign_git_config_stays_clean(self):
        self.put(".git/config", "[core]\n\tbare = false\n\tfsmonitor = true\n\t; hooksPath = x\n[remote \"origin\"]\n\turl = x\n")
        self.assertEqual(self.report()["exitCode"], 0)

    def test_workspaces_are_partial(self):
        report = self.partial("package.json", '{"workspaces":["packages/*"]}')
        self.assertEqual(report["issues"][0]["location"]["selector"], "/workspaces")

    def test_server_side_hooks(self):
        for name in ("pre-receive", "update", "post-receive", "post-update", "push-to-checkout"):
            with self.subTest(name=name):
                target = self.put(".git/hooks/" + name, "x")
                self.assertEqual(self.report(expected=1)["findings"][0]["trigger"]["event"], "git:" + name)
                target.unlink()

    def test_bare_repository_layout_is_partial(self):
        self.put("HEAD", "ref: refs/heads/main\n")
        (self.root / "objects").mkdir()
        (self.root / "refs").mkdir()
        self.put("hooks/pre-receive", "x")
        self.assertEqual(self.report(expected=2)["issues"][0]["code"], "unsupported-surface")

    def test_missing_tomllib_is_fatal_not_review(self):
        code = ("import runpy,sys; sys.modules['tomllib']=None; sys.argv=['entrycheck','.'];"
                "runpy.run_path(%r, run_name='__main__')" % str(CLI))
        result = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", code],
                                cwd=self.root, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertIn(b"3.11", result.stderr)
