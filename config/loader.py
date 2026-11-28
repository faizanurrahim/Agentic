import copy
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from config.errors import AgenticConfigError
from config.push import parse_push_setting_value
from config.runtime import (
    ACTIVE_CONFIG_FORMAT_NAME,
    SOURCE_CONFIG_NAME,
    XML_SOURCE_CONFIG_NAME,
    workspace_dir,
)
from config.validator import AgenticConfig, validate_config

try:
    import tomllib
except ImportError:
    try:
        import tomli as tomllib
    except ImportError as exc:
        raise RuntimeError(
            "TOML support requires Python 3.11+ or the 'tomli' package."
        ) from exc


def parse_toml(contents: bytes, source: str) -> Dict[str, Any]:
    try:
        text = contents.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise AgenticConfigError(
            f"Configuration file {source!r} must be UTF-8 encoded."
        ) from exc

    try:
        parsed = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise AgenticConfigError(
            f"Invalid TOML in {source!r}: {exc}"
        ) from exc

    if not isinstance(parsed, dict):
        raise AgenticConfigError(
            f"Configuration file {source!r} must contain a TOML table."
        )
    return parsed


def read_toml(path: Path) -> Dict[str, Any]:
    try:
        contents = path.read_bytes()
    except OSError as exc:
        raise AgenticConfigError(
            f"Cannot read configuration file {str(path)!r}: {exc}"
        ) from exc
    return parse_toml(contents, str(path))


def normalize_config(data: Dict[str, Any]) -> Dict[str, Any]:
    normalized = copy.deepcopy(data)
    agentic = normalized.get("agentic")
    if not isinstance(agentic, dict):
        return normalized

    defaults = agentic.get("defaults", {})
    if not isinstance(defaults, dict):
        return normalized

    if "push" in agentic:
        if "push" in defaults:
            raise AgenticConfigError(
                "Define push in either [agentic] or [agentic.defaults], not both."
            )
        defaults["push"] = agentic.pop("push")
        agentic["defaults"] = defaults

    if isinstance(defaults.get("push"), str):
        defaults["push"] = parse_push_setting_value(defaults["push"])
    return normalized


def parse_xml(contents: bytes, source: str) -> Dict[str, Any]:
    from config.xml_config import parse_xml as parse_xml_document

    return parse_xml_document(contents, source)


def read_config_file(path: Path, mode: str) -> Dict[str, Any]:
    try:
        contents = path.read_bytes()
    except OSError as exc:
        raise AgenticConfigError(
            f"Cannot read configuration file {str(path)!r}: {exc}"
        ) from exc
    return parse_config_contents(contents, mode, str(path))


def parse_config_contents(
    contents: bytes,
    mode: str,
    source: str,
) -> Dict[str, Any]:
    if mode == "toml":
        parsed = parse_toml(contents, source)
    elif mode == "xml":
        parsed = parse_xml(contents, source)
    else:
        raise AgenticConfigError(
            f"Unsupported configuration format {mode!r}; "
            "supported formats are 'toml' and 'xml'."
        )
    return normalize_config(parsed)


def load_active_config(
    root: Optional[Path] = None,
) -> Tuple[Dict[str, Any], Path, str]:
    workspace = workspace_dir(root)
    format_path = workspace / ACTIVE_CONFIG_FORMAT_NAME
    try:
        if format_path.is_file():
            mode = format_path.read_text(encoding="ascii").strip().lower()
        elif (workspace / SOURCE_CONFIG_NAME).is_file():
            mode = "toml"
        elif (workspace / XML_SOURCE_CONFIG_NAME).is_file():
            mode = "xml"
        else:
            raise AgenticConfigError(
                f"Active configuration is missing in {str(workspace)!r}; "
                "run 'agentic pull -l config.toml -m toml' or "
                "'agentic pull -l config.xml -m xml' first."
            )
    except (OSError, UnicodeDecodeError) as exc:
        raise AgenticConfigError(
            f"Cannot read active configuration format {str(format_path)!r}: {exc}"
        ) from exc

    if mode not in ("toml", "xml"):
        raise AgenticConfigError(
            f"Unsupported active configuration format {mode!r} in "
            f"{str(format_path)!r}."
        )
    path = workspace / (
        SOURCE_CONFIG_NAME if mode == "toml" else XML_SOURCE_CONFIG_NAME
    )
    if not path.is_file():
        raise AgenticConfigError(
            f"Active {mode.upper()} configuration is missing at {str(path)!r}."
        )
    return read_config_file(path, mode), path, mode


def set_active_config_format(mode: str, workspace: Path) -> None:
    if mode not in ("toml", "xml"):
        raise AgenticConfigError(f"Unsupported configuration format {mode!r}.")

    marker = workspace / ACTIVE_CONFIG_FORMAT_NAME
    temporary_path = None
    try:
        file_descriptor, temporary_name = tempfile.mkstemp(
            prefix=".active-format-",
            suffix=".tmp",
            dir=str(workspace),
        )
        temporary_path = Path(temporary_name)
        with os.fdopen(file_descriptor, "w", encoding="ascii") as output:
            output.write(mode)
            output.write("\n")
        os.replace(str(temporary_path), str(marker))
    except OSError as exc:
        cleanup_error = None
        if temporary_path is not None and temporary_path.exists():
            try:
                temporary_path.unlink()
            except OSError as cleanup_exc:
                cleanup_error = cleanup_exc
        detail = f"Cannot activate {mode.upper()} configuration: {exc}"
        if cleanup_error is not None:
            detail += (
                f" Temporary file {str(temporary_path)!r} could not be removed: "
                f"{cleanup_error}"
            )
        raise AgenticConfigError(detail) from exc


def load_config(path: Path) -> AgenticConfig:
    return validate_config(
        normalize_config(read_toml(path)),
        source=str(path),
    )
