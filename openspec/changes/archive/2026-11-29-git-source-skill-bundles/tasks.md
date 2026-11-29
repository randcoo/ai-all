# Tasks

## 1. Contract and source installer

- [x] 1.1 Extend create/version-write request types with source_type and source_ref while preserving local defaults.
- [x] 1.2 Implement closed HTTPS/SSH URI and full-commit validation before process execution, including decoded-component, public-address/allowlist, and redirect policy.
- [x] 1.3 Implement bounded fixed-argv Git clone/checkout/Head verification with hooks, credential helpers, and interactive prompts disabled.

## 2. Service integration

- [x] 2.1 Verify Git trees with existing path/symlink/entry/checksum rules and atomically activate inside the configured root.
- [x] 2.2 Add `0006_skill_version_source` for immutable per-version source type/path, backfill safely, and clean temporary/new trees on every failure path.
- [x] 2.3 Forward Git fields through create/version-write routes and retain RFC 9457 errors and ETags.

## 3. Verification and documentation

- [x] 3.1 Add unit tests for URI/ref rejection, argv/environment, timeout, Head mismatch, symlink cleanup, and atomic activation.
- [x] 3.2 Add PostgreSQL/API tests for Git create/update/publish/snapshot and local backward compatibility.
- [x] 3.3 Document source policy and real remote acceptance requirements without Secret examples.
- [ ] 3.4 Run backend/PostgreSQL regression, OpenSpec strict, documentation checks, archive, commit, and push `origin/main`.

## Workflow follow-up

- Add explicit per-user Git credential references if private repository installation is required.
- Consider signed-tag verification only after a trusted release-signing policy is approved.
