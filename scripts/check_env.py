from __future__ import annotations

import importlib
import sys


REQUIRED_MODULES = [
    ("fastapi", "fastapi"),
    ("uvicorn", "uvicorn"),
    ("pydantic", "pydantic"),
    ("annotated_types", "annotated-types"),
    ("typing_inspection", "typing-inspection"),
    ("dateutil", "python-dateutil"),
    ("pymilvus", "pymilvus"),
    ("numpy", "numpy"),
    ("sklearn", "scikit-learn"),
]


def main() -> int:
    missing = []
    for module_name, package_name in REQUIRED_MODULES:
        try:
            importlib.import_module(module_name)
        except Exception as exc:
            missing.append((module_name, package_name, f"{type(exc).__name__}: {exc}"))

    if not missing:
        return 0

    print("Missing or broken Python dependencies:", file=sys.stderr)
    for module_name, package_name, error in missing:
        print(f"  - import {module_name!r} failed: {error}", file=sys.stderr)

    packages = " ".join(f'"{package_name}"' for _, package_name, _ in missing)
    print("", file=sys.stderr)
    print("Fix current conda environment with:", file=sys.stderr)
    print(f"  PYTHONNOUSERSITE=1 python -m pip install --no-user {packages}", file=sys.stderr)
    print("", file=sys.stderr)
    print("Or sync the environment file:", file=sys.stderr)
    print("  bash scripts/create_conda_env.sh environment.cpu.yml", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
