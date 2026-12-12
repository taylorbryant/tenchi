"""Validated JSON output and error rendering shared by CLI commands."""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping

from ._agent_protocol import AgentResultName, validate_agent_result
from ._cli_results import (
    AgentOperationErrorCode,
    AgentOperationErrorDetails,
    AgentOperationErrorResult,
    AgentOperationName,
)


def print_agent_json(
    result_name: AgentResultName,
    value: Mapping[str, object],
) -> None:
    print(json.dumps(validate_agent_result(result_name, value), indent=2))


def print_operation_error(
    *,
    operation: AgentOperationName,
    code: AgentOperationErrorCode,
    message: str,
    details: AgentOperationErrorDetails | None,
) -> None:
    print_agent_json(
        "operation_error",
        AgentOperationErrorResult(
            operation=operation,
            code=code,
            message=message,
            details=details,
        ).as_dict(),
    )


def render_operation_error(
    *,
    operation: AgentOperationName,
    code: AgentOperationErrorCode,
    message: str,
    details: AgentOperationErrorDetails | None,
    as_json: bool,
    human_message: str,
) -> int:
    if as_json:
        print_operation_error(
            operation=operation,
            code=code,
            message=message,
            details=details,
        )
    else:
        fail(human_message)
    return 1


def fail(message: str) -> None:
    print(message, file=sys.stderr)
