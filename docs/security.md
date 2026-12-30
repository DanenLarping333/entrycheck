# Security model and residual limits

The target tree, configuration values, comments, logs, and upstream fixtures are data. None can authorize commands or alter the scanner's scope.

## Protected properties

- No target subprocess, import, eval, exec, backend load, hook event, server startup, dependency install, or network call.
- No deliberate target writes, chmod, repairs, or cache files.
- Known-path probes only; no recursive project walk.
- Fixed messages and selectors omit script content, secrets, labels, and parser excerpts.
- Resource limits and error handling make incomplete scans visible.
- A trusted interpreter starts the single-file tool with -I -S -B.

Access reads can affect filesystem atime. Read-only does not mean all OS metadata is bit-identical. The scanner is not a sandbox for concurrently hostile filesystem mutation. Run it against a stable local copy when that matters.

## Filesystem handling

Child components are lstat-checked; symlinks and Windows reparse attributes are skipped. Regular files are opened read-only, using O_NOFOLLOW and O_NONBLOCK where available. Descriptor type/identity, size, and timestamps are rechecked. Windows lstat and fstat may expose different ctime values for an unchanged file, so ctime is compared only between observations from the same API.

Intermediate-link replacement, hard links, remote mounts, and OS-specific reparse behavior retain residual risk. Standard-library checks do not provide kernel-enforced containment or an atomic snapshot. No guarantee is made against a privileged adversary changing the filesystem during inspection.

UNC and device-style roots are rejected before probing. The v0.1 policy also rejects all extended-length \\?\ roots, legitimate or otherwise. Windows reserved device components, ADS syntax, drive-relative roots, rooted-without-drive paths, and non-letter drive prefixes are unsupported. Local-looking mapped drives can still be remote. Explicit user-selected root aliases are resolved once and must be trusted; child aliases are not followed.

Presence-only files and Git hook candidates use metadata only, not content. A Git pointer or commondir is not resolved.

## Startup and output

Use a trusted interpreter and a trusted copy of entrycheck.py outside the target tree. -I ignores Python environment overrides and excludes unsafe import paths; -S prevents site processing, including .pth startup effects. These flags do not protect against an already compromised interpreter or standard library.

Tests place poison modules in cwd/PYTHONPATH and .pth/sitecustomize payloads under candidate site directories. Marker existence is checked before cleanup. No poison code is intentionally executed. These are scenario tests, not proof of all possible host configurations.

Raw absolute root arguments can contain a username. Omitting canonical expansion does not anonymize those arguments. Reports also include fixed relative configuration paths. Review metadata before sharing.

Output errors cannot guarantee a complete report on a closed pipe. Application guards map handled errors to 3; fatal interpreter failures, abrupt OS termination, and startup syntax/import failures are outside that guarantee.

## Reporting concerns

Include the version, OS/runtime, minimal inert input, expected/actual status, and sanitized report. Never include real tokens, private configuration payloads, or executable exploit bundles. There is no hosted reporting or telemetry component.

Review follow-up: malformed tasks are skipped individually while diagnostic count is aggregated. Unverified OS-specific runOptions/tasks blocks produce partial coverage; they are never silently labeled complete or promoted to confirmed execution. See review-remediation.md.
