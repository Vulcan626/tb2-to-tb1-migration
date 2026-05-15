# tb2-to-tb1-migration

Convert Harbor / TB2 task directories into flat Terminal-Bench 1.x datasets.

This skill is designed for the practical case where you already have a TB2 dataset root or extracted Harbor task tree and want a TB1-shaped dataset that still preserves the original verifier and oracle behavior as much as possible.

## What this skill does

- Flattens TB2 task layout into TB1 layout
- Converts `instruction.md` into `task.yaml`
- Promotes `environment/Dockerfile` to root `Dockerfile`
- Writes root `docker-compose.yaml`
- Promotes `tests/test.sh` to root `run-tests.sh` when available
- Preserves `tests/test_outputs.py` and helper files under `tests/`
- Preserves source `solution/solve.sh` as root `solution.sh` when available
- Filters macOS metadata from packaged outputs
- Supports post-conversion validation with `terminal-bench`

## Why this repo exists

There is no official Harbor tool for TB2 -> TB1 migration.

The Harbor migration tooling goes in the opposite direction, so this repo focuses on a safe reverse mapping that is useful in real benchmark operations:

- keep task intent
- keep verifier behavior
- avoid over-normalizing away source semantics
- produce something that actually builds and runs under TB1 tools

## Validated migration behavior

The current workflow has been exercised against a real TB2 source batch and refined with runtime smoke tests.

The most important learned rules are:

- Do not blindly replace source `solution/solve.sh` with a placeholder. Preserve it when it exists.
- Do not blindly rewrite source `tests/test.sh` into a minimal pytest wrapper. Prefer promoting it to root `run-tests.sh`.
- When a verifier path must be referenced directly, prefer `"${TEST_DIR:-/tests}/test_outputs.py"` over a hard-coded `/tests/test_outputs.py`.
- If the verifier uses `--ctrf`, make sure `pytest-json-ctrf` is installed in the runtime or by `run-tests.sh`.
- Do not assume Harbor reward files or CTRF output must be removed. Preserve them if the verifier still runs cleanly in TB1.
- Keep `tests/` in the TB1 output. It is still part of the verifier payload.
- If the source batch contains incomplete tasks, filter them out before conversion and record a kept/skipped manifest.
- Validate with both `terminal-bench tasks build` and sampled `terminal-bench run` smoke tests.

## Repository layout

```text
tb2-to-tb1-migration/
  README.md
  SKILL.md
  MIGRATION.md
  agents/
    openai.yaml
  scripts/
    convert_tb2_to_tb1.py
    extract_tb2_archive.py
```

## Quick start

### 1. Prepare an input dataset

Use either:

- an extracted TB2 dataset root
- or a `.tar.gz` archive that you first inspect and extract into workspace-local `tmp/`

### 2. Convert

```bash
python3 scripts/convert_tb2_to_tb1.py \
  --input-root /path/to/tb2-root \
  --output-root /path/to/tb1-root \
  --overwrite
```

### 3. Validate

```bash
uvx terminal-bench tasks build \
  --tasks-dir /path/to/tb1-root \
  --task-id <task-id>
```

```bash
uvx terminal-bench run \
  -p /path/to/tb1-root \
  -a oracle \
  -t <task-id> \
  --no-upload-results
```

```bash
uvx terminal-bench run \
  -p /path/to/tb1-root \
  -a terminus-2 \
  -m openai/kimi-k2.6 \
  -t <task-id> \
  --no-upload-results
```

## Output expectations

Each migrated TB1 task should contain:

- `task.yaml`
- `docker-compose.yaml`
- `run-tests.sh`
- `solution.sh`
- `Dockerfile`
- `tests/`

The output should not contain:

- `environment/`
- `ENVIRONMENT.md`
- `QUERY.md`
- `TEST.md`
- `instruction.md`
- `materials_curated`
- macOS metadata such as `.DS_Store`, `._*`, `__MACOSX`

## Notes on agent behavior

Some terminus-style agents may emit parser warnings such as extra text before or after the expected JSON object.

In practice this does not automatically mean the migrated TB1 task is broken. Wait for the final run result before treating parser warnings as migration failures.

## Reference docs

- [SKILL.md](SKILL.md): skill-facing workflow and operating guidance
- [MIGRATION.md](MIGRATION.md): detailed migration policy and validation rules
