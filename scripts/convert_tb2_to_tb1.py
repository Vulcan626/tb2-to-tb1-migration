#!/usr/bin/env python3
"""Convert Harbor/TB2 task directories to Terminal-Bench 1.x format."""

from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tomllib
from collections import Counter
from pathlib import Path
from typing import Any

try:
    from tqdm import tqdm
except ModuleNotFoundError:

    def tqdm(iterable, **_kwargs):
        return iterable


# ------ Configs ------

DEFAULT_INPUT_ROOT = Path(
    "assets/0422-latest/tasks_test_success_merged_20260422"
)
DEFAULT_OUTPUT_ROOT = Path(
    "assets/0422-latest/tasks_test_success_merged_20260422_tb1"
)
DEFAULT_PACKAGE_PATH = Path(
    "assets/0422-latest/tasks_test_success_merged_20260422_tb1_1800.tar.gz"
)

FIXED_TIMEOUT_SEC = 1800.0

SKIP_ENVIRONMENT_NAMES = {
    "materials_curated",
    "ENVIRONMENT.md",
    "tests",
}

SKIP_RECURSIVE_NAMES = {
    ".DS_Store",
    "__MACOSX",
    "materials_curated",
    ".pytest_cache",
    "__pycache__",
    ".ipynb_checkpoints",
}

SKIP_RECURSIVE_PREFIXES = ("._",)

FORBIDDEN_OUTPUT_NAMES = {
    "environment",
    "materials_curated",
    "ENVIRONMENT.md",
    "QUERY.md",
    "TEST.md",
    "instruction.md",
    "task.tb2.toml",
    ".DS_Store",
    "__MACOSX",
}

REQUIRED_TB1_FILES = [
    "task.yaml",
    "docker-compose.yaml",
    "run-tests.sh",
    "solution.sh",
    "tests/test_outputs.py",
    "Dockerfile",
]

FORBIDDEN_TB1_FILES = [
    "environment",
    "materials_curated",
    "ENVIRONMENT.md",
    "QUERY.md",
    "TEST.md",
    "instruction.md",
    "task.tb2.toml",
]

DOCKER_COMPOSE_TEXT = """\
services:
  client:
    build:
      context: .
      dockerfile: Dockerfile
    image: ${T_BENCH_TASK_DOCKER_CLIENT_IMAGE_NAME}
    container_name: ${T_BENCH_TASK_DOCKER_CLIENT_CONTAINER_NAME}
    command: ["sh", "-c", "sleep infinity"]
    environment:
      - TEST_DIR=${T_BENCH_TEST_DIR}
    volumes:
      - ${T_BENCH_TASK_LOGS_PATH}:${T_BENCH_CONTAINER_LOGS_PATH}
      - ${T_BENCH_TASK_AGENT_LOGS_PATH}:${T_BENCH_CONTAINER_AGENT_LOGS_PATH}
"""

RUN_TESTS_TEXT = """\
#!/bin/bash

if [ "${PWD}" = "/" ]; then
    echo "[ERROR] No working directory set. Please set a WORKDIR in your Dockerfile before running this script."
    exit 1
fi

if command -v python >/dev/null 2>&1; then
    PYTHON_BIN=python
elif command -v python3 >/dev/null 2>&1; then
    PYTHON_BIN=python3
else
    echo "[ERROR] python or python3 is required to run the verifier."
    exit 1
fi

${PYTHON_BIN} -m pip install pytest==8.4.1 --break-system-packages || ${PYTHON_BIN} -m pip install pytest==8.4.1
${PYTHON_BIN} -m pytest "${TEST_DIR:-/tests}/test_outputs.py" -rA
"""

SOLUTION_TEXT = """\
#!/bin/bash

echo "[ERROR] No oracle solution was included in the source TB2 task."
exit 1
"""


# ------ Functions ------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Convert Harbor/TB2 tasks into Terminal-Bench 1.x task format."
    )
    parser.add_argument("--input-root", type=Path, default=DEFAULT_INPUT_ROOT)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Only validate an existing TB1 output root.",
    )
    parser.add_argument(
        "--report-json",
        type=Path,
        default=Path("tmp/tb1_conversion_report.json"),
    )
    parser.add_argument(
        "--issues-csv",
        type=Path,
        default=Path("tmp/tb1_conversion_issues.csv"),
    )
    parser.add_argument(
        "--package",
        action="store_true",
        help="Create a tar.gz package after conversion/checks pass.",
    )
    parser.add_argument(
        "--package-path",
        type=Path,
        default=DEFAULT_PACKAGE_PATH,
        help="Path for --package output.",
    )
    return parser.parse_args()


def yaml_quote(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def yaml_block(value: str, indent: int = 2) -> str:
    prefix = " " * indent
    lines = value.splitlines()
    if not lines:
        return f"{prefix}\n"
    return "".join(f"{prefix}{line}\n" for line in lines)


def yaml_scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return str(value)
    if value is None:
        return "null"
    return yaml_quote(str(value))


def yaml_list(values: list[Any]) -> str:
    if not values:
        return "[]"
    return "[" + ", ".join(yaml_scalar(value) for value in values) + "]"


def coerce_minutes(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(round(value))
    return None


def load_tb2_config(task_dir: Path) -> dict[str, Any]:
    return tomllib.loads((task_dir / "task.toml").read_text(encoding="utf-8"))


def build_task_yaml(task_dir: Path, config: dict[str, Any]) -> str:
    instruction = (task_dir / "instruction.md").read_text(encoding="utf-8")
    metadata = config.get("metadata", {})

    expert_minutes = coerce_minutes(metadata.get("expert_time_estimate_min"))
    junior_minutes = coerce_minutes(metadata.get("junior_time_estimate_min"))

    lines = [
        "instruction: |",
        yaml_block(instruction.rstrip("\n"), indent=2).rstrip("\n"),
        f"author_name: {yaml_scalar(metadata.get('author_name', 'unknown'))}",
        f"author_email: {yaml_scalar(metadata.get('author_email', 'unknown'))}",
        f"difficulty: {yaml_scalar(metadata.get('difficulty', 'unknown'))}",
        f"category: {yaml_scalar(metadata.get('category', 'software-engineering'))}",
        f"tags: {yaml_list(metadata.get('tags', []))}",
        "parser_name: pytest",
        f"max_agent_timeout_sec: {FIXED_TIMEOUT_SEC:.1f}",
        f"max_test_timeout_sec: {FIXED_TIMEOUT_SEC:.1f}",
        "run_tests_in_same_shell: false",
        "disable_asciinema: false",
        "estimated_duration_sec: null",
        f"expert_time_estimate_min: {yaml_scalar(expert_minutes)}",
        f"junior_time_estimate_min: {yaml_scalar(junior_minutes)}",
        "",
    ]
    return "\n".join(lines)


def should_skip_name(name: str) -> bool:
    return name in SKIP_RECURSIVE_NAMES or name.startswith(SKIP_RECURSIVE_PREFIXES)


def ignore_generated_noise(_directory: str, names: list[str]) -> set[str]:
    return {name for name in names if should_skip_name(name)}


def copy_environment_payload(src_dir: Path, dst_dir: Path) -> None:
    src_env = src_dir / "environment"
    if not src_env.is_dir():
        return

    for item in src_env.iterdir():
        if item.name in SKIP_ENVIRONMENT_NAMES or should_skip_name(item.name):
            continue
        target = dst_dir / item.name
        if item.is_dir():
            shutil.copytree(
                item,
                target,
                symlinks=True,
                ignore=ignore_generated_noise,
            )
        else:
            shutil.copy2(item, target)

    dockerfile = dst_dir / "Dockerfile"
    if dockerfile.is_file():
        lines = dockerfile.read_text(encoding="utf-8", errors="replace").splitlines()
        if lines and lines[0].startswith("# syntax=docker/dockerfile:"):
            dockerfile.write_text("\n".join(lines[1:]) + "\n", encoding="utf-8")

def copy_task_payload(src_dir: Path, dst_dir: Path) -> None:
    copy_environment_payload(src_dir, dst_dir)

    tests = src_dir / "tests"
    if tests.exists():
        shutil.copytree(tests, dst_dir / "tests", symlinks=True, ignore=ignore_generated_noise)


def write_executable(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | 0o755)


def build_run_tests_text(src_dir: Path) -> str:
    src_test = src_dir / "tests" / "test.sh"
    if src_test.is_file():
        return src_test.read_text(encoding="utf-8", errors="replace")
    return RUN_TESTS_TEXT


def build_solution_text(src_dir: Path) -> str:
    src_solution = src_dir / "solution" / "solve.sh"
    if src_solution.is_file():
        return src_solution.read_text(encoding="utf-8", errors="replace")
    return SOLUTION_TEXT


def convert_one_task(src_dir: Path, dst_dir: Path) -> None:
    config = load_tb2_config(src_dir)
    dst_dir.mkdir(parents=True, exist_ok=False)
    copy_task_payload(src_dir, dst_dir)
    (dst_dir / "task.yaml").write_text(build_task_yaml(src_dir, config), encoding="utf-8")
    (dst_dir / "docker-compose.yaml").write_text(DOCKER_COMPOSE_TEXT, encoding="utf-8")
    write_executable(dst_dir / "run-tests.sh", build_run_tests_text(src_dir))
    write_executable(dst_dir / "solution.sh", build_solution_text(src_dir))
    legacy_test_sh = dst_dir / "tests" / "test.sh"
    if legacy_test_sh.exists():
        legacy_test_sh.unlink()


def issue(task: str, severity: str, code: str, message: str) -> dict[str, str]:
    return {
        "task": task,
        "severity": severity,
        "code": code,
        "message": message,
    }


def validate_task_yaml_batch(task_yaml_paths: list[Path]) -> dict[str, str]:
    if not task_yaml_paths:
        return {}

    payload = json.dumps([str(path) for path in task_yaml_paths])
    code = (
        "import json\n"
        "from pathlib import Path\n"
        "from terminal_bench.handlers.trial_handler import Task\n"
        f"paths = json.loads({payload!r})\n"
        "errors = {}\n"
        "for path in paths:\n"
        "    try:\n"
        "        Task.from_yaml(Path(path))\n"
        "    except Exception as exc:\n"
        "        errors[path] = str(exc)\n"
        "print(json.dumps(errors))\n"
    )
    result = subprocess.run(
        ["uvx", "--from", "terminal-bench", "python", "-c", code],
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        message = (result.stdout + result.stderr).strip() or "Terminal-Bench validation failed"
        return {str(path): message for path in task_yaml_paths}
    try:
        return json.loads(result.stdout or "{}")
    except json.JSONDecodeError as exc:
        return {str(path): f"Invalid validation output: {exc}" for path in task_yaml_paths}


def validate_output(output_root: Path, run_model_validation: bool = True) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    task_dirs = sorted(path for path in output_root.iterdir() if path.is_dir())
    task_yaml_paths: list[Path] = []

    for task_dir in tqdm(task_dirs, desc="[INFO] Validating TB1 tasks", unit="task"):
        task_name = task_dir.name
        for rel_path in REQUIRED_TB1_FILES:
            path = task_dir / rel_path
            if not path.is_file():
                issues.append(issue(task_name, "ERROR", "missing_required_file", rel_path))

        for rel_path in FORBIDDEN_TB1_FILES:
            path = task_dir / rel_path
            if path.exists():
                issues.append(
                    issue(
                        task_name,
                        "ERROR",
                        "forbidden_output_path",
                        f"{rel_path} should not exist in flattened TB1 output",
                    )
                )

        for path in task_dir.rglob("*"):
            if should_skip_name(path.name):
                issues.append(
                    issue(
                        task_name,
                        "ERROR",
                        "forbidden_metadata_path",
                        str(path.relative_to(task_dir)),
                    )
                )

        run_tests = task_dir / "run-tests.sh"
        if run_tests.is_file():
            text = run_tests.read_text(encoding="utf-8", errors="replace")
            if "pytest" not in text or "-rA" not in text:
                issues.append(
                    issue(
                        task_name,
                        "ERROR",
                        "pytest_parser_output_missing",
                        "run-tests.sh should run pytest with -rA for TB1 pytest parser",
                    )
                )

        compose = task_dir / "docker-compose.yaml"
        if compose.is_file():
            text = compose.read_text(encoding="utf-8", errors="replace")
            if "services:" not in text or "client:" not in text:
                issues.append(
                    issue(task_name, "ERROR", "invalid_compose", "missing services.client")
                )
            if "context: ." not in text:
                issues.append(
                    issue(
                        task_name,
                        "ERROR",
                        "invalid_compose_context",
                        "docker-compose.yaml should build from context: .",
                    )
                )
            if "context: ./environment" in text:
                issues.append(
                    issue(
                        task_name,
                        "ERROR",
                        "legacy_environment_context",
                        "docker-compose.yaml still points at ./environment",
                    )
                )

        if run_model_validation and (task_dir / "task.yaml").is_file():
            task_yaml_text = (task_dir / "task.yaml").read_text(
                encoding="utf-8", errors="replace"
            )
            expected_agent_timeout = f"max_agent_timeout_sec: {FIXED_TIMEOUT_SEC:.1f}"
            expected_test_timeout = f"max_test_timeout_sec: {FIXED_TIMEOUT_SEC:.1f}"
            if expected_agent_timeout not in task_yaml_text:
                issues.append(
                    issue(
                        task_name,
                        "ERROR",
                        "invalid_agent_timeout",
                        f"task.yaml should contain {expected_agent_timeout}",
                    )
                )
            if expected_test_timeout not in task_yaml_text:
                issues.append(
                    issue(
                        task_name,
                        "ERROR",
                        "invalid_test_timeout",
                        f"task.yaml should contain {expected_test_timeout}",
                    )
                )
            task_yaml_paths.append(task_dir / "task.yaml")

    if run_model_validation:
        validation_errors = validate_task_yaml_batch(task_yaml_paths)
        for path_text, message in sorted(validation_errors.items()):
            task_name = Path(path_text).parent.name
            issues.append(
                issue(
                    task_name,
                    "ERROR",
                    "invalid_task_yaml",
                    message or "Terminal-Bench Task.from_yaml validation failed",
                )
            )

    return issues


def add_tar_entry(tar: tarfile.TarFile, path: Path, arcname: Path) -> None:
    if should_skip_name(path.name):
        return
    info = tar.gettarinfo(str(path), arcname=str(arcname))
    info.uid = 0
    info.gid = 0
    info.uname = ""
    info.gname = ""
    info.pax_headers = {}
    if path.is_file():
        with path.open("rb") as handle:
            tar.addfile(info, handle)
    else:
        tar.addfile(info)


def package_output(output_root: Path, package_path: Path) -> None:
    package_path.parent.mkdir(parents=True, exist_ok=True)
    if package_path.exists():
        package_path.unlink()

    root_arcname = Path(output_root.name)
    with tarfile.open(package_path, "w:gz") as tar:
        add_tar_entry(tar, output_root, root_arcname)
        for path in sorted(output_root.rglob("*")):
            rel_path = path.relative_to(output_root)
            if any(should_skip_name(part) for part in rel_path.parts):
                continue
            add_tar_entry(tar, path, root_arcname / rel_path)


def validate_package(package_path: Path) -> list[str]:
    bad_entries: list[str] = []
    with tarfile.open(package_path, "r:gz") as tar:
        for member in tar.getmembers():
            parts = Path(member.name).parts
            if any(should_skip_name(part) for part in parts):
                bad_entries.append(member.name)
    return bad_entries


def write_report(
    input_root: Path,
    output_root: Path,
    task_count: int,
    issues: list[dict[str, str]],
    report_json: Path,
    issues_csv: Path,
) -> None:
    severity_counts = Counter(item["severity"] for item in issues)
    code_counts = Counter(item["code"] for item in issues)
    report = {
        "input_root": str(input_root),
        "output_root": str(output_root),
        "task_count": task_count,
        "severity_counts": dict(sorted(severity_counts.items())),
        "code_counts": dict(sorted(code_counts.items())),
        "issues": issues,
    }

    report_json.parent.mkdir(parents=True, exist_ok=True)
    report_json.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    issues_csv.parent.mkdir(parents=True, exist_ok=True)
    with issues_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["task", "severity", "code", "message"])
        writer.writeheader()
        writer.writerows(issues)


def prepare_output_dir(path: Path, overwrite: bool) -> None:
    if path.exists():
        if not overwrite:
            raise FileExistsError(
                f"Output root already exists: {path}. Use --overwrite to rebuild it."
            )
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=False)


def main() -> int:
    args = parse_args()
    input_root = args.input_root
    output_root = args.output_root

    if not input_root.is_dir() and not args.check_only:
        print(f"[ERROR] Input root does not exist: {input_root}", file=sys.stderr)
        return 2
    if args.check_only and not output_root.is_dir():
        print(f"[ERROR] Output root does not exist: {output_root}", file=sys.stderr)
        return 2

    if not args.check_only:
        task_dirs = sorted(path for path in input_root.iterdir() if path.is_dir())
        prepare_output_dir(output_root, args.overwrite)
        for src_dir in tqdm(task_dirs, desc="[INFO] Converting tasks", unit="task"):
            convert_one_task(src_dir, output_root / src_dir.name)
    else:
        task_dirs = sorted(path for path in output_root.iterdir() if path.is_dir())

    issues = validate_output(output_root)
    write_report(
        input_root=input_root,
        output_root=output_root,
        task_count=len(task_dirs),
        issues=issues,
        report_json=args.report_json,
        issues_csv=args.issues_csv,
    )

    severity_counts = Counter(item["severity"] for item in issues)
    print("------ TB2 to TB1 Conversion ------")
    print(f"[INFO] input_root={input_root}")
    print(f"[INFO] output_root={output_root}")
    print(f"[INFO] task_count={len(task_dirs)}")
    print(f"[INFO] severity_counts={dict(sorted(severity_counts.items()))}")
    print(f"[INFO] report_json={args.report_json}")
    print(f"[INFO] issues_csv={args.issues_csv}")

    if severity_counts.get("ERROR", 0):
        print("[WARNING] Conversion completed with validation errors.")
        return 1

    if args.package:
        package_output(output_root, args.package_path)
        bad_entries = validate_package(args.package_path)
        print(f"[INFO] package_path={args.package_path}")
        if bad_entries:
            for entry in bad_entries[:20]:
                print(f"[ERROR] forbidden package entry: {entry}", file=sys.stderr)
            print("[WARNING] Package contains forbidden macOS/generated metadata.")
            return 1
        print("[COMPLETED] Package created without macOS metadata files.")

    print("[COMPLETED] Conversion completed without validation errors.")
    return 0


if __name__ == "__main__":
    os.chdir(Path(__file__).resolve().parents[1])
    sys.exit(main())
