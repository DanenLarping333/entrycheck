# Local validation

Recorded 2026-12-28. This is local implementation evidence, not hosted CI, publication, or an independent security audit.

## Test-first evidence

The first three test files were written before entrycheck.py. The initial suite ran 47 tests and failed because the implementation did not exist. Subtest failure counts are not test-method counts. Parser assertions were tightened before production was written.

After the first implementation, Windows exposed a false-positive filesystem-changed issue: lstat and descriptor fstat returned different ctime values for an unchanged file. A dedicated regression was added before the fix. Cross-API identity now compares device, inode, type/mode, size, and mtime; ctime is compared only within the same API.

A later regression proved that a TOML integer exceeding Python's conversion limit incorrectly became fatal exit 3. The parser now maps ValueError within tomllib parsing to invalid-toml/partial exit 2. The regression failed before this production fix.

A resource-amplification regression also failed before its fix: 10,000 malformed task entries produced 10,000 issue objects. The initial fix stopped surface analysis after the first malformed task. Independent review showed that this hid valid sibling tasks. The current fix records one malformed-task diagnostic and continues inspecting siblings while preserving partial coverage.

## Historical r2 matrix (69 tests)

Command, from this trusted checkout:

```text
python -I -S -B -m unittest discover -s tests -v
```

| Environment | Runtime | Total | Pass | Fail/error | Skip |
| --- | --- | ---: | ---: | ---: | ---: |
| Windows 11 10.0.26300 | Python 3.15.2 x64 | 69 | 66 | 0 | 3 |
| Windows 11 10.0.26300 | Official Python 3.11.9 embeddable x64 | 69 | 66 | 0 | 3 |
| Ubuntu 24.04.5 WSL2, kernel 6.18.33.2 | Ubuntu Python 3.12.3 | 69 | 66 | 0 | 3 |

Windows skips: POSIX FIFO and two real-symlink test methods unavailable on this host (OSError errno 22). Windows junction and mocked reparse-point tests pass. Linux skips the Windows junction test and two Windows root-policy methods; real symlink, Git component links, and FIFO checks pass.

Python 3.11 on Linux has not been run locally. The checked-in CI matrix requests Windows/Ubuntu with Python 3.11/3.15, but no hosted run has occurred.

Ubuntu Python was installed from the configured Ubuntu apt repositories in the existing WhichfileCI test distro. No Python package dependency was installed for entrycheck.

The temporary Windows minimum-runtime ZIP came from:
https://www.python.org/ftp/python/3.11.9/python-3.11.9-embed-amd64.zip

SHA-256:
009d6bf7e3b2ddca3d784fa09f90fe54336d5b60f0e0f305c37f400bf83cfd3b

The digest was matched against the message digest in the adjacent official .sigstore metadata downloaded over HTTPS. This was digest matching, not full Sigstore identity/signature verification. Python 3.11.9 is a compatibility test runtime, not a recommendation to deploy an old patch release.

## Startup isolation and nonexecution

On each tested runtime, the actual single-file CLI ran with -I -S -B from a poisoned working directory. Tests supplied fake entrycheck, hookcheck, json, stat, tomllib, argparse, sitecustomize, and usercustomize modules; PYTHONPATH and PYTHONUSERBASE pointed at synthetic locations, with .pth payloads in candidate site directories.

The startup marker remained absent before cleanup. Target command/backend/hook payloads were not run. Target file hashes and the file inventory remained unchanged in nonexecution tests. No target __pycache__ was created. These are bounded scenario tests, not proof that all interpreters or environments are uncompromised.

Output tests checked ASCII-escaped JSON bytes ending in LF, an output larger than 64 KiB with delayed pipe consumption, and broken pipes returning 3 without traceback.

Resource/error regressions covered exact and overflowing file/total budgets, nesting 64/65, finding count 512/513, duplicate keys, malformed JSONC, parser errors, partial read accounting, changing files, and error precedence.

PowerShell, CMD /d, and bash --noprofile --norc smoke invocations preserved a root containing spaces, ampersand, and brackets and returned exit 0. A first CMD harness attempt had incorrect shell quoting; the corrected raw command-line harness passed without a scanner code change.

## G0 actual results

The scanner CLI ran on all five cases with -I -S -B. Raw sanitized reports and relevant hook metadata are in [g0-results.json](g0-results.json).

| Case | Input | Expected exit | Actual exit | Findings |
| --- | --- | ---: | ---: | ---: |
| HC-G0-1 | Local untrusted at c7b5e11956b749432a476e5605a26d1d621433a4 | 0 | 0 | 0 |
| HC-G0-2 | Local whichfile at 5ca7c0a157a445a8bbe6883787ad8a762dff25c0 | 0 | 0 | 0 |
| HC-G0-3 | Pinned esbuild manifest relocated to package.json | 1 | 1 | 1 |
| HC-G0-4 | Pinned Flask manifest relocated to pyproject.toml | 0 | 0 | 1 notice |
| HC-G0-5 | Pinned xarray task relocated to .vscode/tasks.json | 1 | 1 | 1 |

Each relocated case used an isolated temporary root with other surfaces absent. Source hashes matched the planning records. Tests independently check all three input hashes and three upstream license hashes. Hook metadata for the two local repos was captured separately because it is not part of the commit.

No lifecycle, folder-open task, backend, or Git hook was executed to establish a finding. Relocation does not prove activation at the original upstream location. Notice-only exit 0 is intentional.

## Remaining review boundaries

- No hosted CI result, package publication, or independent review is claimed.
- Windows real file symlinks remain capability-skipped locally.
- Native Linux filesystems outside WSL, Linux Python 3.11, and additional Python distributions remain untested locally.
- Best-effort filesystem checks retain the race/hard-link/remote-mount limits in security.md.
- Plan checklist items are not all automatically marked complete by this initial implementation.

## Independent review follow-up

The frozen r2 matrix contains 69 test methods after Antigravity review. See [review-remediation.md](review-remediation.md) for reproduced regressions, conservative handling of an unconfirmed OS-override runtime claim, primary sources, .start startup coverage, and remaining limitations. The historical 54-test package remains unchanged outside this repository.

## Historical r3 local maturation (71 tests)

The frozen r3 tree adds two tests and improves human-readable issue diagnostics. Windows Python 3.15.2 and Ubuntu WSL Python 3.12.3 each ran 71 tests: 68 pass, zero failures/errors, three skips with the same capability/platform reasons documented above.

The diagnostic regression first failed because text output omitted its JSON-pointer selector and issue code. The renderer now includes both using fixed detector metadata; target labels and command bodies remain omitted. A second test verifies complete JSON delivery and flush through three-byte writes.

Existing startup/nonexecution, read-only input hashes, fixture/license checks, parser boundaries, and output tests all remain active. No target wrapper or payload was executed. No repository __pycache__ remained after the run.

The r2 independent review applies to its frozen 69-test package; the later r3 review covers the frozen 71-test package, not automatically subsequent fixes. Current Python 3.11 retesting and hosted CI remain pending. See release-readiness.md.


## Post-r3 P3 follow-up (72 tests)

The user-supplied independent r3 report found no P1/P2 and two non-blocking P3 items. Historical matrix labels now explicitly identify r2/r3 evidence. A custom stdout wrapper with a binary buffer but no fileno previously raised AttributeError during cleanup after a failed or zero-byte write. The new regression reproduced both failures before the one-line cleanup exception fix.

Current local runs: Windows Python 3.15.2 and WSL Python 3.12.3 each ran 72 tests, with 69 passes, zero failures/errors, and three capability/platform skips. The regression also checks cleanup descriptor closure. Existing startup isolation, target input hashes, upstream/license hashes, pipe and JSON tests remain active.

This follow-up is not in the frozen r3 ZIP and has not received another independent review. Python 3.11 retesting and hosted CI remain pending. No commit, push, or publication occurred.
