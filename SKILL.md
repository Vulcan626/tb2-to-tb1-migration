---
name: tb2-to-tb1-migration
description: Convert Harbor / TB2 task datasets or extracted TB2 task directories into Terminal-Bench 1.x datasets. Use when the user wants to migrate TB2/Harbor task archives, task folders, or datasets back to TB1 format, preserve runnable verifier behavior, flatten the task layout, validate the converted output with terminal-bench, produce a MIGRATION.md handoff, or package the TB1 result without macOS metadata.
---

# TB2 To TB1 Migration

Use this skill to convert a Harbor/TB2 dataset into a validated, flat Terminal-Bench 1.x dataset.

## Core workflow

1. Detect the input shape.
   - If the input is a `.tar.gz`, inspect it first with `tar -tzf`.
   - If it is an extracted dataset root, confirm it contains per-task `task.toml`, `instruction.md`, `tests/`, and `environment/`.
   - Extract archives into a workspace-local `tmp/` directory, not `/tmp`.

2. Convert with the bundled script.
   - Use [scripts/convert_tb2_to_tb1.py](scripts/convert_tb2_to_tb1.py).
   - Default output is a flat TB1 dataset directory.
   - Use `--overwrite` only when replacing an existing converted output.
   - Use `--package` when the user also wants a `.tar.gz`.
   - If the source batch contains incomplete tasks, filter them out before conversion instead of forcing broken TB1 output. Record a kept/skipped manifest in the workspace `tmp/` directory.

3. Validate the converted output.
   - Always run the script's built-in validation.
   - For higher confidence, sample at least one:
     - `uvx terminal-bench tasks build --tasks-dir <tb1-root> --task-id <task-id>`
     - `uvx terminal-bench run -p <tb1-root> -a oracle -t <task-id> --no-upload-results`
     - `uvx terminal-bench run -p <tb1-root> -a <non-oracle-agent> -t <task-id> --no-upload-results`

4. Hand off the result.
   - Report the output directory.
   - Report the package path if created.
   - Point the user to [MIGRATION.md](MIGRATION.md) for the exact migration rules.

## Required migration rules

Follow these rules exactly:

- Flatten the task layout.
  - Move usable payload from `environment/` to the task root.
  - Do not keep an `environment/` directory in the TB1 output.
- Generate TB1-required files:
  - `task.yaml`
  - `docker-compose.yaml`
  - `run-tests.sh`
  - `solution.sh`
  - `Dockerfile`
  - `tests/`
- Inline `instruction.md` into `task.yaml: instruction`.
- Map TB2 metadata into flat TB1 fields where supported.
- Force:
  - `parser_name: pytest`
  - `max_agent_timeout_sec: 1800.0`
  - `max_test_timeout_sec: 1800.0`
  - `run_tests_in_same_shell: false`
  - `disable_asciinema: false`
- Make `docker-compose.yaml` build from `context: .`.
- Prefer copying source `tests/test.sh` into root `run-tests.sh` when it exists.
- Preserve reward-file and CTRF logic when the source `tests/test.sh` already uses them and the migrated verifier remains runnable.
- Keep `tests/` in the TB1 output because `tests/test_outputs.py` and helper files remain part of the verifier payload.
- Remove the migrated `tests/test.sh` after promoting it to root `run-tests.sh`.
- When the verifier references the test file directly, prefer `"${TEST_DIR:-/tests}/test_outputs.py"` over a hard-coded `/tests/test_outputs.py` so the task remains compatible with both env-driven and legacy `/tests` runners.
- Ensure `run-tests.sh` still emits pytest parser-compatible output, typically by preserving or adding `-rA`.
- If `run-tests.sh` uses `--ctrf`, make sure `pytest-json-ctrf` is installed in that script or otherwise already available in the image/runtime.
- Prefer copying source `solution/solve.sh` into root `solution.sh` when it exists.
- Use a placeholder `solution.sh` only when TB2 has no usable oracle solution.

## Remove or refuse to emit

Do not keep these in the TB1 output:

- `environment/`
- `materials_curated`
- `ENVIRONMENT.md`
- `QUERY.md`
- `TEST.md`
- `instruction.md`
- `task.tb2.toml`
- `.DS_Store`
- `._*`
- `__MACOSX`

Also strip Dockerfile `# syntax=docker/dockerfile:...` lines from converted output to avoid avoidable network pulls during build.

## Important cautions

- Harbor only documents and ships TB1 -> TB2 migration. There is no official TB2 -> TB1 migrator; use the documented format differences plus strict validation.
- Do not assume reward-file logic must be removed. In practice, preserving the source verifier behavior is usually better if TB1 still runs it cleanly.
- Do not promise oracle success just because a source `solution/solve.sh` exists. Smoke it with `terminal-bench run -a oracle` on sampled tasks.
- Be careful with build context. A wrong `docker-compose.yaml` can accidentally pull verifier files into the image.
- A TB1 task can pass under a runner that injects `/tests` even if the verifier path is hard-coded, but that still leaves a portability hazard. Prefer the `TEST_DIR`-aware form in migrated outputs and examples.
- Some terminus-style agents may emit parser warnings such as extra text around JSON objects. Treat that as an agent formatting issue, not immediate evidence that the migrated TB1 task is broken, and wait for the final run result before judging the migration.

## Subagent split

Use subagents only if the user explicitly asks for delegation or parallel agent work.

When they do, default to 5 subagents:

1. Official docs and mapping rules
2. Input archive or dataset audit
3. Conversion and layout rules
4. Validation and smoke tests
5. Packaging and artifact hygiene

Keep the main agent responsible for final consolidation, file edits, and user-facing summary.

## Resources

- [MIGRATION.md](MIGRATION.md): exact migration policy and workflow
- [scripts/convert_tb2_to_tb1.py](scripts/convert_tb2_to_tb1.py): deterministic conversion and packaging script
