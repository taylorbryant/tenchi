"""Previewable, create-only adoption of optional application capabilities."""

from __future__ import annotations

from pathlib import Path
from stat import S_ISDIR

from ._cli_operations import (
    _write_files_transactionally,  # pyright: ignore[reportPrivateUsage]
)
from ._cli_results import MakeResult
from .scaffold import ADOPTABLE_CAPABILITIES, capability_files


def make_capability_result(root: Path, *, name: str, dry_run: bool) -> MakeResult:
    """Plan or create optional composition and evidence without importing the app."""
    root = root.resolve()

    def failure(message: str) -> MakeResult:
        return MakeResult(
            root=str(root),
            artifact="capability",
            name=name,
            feature=None,
            dry_run=dry_run,
            ok=False,
            files=(),
            next_steps=(),
            error=f"tenchi make capability: {message}",
        )

    if name not in ADOPTABLE_CAPABILITIES:
        choices = ", ".join(ADOPTABLE_CAPABILITIES)
        return failure(f"unsupported capability {name!r}. Choose one of {choices}.")

    files = capability_files(name)
    # A package can also define the composition module. Refuse every conflict before
    # writing anything, including dangling links and links in parent paths.
    conflicts: set[str] = set()
    try:
        for relative in (*files, f"app/server/{name}"):
            destination = root / relative
            if _path_mode(destination) is not None:
                conflicts.add(relative)
            for parent in destination.parents:
                if parent == root:
                    break
                mode = _path_mode(parent)
                if mode is not None and not S_ISDIR(mode):
                    conflicts.add(parent.relative_to(root).as_posix())
        server_mode = _path_mode(root / "app/server")
    except OSError as exc:
        return failure(f"could not inspect application paths: {exc}")
    if conflicts:
        return failure(
            "refusing existing or unsafe paths: "
            + ", ".join(sorted(conflicts))
            + f". No files were created. See https://tenchi.io/{name}"
        )
    if server_mode is None or not S_ISDIR(server_mode):
        return failure("app/server/ not found. Run this from an application root.")

    if not dry_run:
        write_error = _write_files_transactionally(root, files)
        if write_error is not None:
            return failure(f"could not create files: {write_error}")

    return MakeResult(
        root=str(root),
        artifact="capability",
        name=name,
        feature=None,
        dry_run=dry_run,
        ok=True,
        files=tuple(files),
        next_steps=_adoption_steps(name),
    )


def _adoption_steps(name: str) -> tuple[str, ...]:
    wiring = (
        (
            "Declare job() messages in app/features/<name>/jobs.py. Bind each "
            "consumer with job_handler() inside job_group() in app/server/jobs.py.",
            "Use job_message() before enqueueing. For transactional handoff, "
            "write the outbox row in the same transaction as the state change.",
        )
        if name == "jobs"
        else (
            "Declare tool() contracts and tool_handler() bindings in "
            "app/features/<name>/tools.py. Import the feature tool group in "
            "app/server/tools.py and compose it with tool_group().",
            "Supply authenticated identity through app-owned context wiring "
            "when invoking tools. Keep authorization in the use cases.",
        )
    )
    return (
        f"In tenchi.toml, add or set {name} = true inside [verify], preserving "
        "all other stages. If there is no policy file, the built-in policy "
        f"already requires {name} while app/server/{name}.py exists.",
        f"For a new feature, run tenchi make feature <name> --with {name}.",
        *wiring,
        f"Review the manifest with tenchi {name} --diff {name}.json before "
        f"accepting changes with tenchi {name} --write {name}.json.",
        "Run tenchi check, then tenchi verify --base-ref <ref> using the "
        f"commit before adoption. A baseline without app/server/{name}.py "
        f"or app/server/{name}/__init__.py records {name} as a first adoption.",
    )


def _path_mode(path: Path) -> int | None:
    """Distinguish missing paths from errors consistently on Python 3.12+."""
    try:
        return path.lstat().st_mode
    except (FileNotFoundError, NotADirectoryError):
        return None
