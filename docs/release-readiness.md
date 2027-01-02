# Local release readiness

This checklist describes the local tree after the independently reviewed r2 package. No commit, push, publication, or hosted CI is implied.

The 2027-01-02 audit fixes (more presence-only surfaces, git config keys, server hooks) are newer than the evidence below and are not independently reviewed. Test counts and surface counts in the sections below describe the earlier tree.

## Scope freeze

- Keep Python 3.11+ standard library only, one trusted single-file CLI, four detectors and three presence-only checks.
- Keep JSON schemaVersion 1, scopeVersion 0.1, fixed paths, privacy rules, budgets, sorting, and exit precedence unchanged.
- Do not add execution, command resolution, recursive dependency inspection, repair, plugin, or network modes for v0.1.
- Presence-only and unsupported configuration must remain partial, including when findings also exist.

## Current evidence

Windows Python 3.15.2 and Ubuntu WSL Python 3.12.3 each ran 72 tests: 69 passed, zero failures/errors, three capability/platform skips.
The complete suite includes startup isolation with -I -S -B, nonexecution markers, unchanged target input hashes, pinned upstream and license hashes, partial coverage, limits, delayed output, and broken pipes.

A new diagnostic regression failed before the text renderer change. Text issues now include fixed selectors and issue codes without target labels or payloads. A separate regression delivers JSON through three-byte writes and verifies complete output plus flush. JSON and detector behavior were not changed.

Historical r2 evidence covers 69 tests, including Windows Python 3.11.9 compatibility and an independent review. That evidence does not automatically approve these newer local changes. The frozen 71-test r3 package also received an independent review with two non-blocking P3 findings. Their local follow-up clarifies historical matrix labels and handles missing fileno during output-error cleanup. A new regression reproduced failed/zero-byte writes before the fix and checks descriptor closure. Do not describe the current 72-test follow-up as independently reviewed or minimum-runtime retested.

## Required before publication

- Review the small delta from the frozen r2 ZIP; preserve that archive and its checksum.
- Rerun the current tree on Python 3.11 when a trusted runtime is available. Linux Python 3.11 remains unverified.
- Verify staged file inventory, payload omission, secrets, fixture provenance, and license notices before the first commit.
- Obtain explicit user authorization for commit, remote creation, push, and publication.
- After an authorized push, require all configured Windows/Ubuntu Python 3.11/3.15 CI jobs to succeed before announcing CI verification.
- Publish new review artifacts only when requested; old r2 packages do not include this delta.

## Remaining limits

Windows real file and Git-component symlinks are capability-skipped locally; WSL covers real links and FIFO. Native Linux outside WSL, hostile concurrent filesystem mutation, alternate interpreters, remote mounts, and all possible host startup configurations remain outside verified coverage. Use a stable trusted local copy and trusted interpreter. Exit zero is never proof of safety.
