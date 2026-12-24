"""Load job or tool groups without confusing missing dependencies with first use."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

from ._openapi_operations import OperationError, isolated_project_imports
from ._targets import optional_target_absent


class MissingCapabilityError(OperationError):
    """A convention target is absent in an existing application."""

    def __init__(self, name: str) -> None:
        self.preview = f"tenchi make capability {name} --dry-run"
        super().__init__(
            f"app/server/{name}.py is absent. Preview first-time setup with "
            f"{self.preview} or specify the existing target with --{name}."
        )


def load_manifest_group[GroupT](
    root: Path, target: str, group_type: type[GroupT], *, default: str
) -> GroupT:
    resolved_root = root.resolve()
    module_name, separator, attribute = target.partition(":")
    if not separator or not module_name or not attribute:
        raise OperationError(f"expected module:attribute, got {target!r}")

    with isolated_project_imports(resolved_root, module_names=(module_name,)):
        root_string = str(resolved_root)
        if root_string in sys.path:
            sys.path.remove(root_string)
        sys.path.insert(0, root_string)
        try:
            module = importlib.import_module(module_name)
        except Exception as exc:
            if (
                isinstance(exc, ModuleNotFoundError)
                and exc.name == module_name
                and (resolved_root / "app/server").is_dir()
                and optional_target_absent(resolved_root, target, default)
            ):
                raise MissingCapabilityError(attribute) from exc
            raise OperationError(f"could not import {module_name!r}: {exc}") from exc
        if not hasattr(module, attribute):
            raise OperationError(
                f"module {module_name!r} has no attribute {attribute!r}"
            )
        group: object = getattr(module, attribute)
        if not isinstance(group, group_type):
            raise OperationError(
                f"{target!r} is not a tenchi {group_type.__name__} "
                f"(got {type(group).__name__})"
            )
        return group
