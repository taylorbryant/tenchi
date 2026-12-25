"""Isolated working-tree policy step for `tenchi check`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ._openapi_operations import OperationError
from ._verification_policy import (
    current_verification_policy,
    optional_stage_targets,
    undeclared_composed_stages,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", required=True)
    parser.add_argument("--tools", required=True)
    parser.add_argument("--evaluations", required=True)
    args = parser.parse_args()
    targets = optional_stage_targets(
        jobs=args.jobs, tools=args.tools, evaluations=args.evaluations
    )
    root = Path.cwd()
    try:
        _, policy = current_verification_policy(root, targets)
        findings = undeclared_composed_stages(root, policy, targets)
    except OperationError as exc:
        print(exc, file=sys.stderr)
        return 1
    for _, message in findings:
        print(message, file=sys.stderr)
    return int(bool(findings))


if __name__ == "__main__":
    raise SystemExit(main())
