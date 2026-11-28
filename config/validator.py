from dataclasses import dataclass
from typing import Any, Dict, Tuple

from config.errors import AgenticConfigError


@dataclass(frozen=True)
class AgentDefinition:
    name: str
    provider: str


@dataclass(frozen=True)
class AgenticConfig:
    database_name: str
    server_name: str
    port: int
    debug: bool
    agents: Tuple[AgentDefinition, ...]


def _required_string(section: Dict[str, Any], key: str, label: str) -> str:
    value = section.get(key)
    if not isinstance(value, str) or not value.strip():
        raise AgenticConfigError(
            f"{label}.{key} must be a non-empty string."
        )
    return value.strip()


def validate_config(
    data: Dict[str, Any],
    source: str = "configuration",
) -> AgenticConfig:
    agentic = data.get("agentic")
    if not isinstance(agentic, dict):
        raise AgenticConfigError(
            f"{source} must contain an [agentic] table."
        )

    database_name = _required_string(agentic, "db-name", "agentic")
    server_name = _required_string(agentic, "server-name", "agentic")

    defaults = agentic.get("defaults", {})
    if not isinstance(defaults, dict):
        raise AgenticConfigError("agentic.defaults must be a table.")

    port = defaults.get("port", 3000)
    if isinstance(port, bool) or not isinstance(port, int):
        raise AgenticConfigError("agentic.defaults.port must be an integer.")
    if not 0 <= port <= 65535:
        raise AgenticConfigError(
            "agentic.defaults.port must be between 0 and 65535."
        )

    debug = defaults.get("debug", False)
    if not isinstance(debug, bool):
        raise AgenticConfigError("agentic.defaults.debug must be a boolean.")

    if "agents" in agentic and "agents" in defaults:
        raise AgenticConfigError(
            "Define agents in either [agentic] or [agentic.defaults], not both."
        )
    agents_value = agentic.get("agents", defaults.get("agents", []))
    if not isinstance(agents_value, list):
        raise AgenticConfigError("agentic agents must be an array of tables.")

    agents = []
    agent_names = set()
    for index, value in enumerate(agents_value):
        label = f"agentic agents[{index}]"
        if not isinstance(value, dict):
            raise AgenticConfigError(f"{label} must be a table.")
        name = _required_string(value, "name", label)
        provider = _required_string(value, "provider", label)
        if name in agent_names:
            raise AgenticConfigError(
                f"{label}.name duplicates another configured agent."
            )
        agent_names.add(name)
        agents.append(AgentDefinition(name=name, provider=provider))

    return AgenticConfig(
        database_name=database_name,
        server_name=server_name,
        port=port,
        debug=debug,
        agents=tuple(agents),
    )
