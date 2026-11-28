import argparse
from pathlib import Path

from config.errors import AgenticConfigError
from config.loader import parse_config_contents, set_active_config_format
from config.runtime import (
    SOURCE_CONFIG_NAME,
    XML_SOURCE_CONFIG_NAME,
    workspace_dir,
)
from config.validator import validate_config


def pull(args: argparse.Namespace) -> int:
    if args.mode not in ("toml", "xml"):
        raise AgenticConfigError(
            f"Unsupported configuration mode {args.mode!r}; "
            "supported modes: toml, xml."
        )

    source = Path(args.location).expanduser()
    if not source.is_absolute():
        source = Path.cwd() / source
    if not source.is_file():
        raise AgenticConfigError(
            f"Configuration source {str(source)!r} does not exist or is not a file."
        )

    try:
        contents = source.read_bytes()
    except OSError as exc:
        raise AgenticConfigError(
            f"Cannot read configuration source {str(source)!r}: {exc}"
        ) from exc

    parsed = parse_config_contents(contents, args.mode, str(source))
    validate_config(parsed, source=str(source))

    workspace = workspace_dir()
    destination = workspace / (
        SOURCE_CONFIG_NAME if args.mode == "toml" else XML_SOURCE_CONFIG_NAME
    )
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise AgenticConfigError(
            f"Cannot create configuration workspace {str(destination.parent)!r}: {exc}"
        ) from exc

    created = False
    try:
        with destination.open("xb") as imported:
            created = True
            imported.write(contents)
    except FileExistsError as exc:
        raise AgenticConfigError(
            f"Imported configuration already exists at {str(destination)!r}; "
            "it was left unchanged."
        ) from exc
    except OSError as exc:
        cleanup_error = None
        if created and destination.exists():
            try:
                destination.unlink()
            except OSError as cleanup_exc:
                cleanup_error = cleanup_exc
        detail = f"Cannot import configuration to {str(destination)!r}: {exc}"
        if cleanup_error is not None:
            detail += (
                f" The incomplete destination could not be removed: "
                f"{cleanup_error}"
            )
        raise AgenticConfigError(
            detail
        ) from exc

    try:
        set_active_config_format(args.mode, workspace)
    except AgenticConfigError as exc:
        cleanup_error = None
        try:
            destination.unlink()
        except OSError as cleanup_exc:
            cleanup_error = cleanup_exc
        detail = f"Imported configuration could not be activated: {exc}"
        if cleanup_error is not None:
            detail += (
                f" The imported file {str(destination)!r} could not be removed: "
                f"{cleanup_error}"
            )
        raise AgenticConfigError(detail) from exc

    print(f"Imported and validated configuration: {destination}")
    return 0
