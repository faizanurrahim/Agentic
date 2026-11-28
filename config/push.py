from dataclasses import dataclass
from typing import Any, Dict, Optional, Union

from config.errors import AgenticConfigError


@dataclass(frozen=True)
class PushTarget:
    destination_type: str
    destination: str
    output_format: str


def parse_push_setting_value(setting: str) -> Dict[str, str]:
    if not isinstance(setting, str) or not setting.strip():
        raise AgenticConfigError("The push setting must be a non-empty string.")

    origin, separator, remainder = setting.strip().partition(":")
    if not separator:
        raise AgenticConfigError(
            "Invalid push setting; expected TYPE:DESTINATION:FORMAT."
        )
    path, separator, output_format = remainder.rpartition(":")
    if not separator or not origin.strip() or not path.strip() or not output_format.strip():
        raise AgenticConfigError(
            "Invalid push setting; expected TYPE:DESTINATION:FORMAT."
        )
    return {
        "origin": origin.strip(),
        "path": path.strip(),
        "format": output_format.strip(),
    }


def get_push_setting(config: Dict[str, Any]) -> Dict[str, str]:
    agentic = config.get("agentic")
    if not isinstance(agentic, dict):
        raise AgenticConfigError("The active configuration has no [agentic] table.")

    defaults = agentic.get("defaults", {})
    if not isinstance(defaults, dict):
        raise AgenticConfigError("agentic.defaults must be a table.")
    if "push" in agentic and "push" in defaults:
        raise AgenticConfigError(
            "Define push in either [agentic] or [agentic.defaults], not both."
        )

    if "push" in agentic:
        value = agentic["push"]
    elif "push" in defaults:
        value = defaults["push"]
    else:
        raise AgenticConfigError(
            "The active configuration has no push setting. Add a value such as "
            '"push = \"local:config.toml:toml\".'
        )
    if isinstance(value, str):
        value = parse_push_setting_value(value)
    if not isinstance(value, dict):
        raise AgenticConfigError(
            "The push setting must define origin, path, and format."
        )

    normalized = {}
    for key in ("origin", "path", "format"):
        field = value.get(key)
        if not isinstance(field, str) or not field.strip():
            raise AgenticConfigError(
                f"The push setting requires a non-empty {key!r} value."
            )
        normalized[key] = field.strip()
    return normalized


def parse_push_target(
    setting: Union[str, Dict[str, Any]],
    location_override: Optional[str] = None,
    format_override: Optional[str] = None,
) -> PushTarget:
    settings = (
        parse_push_setting_value(setting)
        if isinstance(setting, str)
        else get_push_setting({"agentic": {"defaults": {"push": setting}}})
    )
    destination_type = settings["origin"].lower()
    destination = settings["path"]
    output_format = settings["format"].lower()

    if location_override is not None:
        if not location_override.strip():
            raise AgenticConfigError("The push destination override cannot be empty.")
        destination = location_override.strip()
    if format_override is not None:
        if not format_override.strip():
            raise AgenticConfigError("The push format override cannot be empty.")
        output_format = format_override.strip().lower()

    if destination_type != "local":
        raise AgenticConfigError(
            f"Unsupported push destination type {destination_type!r}; "
            "only 'local' is supported."
        )
    if output_format not in ("toml", "xml"):
        raise AgenticConfigError(
            f"Unsupported push format {output_format!r}; "
            "supported formats are 'toml' and 'xml'."
        )
    if not destination:
        raise AgenticConfigError("The push destination cannot be empty.")

    return PushTarget(
        destination_type=destination_type,
        destination=destination,
        output_format=output_format,
    )
