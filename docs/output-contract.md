# Output contract v1

Applies to entrycheck 0.1.0, scopeVersion "0.1". The implemented single-file CLI is entrycheck.py. No public API compatibility is promised for internal Python helpers.

## Envelope

All top-level fields are mandatory:

- schemaVersion: integer 1.
- scopeVersion: string "0.1".
- toolVersion: string.
- target: {"root": original_argument}, or null on fatal errors.
- coverage: {complete: boolean, reasonCodes: string[], exclusions: string[]}.
- surfaces: fourteen ordered surface objects on nonfatal reports; empty on fatal.
- summary: {findingCount, reviewRequiredCount, issueCount}, all nonnegative integers.
- findings: array.
- issues: array.
- fatalError: null or {code, stage, message}.
- exitCode: integer 0..3, matching process status when the report is delivered successfully.

JSON output is exactly one object and one LF, using ASCII escapes on UTF-8 bytes. It has no banner, timestamp, ANSI, raw exception, or progress stream. Normal JSON reports leave stderr empty. Errors writing stdout return 3 when handled; no second report is attempted.

target.root preserves the argument, not the internal canonical root. Relative child paths use slash separators. Absolute arguments remain sensitive metadata.

## Surfaces

Each object has {id, status, paths, issueIds}. The paths catalog is not evidence that a file exists.

Order:
1. npm-lifecycle: package.json
2. vscode-folder-open: .vscode/tasks.json
3. git-default-hooks: .git/hooks
4. python-build-system: pyproject.toml
5. mcp-config-presence: .mcp.json
6. claude-hooks-presence: .claude/settings.json
7. codex-hooks-presence: .codex/hooks.json
8. python-setup-script-presence: setup.py
9. npm-native-build-presence: binding.gyp
10. devcontainer-presence: .devcontainer/devcontainer.json
11. devcontainer-root-presence: .devcontainer.json
12. vscode-mcp-presence: .vscode/mcp.json
13. claude-local-settings-presence: .claude/settings.local.json
14. git-config-execution-keys: .git/config

Surfaces 8-13 are presence-only. Surface 14 reads .git/config and is unsupported when it sets core.hooksPath, core.sshCommand, a non-boolean core.fsmonitor, or an include/includeIf section; values are never reported and includes are not followed. A non-empty package.json `workspaces` field adds unsupported-surface at /workspaces. A bare repository layout (HEAD, objects, refs without .git) adds unsupported-surface on git-default-hooks.

Status is scanned, absent, partial, unsupported, or skipped. Multiple problems can share one surface; issueIds preserves every distinct recorded issue even if the surface has only one status label. Anything except scanned/absent implies incomplete coverage.

## Locations and findings

Location always has {path, kind, selector, line}. kind is file, json-pointer, or toml-key. line is null in v0.1 because precise line extraction is not implemented. selector is null for file metadata. JSON Pointer escapes ~ and /. Paths and selectors never include command bodies or arbitrary script/task labels. Filesystem issues identify the first failed fixed relative component when known, including intermediate directories.

Finding fields: {id, ruleId, surfaceId, location, trigger, reviewLevel, confidence, activation, message, contentOmitted}.

- trigger has {event, requiredConditions}; conditions are fixed descriptions, not observations about the user's host.
- activation is always conditional.
- contentOmitted is always true.
- reviewLevel is notice or review-required.
- confidence is declared or inferred.
- message uses a fixed template.

| Rule | Level | Confidence | Event |
| --- | --- | --- | --- |
| npm.lifecycle-command | review-required | declared | npm:install-or-ci |
| vscode.folder-open-task | review-required | declared | vscode:folder-open |
| git.default-hook-candidate | review-required | inferred | git:hook-name |
| python.build-backend-declaration | notice | declared | python:build-backend-load |
| python.backend-path | review-required | declared | python:build-backend-load |

A build-system table must have a requires list of strings. A supplied backend must be a nonblank string. backend-path must be a list of nonblank strings. Empty backend-path adds no finding. Nonempty backend-path without a valid explicit build-backend is invalid-configuration; v0.1 does not invent an implicit backend. Paths are declaration evidence, not validated backend locations, and are never followed. Other valid findings may remain in a partial report.

## Issues

Issue fields: {id, code, surfaceId, location, message}. All issues reduce coverage.

Closed issue catalog:
- access-denied, read-failed, filesystem-changed
- invalid-json, invalid-jsonc, invalid-toml, invalid-configuration, duplicate-key
- invalid-encoding, unsupported-encoding, unsupported-version, unsupported-surface
- symlink-skipped, non-regular-entry, external-path-skipped, git-worktree-unresolved
- file-too-large, total-read-limit, nesting-limit, finding-limit

Duplicate TOML keys produce invalid-toml, not duplicate-key. Messages omit source excerpts and payloads. Missing supported paths are absent; an inaccessible path is not absent.

## Coverage and exit

complete is true only without issues. Nonfatal reasonCodes is the unique sorted set of issue codes. Exclusions always includes:
- agent-config-semantics
- dependencies-and-workspaces
- effective-git-configuration
- implicit-build-hooks
- referenced-code-and-command-resolution
- user-and-system-config

Presence-only files produce unsupported-surface and exit 2 even when other findings require review. No severity threshold or selective-surface flag exists in v0.1.

Exit precedence: fatal 3, partial 2, review required 1, complete/no review required 0.

Fatal code is invalid-arguments, invalid-root, or internal-error. stage is arguments, root, or internal. Fatal reports have null target, empty surfaces/findings/issues, zero summary counts, complete=false, and one reasonCodes entry matching the fatal code. Exclusions remain. Output failure is a transport exception, not an additional JSON envelope.

## Ordering and limits

Findings sort by path, selector (null as ""), ruleId, event. Issues sort by surfaceId, path, code, selector. f1.. and i1.. IDs are assigned after sorting. Surface issueIds points to the resulting issue IDs. reasonCodes and exclusions are unique and sorted. Summary counts derive from the arrays.

The first 512 findings in fixed surface/input traversal are retained before final sorting; additional candidates add finding-limit. Repeated identical issues are deduplicated per surface/code/location. VS Code task analysis retains only the first invalid-task diagnostic and continues inspecting sibling tasks. Uninspected OS runOptions/tasks variants produce at most one unsupported-surface diagnostic; base task findings remain visible. This bounds issue amplification without hiding later supported declarations. There is no unbounded recursive project traversal.

Limits: 1 MiB per content file, 2 MiB total consumed content, 64 JSON/JSONC containers, 512 findings. Declared oversize files are skipped without reading. Files that grow/change during reading are partial; a truncated prefix is never parsed as a complete file.

## CLI parsing

One root is mandatory. -- ends option recognition. --json must occur at most once before --. Help/version stand alone and return text, exit 0. Invalid combinations return 3. Invalid arguments use a fatal JSON envelope when --json appeared before the separator; literal --json after the separator is a root.

Text scan output goes to stdout; fatal text errors go to stderr. JSON roots round-trip via escapes. Text roots are quoted and ASCII escaped.

Task-variant boundary: windows/osx/linux blocks containing runOptions or tasks, and global runOptions, are unsupported/partial, not runtime findings. Existing unsupported-surface is used without adding envelope fields or issue codes. Windows rooted-without-drive and non-letter drive prefixes are invalid-root before resolution. A missing binary output buffer is an output failure, status 3.

## Text diagnostics

Text output is for human review. Issue lines use issue: path[:selector] [code] - message. Selectors and codes come from the bounded detector catalog; target labels and payloads remain omitted. Consumers requiring a stable machine contract must use --json.
