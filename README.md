# entrycheck

Read-only inventory of selected execution declarations in a repository. Python 3.11+ standard library only.

v0.1 source-only release. A finding describes configuration and a conditional trigger, not malware or confirmed execution. Exit 0 is not proof of safety.

## Run

Use a trusted Python interpreter outside the target environment:

```text
python -I -S -B /trusted/path/entrycheck.py --json /path/to/repository
python -I -S -B /trusted/path/entrycheck.py -- /path/starting-with-dash
python -I -S -B /trusted/path/entrycheck.py --help
```

On Windows, use the full path to your trusted python.exe if command resolution is uncertain. Do not activate the target environment or launch Python from its venv. The single-file distribution needs no pip install, build backend, package discovery, or runtime dependencies.

- Exactly one explicit root is required. No implicit home or current-directory scan.
- -- ends option parsing. --json selects one JSON object followed by one LF.
- --help and --version stand alone. Combining them with scan options is an error.
- -I excludes unsafe import paths and Python environment overrides; -S disables site processing. -B avoids inspector bytecode cache writes.
- The tool does not install packages, execute hooks, import target modules, start MCP servers, or resolve target commands. It has no network, repair, watch, or plugin mode.

## Static scope

| Surface | v0.1 behavior |
| --- | --- |
| package.json | Ten non-empty lifecycle strings: preinstall, install, postinstall, prepublish, preprepare, prepare, postprepare, predependencies, dependencies, postdependencies |
| .vscode/tasks.json | JSONC subset, version 2.0.0, base tasks with runOptions.runOn = folderOpen, including dependsOn-only tasks |
| .git/hooks | Metadata only for pre-commit, prepare-commit-msg, commit-msg, post-commit, pre-push, post-checkout, post-merge, pre-rebase, post-rewrite, pre-merge-commit, post-index-change, reference-transaction, applypatch-msg, pre-applypatch, post-applypatch, pre-auto-gc, pre-receive, update, post-receive, post-update, push-to-checkout, proc-receive, sendemail-validate, fsmonitor-watchman. A bare repository layout is partial |
| pyproject.toml | Explicit build-system backend declaration and backend-path, using tomllib |
| .mcp.json | Presence only; unsupported semantics and partial coverage when present |
| .claude/settings.json | Presence only; unsupported semantics and partial coverage when present |
| .codex/hooks.json | Presence only; filename catalog entry, not a verified host schema or semantic detector |
| setup.py, binding.gyp | Presence only; partial coverage when present |
| .devcontainer/devcontainer.json, .devcontainer.json, .vscode/mcp.json, .claude/settings.local.json | Presence only; partial coverage when present |
| .git/config | Partial when it sets core.hooksPath, core.sshCommand, a non-boolean core.fsmonitor, or include/includeIf; values are omitted |
| package.json workspaces | Partial when non-empty; member manifests are not read |

A normal clone does not copy the source repository's .git/hooks. Default-hook inspection is most useful for existing local repositories or folder copies that include Git metadata. Non-empty hook files are candidates, even without the POSIX execute bit. Effective core.hooksPath, host permissions, and the matching Git operation remain conditions.

Malformed tasks do not suppress valid sibling folderOpen declarations. The first malformed-task diagnostic is retained to bound output. runOptions/tasks inside windows/osx/linux blocks, and global runOptions, are not resolved: they produce unsupported-surface and partial coverage. No OS-specific runtime target or activation is guessed.

The scanner does not recursively inspect dependencies, workspaces, command references, build backend code, .npmrc, package-manager plugins, conftest.py, arbitrary shell scripts, global/user configuration, or CI behavior. Presence-only files are not parsed. Git worktree pointers and commondir indirection are partial; external Git metadata is not followed.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Complete within the declared static scope; no review-required findings. Notice findings are allowed. |
| 1 | Complete within scope with review-required findings. |
| 2 | Partial, including unsupported, unreadable, changed, invalid, skipped, or limited inputs. Overrides code 1. |
| 3 | Fatal argument/root/internal error, or an application-handled output failure. |

Runtime failures before startup, fatal interpreter failures, and OS termination signals are outside the application exit guarantee. Broken output streams cannot carry a guaranteed complete JSON report.

## Boundaries and privacy

Only a fixed path catalog is probed. Content reads are limited to 1 MiB per file and 2 MiB in total. JSON/JSONC nesting is limited to 64 containers, and findings to 512. Exceeding a limit produces partial coverage. Bytes consumed before a read failure still count against the budget.

Only regular configuration files are read. Child symlinks, junctions, and reparse points are skipped, as are special files. Explicit user-selected root aliases are resolved once; child links are not followed. Reads check descriptor identity and metadata before and after access. These checks are best effort: this is not an atomic snapshot, protection against every hard-link/race scenario, or a filesystem sandbox.

UNC/network and Windows device namespace root spellings are rejected before probing. Extended-length paths beginning with \\?\ are also unsupported, including legitimate long Windows paths. Windows reserved device names, alternate data stream syntax, drive-relative roots, rooted-without-drive paths, and non-letter drive prefixes are unsupported. Mapped network drives and remote mounts cannot be ruled out from spelling alone. Choose a trusted local root. Target-declared backend paths and commands are never probed.

UTF-8 and one leading UTF-8 BOM are supported. UTF-16/32, repeated BOMs, and invalid UTF-8 are not silently decoded. JSONC supports comments and trailing commas, not arbitrary JSON5. Duplicate JSON keys and non-finite numeric values are rejected. TOML duplicate keys are invalid-toml.

Reports omit command bodies, argv, environment values, source excerpts, and raw parser exceptions. Location keys are from the fixed detector catalog, not attacker-selected payload strings. target.root preserves the user's argument; it avoids expanding relative roots but does not anonymize absolute paths. JSON uses ASCII escapes; text escapes root controls and non-ASCII characters. Review paths before sharing reports.

See [the output contract](docs/output-contract.md), [security limits](docs/security.md), [validation evidence](docs/validation.md), and [independent-review remediation](docs/review-remediation.md).

## Development

```text
python -I -S -B -m unittest discover -s tests -v
```

Run from this trusted checkout. unittest discovers test_*.py only within tests; upstream JSON/TOML fixtures are data. No fixture wrapper or target module is executed.

Tests cover startup poisoning, raw payload omission, byte-for-byte input hashes, delayed pipe consumption, broken pipes, parser boundaries, limits, and capability-dependent filesystem behavior. Skipped tests are not passes. GitHub Actions CI runs the same isolated suite on Ubuntu and Windows across Python 3.11 and 3.15.

Original code uses the MIT license. Upstream test data retains its own license and provenance under tests/fixtures/upstream.

## Local release readiness

Text issue lines include the fixed location selector and issue code, without target payloads. JSON schemaVersion 1 and scopeVersion 0.1 are unchanged. See [release readiness](docs/release-readiness.md) for verified gates and remaining checks.
