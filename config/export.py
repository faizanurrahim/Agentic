import os
import tempfile
from pathlib import Path
from typing import Dict , Any

from config.errors import AgenticConfigError
from config.loader import read_config_file
from config.push import PushTarget
from config.toml_writer import dumps_toml
from config.xml_config import dumps_xml
from config.validator import validate_config


def export_local_config(
    config: Dict[str, Any],
    target: PushTarget,
    active_config_path: Path,
) -> Path:
    if target.destination_type != "local":
        raise AgenticConfigError(
            f"Unsupported push destination type {target.destination_type!r}."
        )
    if target.output_format not in ("toml", "xml"):
        raise AgenticConfigError(
            f"Unsupported push format {target.output_format!r}."
        )
    if "\x00" in target.destination:
        raise AgenticConfigError(
            "Invalid push destination: path contains a null character."
        )

    destination = target.destination
    try:
        destination = Path(target.destination).expanduser()
        if not destination.is_absolute():
            destination = Path.cwd() / destination
        if destination.is_symlink():
            raise AgenticConfigError(
                f"Refusing to export through a symbolic link: {destination}"
            )
        destination = destination.resolve()
        active_config_path = active_config_path.resolve()
    except (OSError, RuntimeError, ValueError) as exc:
        raise AgenticConfigError(
            f"Invalid push destination {str(destination)!r}: {exc}"
        ) from exc

    if destination == active_config_path:
        raise AgenticConfigError(
            "The push destination cannot be the active configuration file."
        )

    try:
        destination_exists = destination.exists()
        if destination_exists:
            if not destination.is_file():
                raise AgenticConfigError(
                    f"Push destination {str(destination)!r} is not a regular file."
                )
            formats = (
                ("toml", "xml")
                if target.output_format == "toml"
                else ("xml", "toml")
            )
            valid_existing_config = False
            last_error = None
            for existing_format in formats:
                try:
                    existing_config = read_config_file(
                        destination,
                        existing_format,
                    )
                    validate_config(existing_config, source=str(destination))
                    valid_existing_config = True
                    break
                except AgenticConfigError as exc:
                    last_error = exc
            if not valid_existing_config:
                raise AgenticConfigError(
                    f"Refusing to overwrite unrelated file "
                    f"{str(destination)!r}: {last_error}"
                )
    except OSError as exc:
        raise AgenticConfigError(
            f"Cannot inspect push destination {str(destination)!r}: {exc}"
        ) from exc

    if target.output_format == "toml":
        contents = dumps_toml(config).encode("utf-8")
    elif target.output_format == "xml":
        contents = dumps_xml(config)
    else:
        raise AgenticConfigError(
            f"Unsupported push format {target.output_format!r}."
        )
    temporary_path = None
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        file_descriptor, temporary_name = tempfile.mkstemp(
            prefix=".agentic-push-",
            suffix=".tmp",
            dir=str(destination.parent),
        )
        temporary_path = Path(temporary_name)
        with os.fdopen(file_descriptor, "wb") as output:
            output.write(contents)
        os.replace(str(temporary_path), str(destination))
    except (OSError, ValueError) as exc:
        cleanup_error = None
        if temporary_path is not None and temporary_path.exists():
            try:
                temporary_path.unlink()
            except OSError as cleanup_exc:
                cleanup_error = cleanup_exc
        detail = f"Cannot export TOML to {str(destination)!r}: {exc}"
        if cleanup_error is not None:
            detail += (
                f" Temporary file {str(temporary_path)!r} could not be removed: "
                f"{cleanup_error}"
            )
        raise AgenticConfigError(detail) from exc

    return destination
