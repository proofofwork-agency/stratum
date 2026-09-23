# Heavy Coding Task Spec v1 (mining + sealing)

Status: binding spec for mining the Gate v1 task set (see `heavy-coding-gate-v1-draft.md` and ContextRelay deliberation 1, synthesis note 787d0e4e). No model or agent calls are allowed while mining; only local git, builds and tests.

## Integrity rules

- Falsification is forbidden. Every task claim (fails-before, passes-after, runtime, size) must come from a command you actually ran, with its log saved and hashed.
- Source repos are the SHA-pinned clones in `/Users/danillofelanso/projects/proofofworks/ds/.bench/src/<repo>@<sha12>/`. Their `origin` remotes are removed. Never modify, build in or run tests in the original repositories under `/Users/danillofelanso/projects/proofofworks/`. Never touch `games/steelseed*` or `steelseed-multiplayer`.
- Do not modify the working tree of a `src` clone either. Prepare each task in its own copy: `git clone --no-hardlinks <src-clone> /Users/danillofelanso/projects/proofofworks/ds/.bench/work/<task-id>`, then `git -C <copy> remote remove origin`.
- Treat the task set as frozen after sealing. If a task turns out broken later, it is replaced by a documented new version; never edit it in place.

## Task methods

**Method A (preferred): historical behavior-changing commit.** Pick a commit C that changes non-test source AND adds or changes tests.
- The agent's base is `parent(C)`.
- The hidden oracle is the test files that C added or changed, taken at C, stored outside the checkout.
- The reference patch is C's non-test diff, which stays hidden.
- Verify both of these in fresh copies: with the base plus the oracle tests applied, at least one oracle test FAILS; at C, all oracle tests PASS.

**Method B (fallback, only for repos without usable history, e.g. 1-commit imports): realistic mutation of real code.**
- Pick a function exercised by existing tests. Apply one realistic semantic bug: a wrong boundary, an inverted/missing condition, a wrong field or key, a dropped case, or a wrong default. No syntax errors, no crashes-on-import, nothing flagged by a linter alone.
- The hidden oracle is the existing test file(s) that fail because of the bug. Remove them from the agent checkout and store them outside it.
- The reference patch is the reverse of the mutation.
- Verify: oracle FAILS with the bug and PASSES without it.
- Record the mutation diff and the reason it is realistic.

## Heaviness criteria (each task must meet at least two)

- The repo has ≥150 source files in the task's language.
- The fix requires reading ≥3 files, or one file ≥800 lines.
- The reference patch touches ≥2 files, or ≥30 changed lines.
- Solving it naturally involves a build or test loop (compile errors or test output inform the fix).

Across the full set of 12, aim for ≥4 multi-file fixes, ≥4 command/test-loop tasks, and ≥4 tasks with a natural large read. Record which criteria each task meets. Do not force tool use in the prompt.

## Issue text

- Write a behavioral bug report or feature request the way a user would: symptom, expected vs. actual behavior, and a reproduction if natural (a CLI invocation, a public API call).
- Never include the patch, the hidden test names or contents, or file paths/function names a real user would not know.
- Keep it ≤180 words. Write it BEFORE any agent run. Its SHA-256 goes in the manifest.

## Environment preparation

- Prepare dependencies once per task in `/Users/danillofelanso/projects/proofofworks/ds/.bench/prepared/<task-id>/`: the base checkout with dependencies installed (node_modules, .venv, cargo target warm-up, go mod download, …).
- Record the exact setup commands, tool versions and lockfile hashes.
- Agent runs must be able to build and test offline from a byte copy of this prepared directory.
- C#/.NET: `dotnet` is not installed locally. Use the Docker image `mcr.microsoft.com/dotnet/sdk` (pin the digest) behind a `dotnet` shim script that task runs can put on PATH. Record the shim and the image digest.
- Oracle and test runtime: ≤5 minutes per oracle run on this machine. Record the measured time.

## Bundle layout and split

For each language, mine TWO verified tasks, then split them with a seeded coin. The seed is the first byte of SHA-256(`stratum-gate-v1|<language>|<taskA-id>|<taskB-id>`), with task ids sorted: even → the first id is DEV, odd → the second id is DEV. Record the seed inputs and the result. Choosing by difficulty is forbidden.

- DEV bundle: `/Users/danillofelanso/projects/proofofworks/ds/.bench/tasks/dev/<task-id>/`
- HELD-OUT bundle: `/Users/danillofelanso/projects/proofofworks/ds/.bench/tasks/sealed/<task-id>/`

Each bundle contains:
- `task.json`: id, language, repo, src clone path, base_sha, method, issue_text, setup_cmds, visible_test_cmd (a normal repo test command the agent may run), oracle_cmd, oracle_files, heaviness criteria met, repo stats (files/LOC in language), reference-patch stats (files, +/- lines), verification timings, tool versions
- `oracle/`: hidden test files
- `ref.patch`: the hidden reference patch
- `verify-fail.log` and `verify-pass.log`
- `SHA256SUMS` covering every file in the bundle

After the split, the miner must NOT reveal HELD-OUT issue texts, oracle contents or reference patches in chat. Report only: task id, language, repo, method, heaviness criteria, repo/patch size stats and the SHA256SUMS hash. Claude and Codex commit to not opening `tasks/sealed/` until the treatment hash is frozen.
