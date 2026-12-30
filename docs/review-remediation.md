# Antigravity review remediation

Recorded 2026-12-28. Local changes only; no commit, staging, remote, push, or publication.

## Findings and disposition

| Review item | Verification and change |
| --- | --- |
| P2-1 malformed task hides siblings | Reproduced before production changes. The detector now records only the first malformed-task issue and continues inspecting sibling tasks. 10,000 invalid tasks followed by folderOpen retain one diagnostic and the later finding. |
| P2-2 OS overrides | The supplied schema/runtime claim was not confirmed as stated. The official appendix separates BaseTaskConfiguration from task runOptions. The pinned parser constructs run options from external.runOptions, while OS-specific command configuration is parsed separately. No upstream task was executed. As a conservative boundary, runOptions/tasks in windows/osx/linux blocks, or global runOptions, now produce unsupported-surface and partial coverage, not a guessed runtime finding or silent clean result. |
| P2-3 Windows root without drive | Reproduced. Rooted-without-drive spellings such as /Users and \Windows, and non-letter drives such as 1:/foo, are rejected lexically before resolution on Windows. POSIX absolute roots are unaffected. |
| P3-1 intermediate location | Reproduced. ScanIssue carries the fixed relative failing component internally; reports identify .git, .git/commondir, .vscode, or the hook itself instead of an unrelated leaf. JSON field shape is unchanged. |
| P3-2 negative nesting | Reproduced at the pre-parser invariant. Negative nesting is now rejected before json.loads, without changing accepted JSON/JSONC. |
| P3-2 binary stream absent | Reproduced using StringIO. A stream without a binary buffer returns application status 3 instead of AttributeError. No JSON report is promised on an unavailable binary stream. |

New test file: tests/test_review_regressions.py. Its regression assertions were run before production edits and failed on the affected paths. Existing issue-amplification assertions remain active.

The earlier mitigation that stopped the entire task surface was too broad. It bounded output but hid valid siblings; the fix preserves the output bound by aggregating diagnostics instead.

## Schema evidence and limits

Reviewed official reference:
https://code.visualstudio.com/docs/reference/tasks-appendix

Pinned implementation read as text:
- https://github.com/microsoft/vscode/blob/d08eaec48943b0e5b29966b65fe53a7b09af2785/src/vs/workbench/contrib/tasks/common/jsonSchema_v2.ts
- https://github.com/microsoft/vscode/blob/d08eaec48943b0e5b29966b65fe53a7b09af2785/src/vs/workbench/contrib/tasks/common/taskConfiguration.ts

The pinned files matched the initially read main-branch bytes:
- jsonSchema_v2.ts SHA-256: 698e753789f95731b13e3445998b77845582cba94ee6a67657b299ffe5443a3a
- taskConfiguration.ts SHA-256: e8516a19a7e6fc2b46952de7e8cf460a5777cc40e399494f220cb52309bd92a4

These sources do not prove behavior of every released VS Code version or extension. No supported-variant finding is inferred from them in v0.1. Command-only OS overrides do not remove a base folderOpen declaration, which remains conditional.

## Additional coverage

- Windows drive-less and non-letter roots rejected before filesystem resolution.
- .git reparse component location; .vscode/.claude regular-file parent locations.
- Real .git, commondir, and individual hook symlinks on capable hosts.
- 5,000-digit JSON integer and deeply nested TOML arrays/inline tables.
- .start startup payload remains inert under the actual isolated CLI, alongside existing .pth/sitecustomize probes.
- OS variants cannot amplify unsupported diagnostics; later base tasks remain visible.

PEP 829 defines .start entry points for Python 3.15 and states that disabling site processing with -S disables both .pth and .start:
https://peps.python.org/pep-0829/

The .start test uses synthetic site locations and poisoned environment paths with -I -S -B. It checks an absent marker before cleanup; it does not intentionally invoke a startup entry point or claim to test all Python distributions.

## Validation

Command: trusted-python -I -S -B -m unittest discover -s tests -v

| Environment | Total | Pass | Fail/error | Skip |
| --- | ---: | ---: | ---: | ---: |
| Windows Python 3.15.2 | 69 | 66 | 0 | 3 |
| Windows Python 3.11.9 embeddable | 69 | 66 | 0 | 3 |
| Ubuntu WSL Python 3.12.3 | 69 | 66 | 0 | 3 |

Windows skips: POSIX FIFO, the original real file symlink case, and the new real Git component symlink case. Junction and virtual reparse tests pass. Linux skips the Windows junction test and two Windows root-policy tests; FIFO and all real Git component symlinks pass.

Fixture and license hashes remain checked by the suite. Startup markers remain absent and target inputs unchanged. Hosted CI, Linux Python 3.11, elevated Windows symlinks, and native Linux outside WSL remain unverified locally.

JSON schemaVersion 1, scopeVersion 0.1, four detectors, three agent presence checks, and exit precedence remain unchanged. Report messages/diagnostics are more precise; unsupported-surface also identifies uninspected task-configuration variants.
