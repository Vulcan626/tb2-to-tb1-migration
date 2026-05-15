# TB2 to TB1 Migration Reference

## Purpose

Convert Harbor / TB2 task directories into Terminal-Bench 1.x task directories that can be executed with `terminal-bench run`.

This migration is structure-focused:

- preserve task intent and verifier behavior
- rewrite the task layout into TB1 shape
- validate that TB1 tasks load, build, and run
- package the converted dataset cleanly

## Official grounding

There is no official Harbor CLI for TB2 -> TB1 migration.

Use these official references as the source of truth for format differences:

- [Differences from Terminal-Bench](https://harborframework.com/docs/tasks/task-difference)
- [Task Structure](https://harborframework.com/docs/tasks)
- [Migrating from Terminal-Bench](https://harborframework.com/docs/migration)

The Harbor CLI migration command goes in the opposite direction: TB1 -> TB2.

## Prerequisites

- A TB2 dataset root or `.tar.gz` archive
- Python 3.11+ with `tomllib`
- `terminal-bench` available via `uvx` or local install
- Docker / Docker Compose working locally
- A writable local `tmp/` directory in the current workspace
- Optional: `tqdm` for progress display

## Expected TB2 input

Each TB2 task is typically expected to contain:

- `task.toml`
- `instruction.md`
- `tests/test_outputs.py`
- `tests/test.sh`
- `environment/Dockerfile`
- optional payload under `environment/`

Common archive shape:

```text
dataset-root/
  task-a/
    environment/
    tests/
    instruction.md
    task.toml
    solution/
  task-b/
    ...
```

## Expected TB1 output

Each TB1 task should contain:

- `task.yaml`
- `docker-compose.yaml`
- `run-tests.sh`
- `solution.sh`
- `Dockerfile`
- `tests/`
- copied environment payload at task root such as `input/`, `data/`, or task-specific source directories

The migrated TB1 layout is flat. Do not keep an `environment/` directory in the output.

## Required field mapping

- `instruction.md` -> `task.yaml: instruction`
- `task.toml [metadata].author_name` -> `task.yaml.author_name`
- `task.toml [metadata].author_email` -> `task.yaml.author_email`
- `task.toml [metadata].difficulty` -> `task.yaml.difficulty`
- `task.toml [metadata].category` -> `task.yaml.category`
- `task.toml [metadata].tags` -> `task.yaml.tags`
- `task.toml [metadata].expert_time_estimate_min` -> `task.yaml.expert_time_estimate_min`
- `task.toml [metadata].junior_time_estimate_min` -> `task.yaml.junior_time_estimate_min`

Do not preserve TB2 timeout values in the converted TB1 output. Use fixed TB1 values:

- `max_agent_timeout_sec: 1800.0`
- `max_test_timeout_sec: 1800.0`

Also set:

- `parser_name: pytest`
- `run_tests_in_same_shell: false`
- `disable_asciinema: false`

## File and layout rules

Flatten the output:

- copy allowed payload from `environment/` to the task root
- write `Dockerfile` at the task root
- write `docker-compose.yaml` with `build.context: .`
- keep `tests/` at the task root

Remove or do not emit:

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
- `tests/.pytest_cache`

When flattening Docker tasks, strip any leading Dockerfile syntax directive such as:

```text
# syntax=docker/dockerfile:1
```

This avoids avoidable Docker frontend pulls in some environments.

## Test runner rules

Harbor/TB2 uses `tests/test.sh` with reward-file semantics.
TB1 expects parser-readable stdout.

`run-tests.sh` must:

- prefer the source `tests/test.sh` when it exists
- preserve source reward-file and CTRF behavior when the migrated verifier still runs cleanly
- keep output compatible with the TB1 pytest parser
- retain or add `-rA` when pytest is used
- prefer `"${TEST_DIR:-/tests}/test_outputs.py"` when directly referencing the verifier test file
- install `pytest-json-ctrf` whenever `--ctrf` is used and the runtime does not already guarantee it

Recommended rule:

- promote `tests/test.sh` to root `run-tests.sh`
- keep `tests/test_outputs.py` and any helper files under `tests/`
- remove the copied `tests/test.sh` after promotion so the TB1 entrypoint is unambiguous

Preferred command shape:

```bash
python -m pytest "${TEST_DIR:-/tests}/test_outputs.py" -rA
```

But if the source `tests/test.sh` already installs plugins such as `pytest-json-ctrf` and writes `reward.txt`, preserve that behavior unless it breaks TB1 execution.

## Solution rules

If the TB2 task includes a usable `solution/solve.sh`, copy it to root `solution.sh`.

If the TB2 task does not include a usable `solution/solve.sh`, generate a placeholder `solution.sh` that clearly exits with an error.

That makes the TB1 dataset structurally runnable without pretending Oracle sanity checks will pass.

## Workflow

1. Inspect the source input.
2. If it is a `.tar.gz`, extract it into a workspace-local `tmp/` directory.
3. Identify the extracted dataset root.
4. Run the conversion script on the extracted root.
5. If some TB2 tasks are structurally incomplete, exclude them before conversion and save a kept/skipped manifest under workspace-local `tmp/`.
6. Validate the converted TB1 output.
7. Run at least one `tasks build` sample.
8. Run at least one `terminal-bench run` smoke test with `--agent oracle`.
9. Run at least one `terminal-bench run` smoke test with a non-oracle agent.
10. Package the TB1 output as a `.tar.gz` or `.zip` without macOS metadata.

## Validation

Static validation must confirm:

- every task has `task.yaml`, `docker-compose.yaml`, `run-tests.sh`, `solution.sh`, `Dockerfile`, and `tests/test_outputs.py`
- `docker-compose.yaml` builds from `context: .`
- `run-tests.sh` is the only intended TB1 verifier entrypoint
- `run-tests.sh` preserves or improves source verifier behavior
- `run-tests.sh` invokes pytest with `-rA` when pytest is used
- `run-tests.sh` does not depend on a single runner-specific test mount path when a `TEST_DIR`-aware form is available
- any use of `--ctrf` is matched by `pytest-json-ctrf` availability in the runtime
- timeouts are `1800.0`
- forbidden files and directories are absent

Runtime validation should include:

- one or more `uvx terminal-bench tasks build --tasks-dir <tb1-root> --task-id <task-id>`
- one or more `uvx terminal-bench run -p <tb1-root> -a oracle -t <task-id> --no-upload-results`
- one or more `uvx terminal-bench run -p <tb1-root> -a <non-oracle-agent> -t <task-id> --no-upload-results`

Sampled `oracle` failures do not automatically mean the migration is wrong. They may reflect a source `solution/solve.sh` that was already imperfect, so inspect verifier failures before blaming the TB1 layout.

Write validation artifacts to workspace-local `tmp/`, for example:

- `tmp/tb1_conversion_report.json`
- `tmp/tb1_conversion_issues.csv`

## Packaging

When creating the final tarball:

- package the converted TB1 dataset root
- exclude macOS metadata:
  - `.DS_Store`
  - `._*`
  - `__MACOSX`
- exclude `materials_curated` if present anywhere
- verify the tarball contents before handoff

## Known non-goals

- Do not recreate a true oracle solution when TB2 does not provide one.
- Do not promise `--agent oracle` success.
- Do not preserve TB2 directory shape if it conflicts with TB1 execution.
- Do not keep empty placeholder directories such as `materials_curated`.

## Failure handling

Fail the migration for a task if:

- `task.toml` cannot be parsed
- required TB2 files are missing
- `Dockerfile` cannot be located or flattened correctly
- required TB1 files cannot be generated

Record per-task failures in the validation report and continue when batch conversion is requested.

## Default subagent split

Use subagents only if the user explicitly asks for delegation or parallel agent work.

When they do, default to 5 subagents:

1. official docs and reverse-mapping rules
2. input archive or dataset audit
3. conversion and flattening rules
4. validation and smoke-test execution
5. packaging and metadata hygiene

Keep the main agent responsible for final edits, final validation, and user-facing summary.
