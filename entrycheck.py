#!/usr/bin/env python3
"""Read-only inventory of selected repository execution declarations.

Run with a trusted Python 3.11+ interpreter: python -I -S -B entrycheck.py ROOT.
Target files are data. No target executable, module, hook, or server is run.
"""

import json
import math
import os
from pathlib import Path
import stat
import sys

try:
    import tomllib
except ImportError:
    # Exit 3 (fatal), never 1, which means "review required".
    sys.stderr.write("entrycheck requires Python 3.11 or newer.\n")
    raise SystemExit(3) from None

VERSION = "0.1.0"
MAX_FILE_BYTES = 1024 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024
MAX_DEPTH = 64
MAX_FINDINGS = 512
HOOKS = (
    "pre-commit", "prepare-commit-msg", "commit-msg", "post-commit",
    "pre-push", "post-checkout", "post-merge", "pre-rebase",
    "post-rewrite", "pre-merge-commit", "post-index-change",
    "reference-transaction", "applypatch-msg", "pre-applypatch",
    "post-applypatch", "pre-auto-gc",
    "pre-receive", "update", "post-receive", "post-update",
    "push-to-checkout", "proc-receive", "sendemail-validate",
    "fsmonitor-watchman",
)
# git config keys that make ordinary git commands run a chosen program or
# pull in more configuration. Values are never reported.
GIT_EXEC_KEYS = {"core.hookspath", "core.fsmonitor", "core.sshcommand"}
BOOLEAN_VALUES = {"", "true", "false", "yes", "no", "on", "off", "0", "1"}
LIFECYCLES = (
    "preinstall", "install", "postinstall", "prepublish",
    "preprepare", "prepare", "postprepare",
    "predependencies", "dependencies", "postdependencies",
)
SURFACES = (
    ("npm-lifecycle", "package.json"),
    ("vscode-folder-open", ".vscode/tasks.json"),
    ("git-default-hooks", ".git/hooks"),
    ("python-build-system", "pyproject.toml"),
    ("mcp-config-presence", ".mcp.json"),
    ("claude-hooks-presence", ".claude/settings.json"),
    ("codex-hooks-presence", ".codex/hooks.json"),
    ("python-setup-script-presence", "setup.py"),
    ("npm-native-build-presence", "binding.gyp"),
    ("devcontainer-presence", ".devcontainer/devcontainer.json"),
    ("devcontainer-root-presence", ".devcontainer.json"),
    ("vscode-mcp-presence", ".vscode/mcp.json"),
    ("claude-local-settings-presence", ".claude/settings.local.json"),
    ("git-config-execution-keys", ".git/config"),
)
EXCLUSIONS = sorted((
    "agent-config-semantics", "dependencies-and-workspaces",
    "effective-git-configuration", "implicit-build-hooks",
    "referenced-code-and-command-resolution", "user-and-system-config",
))
ISSUE_MESSAGES = {
    "access-denied": "Access to an in-scope entry was denied.",
    "read-failed": "An in-scope entry could not be inspected.",
    "filesystem-changed": "The entry changed during inspection.",
    "invalid-json": "The file is not supported strict JSON.",
    "invalid-jsonc": "The file is not supported JSONC.",
    "invalid-toml": "The file is not supported TOML.",
    "invalid-configuration": "An in-scope configuration field has an invalid shape.",
    "duplicate-key": "A JSON object contains duplicate keys.",
    "invalid-encoding": "The file is not valid UTF-8.",
    "unsupported-encoding": "The encoding is outside the supported UTF-8 subset.",
    "unsupported-version": "The declared configuration version is unsupported.",
    "unsupported-surface": "A configuration surface is present but its semantics are not inspected.",
    "symlink-skipped": "A symbolic link or reparse point was not followed.",
    "non-regular-entry": "An in-scope entry has an unsupported filesystem type.",
    "external-path-skipped": "The entry is outside the supported boundary.",
    "git-worktree-unresolved": "Git indirection is not resolved in this version.",
    "file-too-large": "The per-file read limit would be exceeded.",
    "total-read-limit": "The total read budget would be exceeded.",
    "nesting-limit": "The JSON nesting limit was exceeded.",
    "finding-limit": "The finding limit was exceeded; results are incomplete.",
}
RULES = {
    "npm.lifecycle-command": (
        "review-required", "declared", "npm:install-or-ci",
        ["matching npm operation", "lifecycle execution enabled",
         "applicable npm version and dependency context"],
        "An install-related lifecycle command is configured; its content is omitted.",
    ),
    "vscode.folder-open-task": (
        "review-required", "declared", "vscode:folder-open",
        ["automatic tasks allowed", "workspace trust and user approval",
         "matching task configuration and VS Code version"],
        "A folder-open task is declared; its content is omitted.",
    ),
    "git.default-hook-candidate": (
        "review-required", "inferred", None,
        ["matching Git operation", "default hook path is effective",
         "applicable host executable rules and permissions"],
        "A non-empty default hook candidate exists; its content is not read.",
    ),
    "python.build-backend-declaration": (
        "notice", "declared", "python:build-backend-load",
        ["matching build frontend operation", "backend loading enabled by frontend"],
        "A build backend is declared; its content is omitted.",
    ),
    "python.backend-path": (
        "review-required", "declared", "python:build-backend-load",
        ["matching build frontend operation", "in-tree backend loading by frontend"],
        "An in-tree backend path is declared; referenced code is not inspected.",
    ),
}


class ScanIssue(Exception):
    def __init__(self, code, path=None):
        super().__init__(code)
        self.code = code
        self.path = path


def pointer(value):
    return value.replace("~", "~0").replace("/", "~1")


def location(path, kind="file", selector=None):
    return {"path": path, "kind": kind, "selector": selector, "line": None}


def is_link(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & 0x400
    )


def identity(info):
    # Cross-API ctime differs on Windows; compare it only within the same API.
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size,
            info.st_mtime_ns)


def unsafe_root(value):
    # Reject network/device spellings before any filesystem probe.
    normalized = value.replace("\\", "/")
    if normalized.startswith("//"):
        return True
    if os.name == "nt":
        # A rooted path without a drive otherwise inherits the process drive.
        if normalized.startswith("/"):
            return True
        for part in normalized.split("/"):
            stem = part.rstrip(" .").split(".", 1)[0].upper()
            if stem in {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}:
                return True
            if stem in {"COM" + digit for digit in "123456789\u00b9\u00b2\u00b3"}:
                return True
            if stem in {"LPT" + digit for digit in "123456789\u00b9\u00b2\u00b3"}:
                return True
        # Only a drive separator at index 1 is permitted, never an ADS suffix.
        if ":" in normalized[2:] or (":" in normalized and not (
                len(normalized) >= 3 and normalized[0] in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
                and normalized[1] == ":" and normalized[2] == "/")):
            return True
    return False


class Reader:
    """Fixed-path, bounded reads with best-effort link and race checks.

    This is not an atomic snapshot or a hostile-kernel filesystem sandbox.
    Explicit root aliases are resolved once by scan(); child links are skipped.
    """
    def __init__(self, root):
        self.root = Path(root)
        self.total = 0

    def probe(self, relative):
        parts = relative.split("/")
        if not parts or any(p in {"", ".", ".."} for p in parts):
            raise ScanIssue("external-path-skipped")
        current = self.root
        for index, part in enumerate(parts):
            current = current / part
            component = "/".join(parts[:index + 1])
            try:
                info = os.lstat(current)
            except FileNotFoundError:
                return None
            except PermissionError:
                raise ScanIssue("access-denied", component) from None
            except OSError:
                raise ScanIssue("read-failed", component) from None
            if is_link(info):
                raise ScanIssue("symlink-skipped", component)
            if index < len(parts) - 1 and not stat.S_ISDIR(info.st_mode):
                raise ScanIssue("non-regular-entry", component)
        return info

    def read(self, relative):
        before = self.probe(relative)
        if before is None:
            return None
        if not stat.S_ISREG(before.st_mode):
            raise ScanIssue("non-regular-entry")
        if before.st_size > MAX_FILE_BYTES:
            raise ScanIssue("file-too-large")
        if before.st_size > MAX_TOTAL_BYTES - self.total:
            raise ScanIssue("total-read-limit")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
        flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        try:
            descriptor = os.open(self.root / relative, flags)
            try:
                opened = os.fstat(descriptor)
                if not stat.S_ISREG(opened.st_mode) or identity(opened) != identity(before):
                    raise ScanIssue("filesystem-changed")
                remaining = before.st_size
                chunks = []
                while remaining:
                    chunk = os.read(descriptor, min(65536, remaining))
                    if not chunk:
                        raise ScanIssue("filesystem-changed")
                    self.total += len(chunk)
                    remaining -= len(chunk)
                    chunks.append(chunk)
                after = os.fstat(descriptor)
                # Recheck intermediate components as well as descriptor identity.
                named = self.probe(relative)
                if (named is None or identity(after) != identity(before)
                        or identity(named) != identity(before)
                        or after.st_ctime_ns != opened.st_ctime_ns
                        or named.st_ctime_ns != before.st_ctime_ns):
                    raise ScanIssue("filesystem-changed")
                return b"".join(chunks)
            finally:
                os.close(descriptor)
        except ScanIssue:
            raise
        except PermissionError:
            raise ScanIssue("access-denied") from None
        except FileNotFoundError:
            raise ScanIssue("filesystem-changed") from None
        except OSError:
            raise ScanIssue("read-failed") from None


def decode(body):
    if body.startswith((b"\xff\xfe", b"\xfe\xff", b"\x00\x00\xfe\xff")):
        raise ScanIssue("unsupported-encoding")
    if body.startswith(b"\xef\xbb\xbf"):
        body = body[3:]
    if body.startswith(b"\xef\xbb\xbf"):
        raise ScanIssue("unsupported-encoding")
    try:
        return body.decode("utf-8")
    except UnicodeError:
        raise ScanIssue("invalid-encoding") from None


def strip_jsonc(text):
    """Replace comments with whitespace, preserving strings and token boundaries."""
    out = []
    index = 0
    quoted = False
    while index < len(text):
        char = text[index]
        if quoted:
            out.append(char)
            index += 1
            if char == "\\" and index < len(text):
                out.append(text[index])
                index += 1
            elif char == '"':
                quoted = False
            continue
        if char == '"':
            quoted = True
            out.append(char)
            index += 1
        elif text.startswith("//", index):
            end = index + 2
            while end < len(text) and text[end] not in "\r\n":
                end += 1
            out.append(" " * (end - index))
            index = end
        elif text.startswith("/*", index):
            end = text.find("*/", index + 2)
            if end < 0:
                raise ScanIssue("invalid-jsonc")
            end += 2
            out.append("".join(c if c in "\r\n" else " " for c in text[index:end]))
            index = end
        else:
            out.append(char)
            index += 1
    clean = "".join(out)
    out = []
    quoted = False
    index = 0
    previous = ""
    while index < len(clean):
        char = clean[index]
        if quoted:
            out.append(char)
            index += 1
            if char == "\\" and index < len(clean):
                out.append(clean[index])
                index += 1
            elif char == '"':
                quoted = False
                previous = '"'
            continue
        if char == '"':
            quoted = True
        if char == ",":
            look = index + 1
            while look < len(clean) and clean[look] in " \t\r\n":
                look += 1
            if (look < len(clean) and clean[look] in "]}"
                    and previous and previous not in "[{,:"):
                out.append(" ")
                index += 1
                continue
        out.append(char)
        if char not in " \t\r\n":
            previous = char
        index += 1
    return "".join(out)


def parse_json(text, jsonc=False):
    if jsonc:
        text = strip_jsonc(text)
    quoted = False
    escaped = False
    depth = 0
    for char in text:
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char in "[{":
            depth += 1
            if depth > MAX_DEPTH:
                raise ScanIssue("nesting-limit")
        elif char in "]}":
            depth -= 1
            if depth < 0:
                raise ScanIssue("invalid-jsonc" if jsonc else "invalid-json")

    def object_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ScanIssue("duplicate-key")
            result[key] = value
        return result

    def reject_constant(value):
        raise ValueError("Non-finite value")

    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("Non-finite value")
        return number

    try:
        return json.loads(text, object_pairs_hook=object_pairs,
                          parse_constant=reject_constant, parse_float=finite_float)
    except ScanIssue:
        raise
    except (ValueError, RecursionError):
        raise ScanIssue("invalid-jsonc" if jsonc else "invalid-json") from None


def git_config_runs_code(text):
    """Line-based, conservative check; does not resolve includes."""
    section = ""
    for line in text.split("\n"):
        line = line.strip()
        if line.startswith("["):
            header, _, line = line[1:].partition("]")
            section = header.split('"', 1)[0].strip().lower()
            if section.startswith("include"):
                return True
            line = line.strip()
        if not line or line[0] in "#;":
            continue
        name, _, value = line.partition("=")
        key = section + "." + name.strip().lower()
        if key not in GIT_EXEC_KEYS:
            continue
        value = value.strip().strip('"').lower()
        if key != "core.fsmonitor" or value not in BOOLEAN_VALUES:
            return True
    return False


def base_report(target=None):
    return {
        "schemaVersion": 1, "scopeVersion": "0.1", "toolVersion": VERSION,
        "target": None if target is None else {"root": target},
        "coverage": {"complete": False, "reasonCodes": [], "exclusions": list(EXCLUSIONS)},
        "surfaces": [], "summary": {"findingCount": 0, "reviewRequiredCount": 0, "issueCount": 0},
        "findings": [], "issues": [], "fatalError": None, "exitCode": 3,
    }


def fatal(code, stage):
    result = base_report()
    result["fatalError"] = {
        "code": code, "stage": stage,
        "message": {
            "invalid-arguments": "Invalid arguments. Use entrycheck --help.",
            "invalid-root": "An existing supported local directory is required.",
            "internal-error": "Inspection failed unexpectedly; no valid scan report is available.",
        }[code],
    }
    result["coverage"]["reasonCodes"] = [code]
    return result


class Inspector:
    def __init__(self, reader, label):
        self.reader = reader
        self.result = base_report(label)
        self.surface = None
        self.finding_keys = set()
        self.issue_keys = set()

    def issue(self, code, path, kind="file", selector=None):
        surface_id = self.surface["id"]
        key = (surface_id, path, kind, selector, code)
        if key in self.issue_keys:
            return
        self.issue_keys.add(key)
        self.result["issues"].append({
            "id": "", "code": code, "surfaceId": surface_id,
            "location": location(path, kind, selector), "message": ISSUE_MESSAGES[code],
        })
        if code.startswith("unsupported-"):
            status = "unsupported"
        elif code in {"symlink-skipped", "non-regular-entry", "external-path-skipped"}:
            status = "skipped"
        else:
            status = "partial"
        # Keep any prior incomplete status, never reset it to scanned/absent.
        if self.surface["status"] in {"scanned", "absent"}:
            self.surface["status"] = status

    def finding(self, rule, path, kind, selector, event=None):
        level, confidence, default_event, conditions, message = RULES[rule]
        event = event or default_event
        key = (rule, path, selector, event)
        if key in self.finding_keys:
            return
        if len(self.result["findings"]) >= MAX_FINDINGS:
            self.issue("finding-limit", path)
            return
        self.finding_keys.add(key)
        self.result["findings"].append({
            "id": "", "ruleId": rule, "surfaceId": self.surface["id"],
            "location": location(path, kind, selector),
            "trigger": {"event": event, "requiredConditions": list(conditions)},
            "reviewLevel": level, "confidence": confidence, "activation": "conditional",
            "message": message, "contentOmitted": True,
        })

    def npm(self, data, path):
        if data.get("workspaces"):
            # Member manifests can declare lifecycle scripts; they are not walked.
            self.issue("unsupported-surface", path, "json-pointer", "/workspaces")
        if "scripts" not in data:
            return
        scripts = data["scripts"]
        if not isinstance(scripts, dict):
            self.issue("invalid-configuration", path, "json-pointer", "/scripts")
            return
        # Validate all script values without echoing attacker-controlled key names.
        if any(not isinstance(value, str) for value in scripts.values()):
            self.issue("invalid-configuration", path, "json-pointer", "/scripts")
        for name in LIFECYCLES:
            command = scripts.get(name)
            if isinstance(command, str) and command.strip():
                self.finding("npm.lifecycle-command", path, "json-pointer",
                             "/scripts/" + pointer(name))

    def vscode(self, data, path):
        if data.get("version") != "2.0.0":
            self.issue("unsupported-version", path, "json-pointer", "/version")
            return
        malformed = False
        unsupported = False

        def invalid(selector):
            nonlocal malformed
            # Keep the first malformed-task diagnostic, but inspect siblings.
            if not malformed:
                self.issue("invalid-configuration", path, "json-pointer", selector)
                malformed = True

        def unknown(selector):
            nonlocal unsupported
            # A fixed budget also applies to unsupported OS-variant diagnostics.
            if not unsupported:
                self.issue("unsupported-surface", path, "json-pointer", selector)
                unsupported = True

        def variants(value, selector):
            for platform in ("windows", "osx", "linux"):
                if platform not in value:
                    continue
                block = value[platform]
                where = selector + "/" + platform
                if not isinstance(block, dict):
                    invalid(where)
                elif "runOptions" in block or "tasks" in block:
                    # Do not infer runtime behavior from unverified variants.
                    unknown(where)

        variants(data, "")
        if "runOptions" in data:
            unknown("/runOptions")
        tasks = data.get("tasks")
        if not isinstance(tasks, list):
            invalid("/tasks")
            return
        for index, task in enumerate(tasks):
            selector = "/tasks/" + str(index)
            if not isinstance(task, dict):
                invalid(selector)
                continue
            variants(task, selector)
            if "runOptions" not in task:
                continue
            options = task["runOptions"]
            if not isinstance(options, dict):
                invalid(selector + "/runOptions")
                continue
            run_on = options.get("runOn", "default")
            if not isinstance(run_on, str) or run_on not in {"default", "folderOpen"}:
                invalid(selector + "/runOptions/runOn")
            elif run_on == "folderOpen":
                self.finding("vscode.folder-open-task", path, "json-pointer",
                             selector + "/runOptions/runOn")

    def python(self, data, path):
        if "build-system" not in data:
            return
        build = data["build-system"]
        if not isinstance(build, dict):
            self.issue("invalid-configuration", path, "toml-key", "build-system")
            return
        requires = build.get("requires")
        if not isinstance(requires, list) or any(not isinstance(x, str) for x in requires):
            self.issue("invalid-configuration", path, "toml-key", "build-system.requires")
        backend = build.get("build-backend")
        valid_backend = isinstance(backend, str) and bool(backend.strip())
        if "build-backend" in build:
            if valid_backend:
                self.finding("python.build-backend-declaration", path, "toml-key",
                             "build-system.build-backend")
            else:
                self.issue("invalid-configuration", path, "toml-key", "build-system.build-backend")
        if "backend-path" not in build:
            return
        paths = build["backend-path"]
        if not isinstance(paths, list) or any(not isinstance(x, str) or not x.strip() for x in paths):
            self.issue("invalid-configuration", path, "toml-key", "build-system.backend-path")
        elif paths:
            if not valid_backend:
                # Freeze the previously open shape case: do not invent an implicit backend.
                self.issue("invalid-configuration", path, "toml-key", "build-system.backend-path")
            else:
                self.finding("python.backend-path", path, "toml-key", "build-system.backend-path")

    def config(self, path, parser, detector):
        body = self.reader.read(path)
        if body is None:
            self.surface["status"] = "absent"
            return
        text = decode(body)
        if parser == "toml":
            try:
                data = tomllib.loads(text)
            except (ValueError, RecursionError):
                raise ScanIssue("invalid-toml") from None
        else:
            data = parse_json(text, jsonc=parser == "jsonc")
        if not isinstance(data, dict):
            self.issue("invalid-configuration", path)
            return
        detector(data, path)

    def git(self, path):
        git = self.reader.probe(".git")
        if git is None:
            if all(self.reader.probe(name) is not None for name in ("HEAD", "objects", "refs")):
                # Bare repository layout: its hooks and config are not inspected.
                self.issue("unsupported-surface", "HEAD")
                return
            self.surface["status"] = "absent"
            return
        if stat.S_ISREG(git.st_mode):
            self.issue("git-worktree-unresolved", ".git")
            return
        if not stat.S_ISDIR(git.st_mode):
            self.issue("non-regular-entry", ".git")
            return
        if self.reader.probe(".git/commondir") is not None:
            self.issue("git-worktree-unresolved", ".git/commondir")
            return
        hooks = self.reader.probe(path)
        if hooks is None:
            self.surface["status"] = "absent"
            return
        if not stat.S_ISDIR(hooks.st_mode):
            self.issue("non-regular-entry", path)
            return
        for name in HOOKS:
            hook = path + "/" + name
            try:
                info = self.reader.probe(hook)
                if info is not None:
                    if not stat.S_ISREG(info.st_mode):
                        self.issue("non-regular-entry", hook)
                    elif info.st_size > 0:
                        self.finding("git.default-hook-candidate", hook, "file", None,
                                     event="git:" + name)
            except ScanIssue as error:
                self.issue(error.code, error.path or hook)

    def git_config(self, path):
        git = self.reader.probe(".git")
        if git is None or not stat.S_ISDIR(git.st_mode):
            # The git-default-hooks surface already reports indirection.
            self.surface["status"] = "absent"
            return
        body = self.reader.read(path)
        if body is None:
            self.surface["status"] = "absent"
        elif git_config_runs_code(decode(body)):
            self.issue("unsupported-surface", path)

    def inspect(self):
        for index, (surface_id, path) in enumerate(SURFACES):
            self.surface = {"id": surface_id, "status": "scanned",
                            "paths": [path], "issueIds": []}
            self.result["surfaces"].append(self.surface)
            try:
                if index == 0:
                    self.config(path, "json", self.npm)
                elif index == 1:
                    self.config(path, "jsonc", self.vscode)
                elif index == 2:
                    self.git(path)
                elif index == 3:
                    self.config(path, "toml", self.python)
                elif surface_id == "git-config-execution-keys":
                    self.git_config(path)
                else:
                    info = self.reader.probe(path)
                    if info is None:
                        self.surface["status"] = "absent"
                    elif not stat.S_ISREG(info.st_mode):
                        self.issue("non-regular-entry", path)
                    else:
                        self.issue("unsupported-surface", path)
            except ScanIssue as error:
                self.issue(error.code, error.path or path)
        return self.finish()

    def finish(self):
        result = self.result
        result["findings"].sort(key=lambda f: (
            f["location"]["path"], f["location"]["selector"] or "",
            f["ruleId"], f["trigger"]["event"],
        ))
        result["issues"].sort(key=lambda i: (
            i["surfaceId"], i["location"]["path"], i["code"],
            i["location"]["selector"] or "",
        ))
        for index, finding in enumerate(result["findings"], 1):
            finding["id"] = "f" + str(index)
        for index, issue in enumerate(result["issues"], 1):
            issue["id"] = "i" + str(index)
        for surface in result["surfaces"]:
            surface["issueIds"] = [i["id"] for i in result["issues"]
                                   if i["surfaceId"] == surface["id"]]
        reviews = sum(f["reviewLevel"] == "review-required" for f in result["findings"])
        result["summary"] = {
            "findingCount": len(result["findings"]), "reviewRequiredCount": reviews,
            "issueCount": len(result["issues"]),
        }
        result["coverage"]["complete"] = not result["issues"]
        result["coverage"]["reasonCodes"] = sorted({i["code"] for i in result["issues"]})
        result["exitCode"] = 2 if result["issues"] else (1 if reviews else 0)
        return result


def scan(root_label):
    if not isinstance(root_label, str) or not root_label or "\x00" in root_label or unsafe_root(root_label):
        return fatal("invalid-root", "root")
    try:
        root = Path(root_label).resolve(strict=True)
        if unsafe_root(str(root)) or not root.is_dir():
            return fatal("invalid-root", "root")
    except (OSError, ValueError, RuntimeError):
        return fatal("invalid-root", "root")
    return Inspector(Reader(root), root_label).inspect()


HELP = """entrycheck 0.1.0
Read-only inventory of selected repository execution declarations.

Usage:
  python -I -S -B entrycheck.py [--json] [--] <repo-root>
  python -I -S -B entrycheck.py --help
  python -I -S -B entrycheck.py --version

No target commands or modules are executed.
Exit: 0 complete/no review required, 1 complete/review required,
      2 partial (even with findings), 3 fatal application error.
Zero findings does not prove safety. See README.md for exclusions.
"""


def run(argv):
    before_separator = argv[:argv.index("--")] if "--" in argv else argv
    json_mode = "--json" in before_separator
    if argv == ["--help"]:
        return None, False, HELP
    if argv == ["--version"]:
        return None, False, "entrycheck " + VERSION + "\n"
    roots = []
    options = True
    seen_json = False
    invalid = False
    for arg in argv:
        if options and arg == "--":
            options = False
        elif options and arg == "--json":
            if seen_json:
                invalid = True
            seen_json = True
        elif options and arg.startswith("-"):
            invalid = True
        else:
            roots.append(arg)
    if invalid or len(roots) != 1:
        return fatal("invalid-arguments", "arguments"), json_mode, None
    try:
        return scan(roots[0]), json_mode, None
    except Exception:
        # Never echo raw exceptions, source excerpts, argv, or local stack paths.
        return fatal("internal-error", "internal"), json_mode, None


def text_report(report):
    if report["fatalError"] is not None:
        return report["fatalError"]["message"] + "\n"
    root = json.dumps(report["target"]["root"], ensure_ascii=True)
    complete = "complete within declared scope" if report["coverage"]["complete"] else "partial"
    lines = [
        "entrycheck " + VERSION,
        "Root: " + root,
        "Coverage: " + complete,
        "Findings: {findingCount}; review required: {reviewRequiredCount}; issues: {issueCount}".format(**report["summary"]),
    ]
    for finding in report["findings"]:
        loc = finding["location"]
        where = loc["path"] + (":" + loc["selector"] if loc["selector"] else "")
        lines.append(finding["reviewLevel"] + ": " + where + " - " + finding["message"])
    for issue in report["issues"]:
        loc = issue["location"]
        where = loc["path"] + (":" + loc["selector"] if loc["selector"] else "")
        lines.append("issue: " + where + " [" + issue["code"] + "] - " + issue["message"])
    lines.append("Exclusions: " + ", ".join(report["coverage"]["exclusions"]))
    lines.append("Static declarations only. No target code ran. This is not proof of safety.")
    return "\n".join(lines) + "\n"


def write_bytes(stream, payload):
    view = memoryview(payload)
    while view:
        count = stream.write(view)
        if count is None or count <= 0:
            raise OSError("Output unavailable")
        view = view[count:]
    stream.flush()


def main(argv=None):
    report, json_mode, special = run(list(sys.argv[1:] if argv is None else argv))
    if special is not None:
        payload = special.encode("utf-8")
        stream = sys.stdout
        exit_code = 0
    elif json_mode:
        payload = (json.dumps(report, ensure_ascii=True, allow_nan=False,
                              separators=(",", ":")) + "\n").encode("utf-8")
        stream = sys.stdout
        exit_code = report["exitCode"]
    else:
        payload = text_report(report).encode("utf-8")
        stream = sys.stderr if report["fatalError"] else sys.stdout
        exit_code = report["exitCode"]
    try:
        binary = getattr(stream, "buffer", None)
        if binary is None:
            return 3
        write_bytes(binary, payload)
    except (OSError, ValueError):
        # Prevent a second interpreter-shutdown flush after a broken pipe.
        try:
            descriptor = os.open(os.devnull, os.O_WRONLY)
            try:
                os.dup2(descriptor, stream.fileno())
            finally:
                os.close(descriptor)
        except (AttributeError, OSError, ValueError):
            pass
        return 3
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
