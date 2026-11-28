import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from config.errors import AgenticConfigError
from config.validator import AgentDefinition, AgenticConfig


WORKSPACE_NAME = ".agentic"
SOURCE_CONFIG_NAME = "config.toml"
XML_SOURCE_CONFIG_NAME = "config.xml"
ACTIVE_CONFIG_FORMAT_NAME = "active-format"
RUNTIME_CONFIG_NAME = "runtime.json"


@dataclass(frozen=True)
class RuntimeConfig:
    server_name: str
    port: int
    debug: bool
    database_path: Path
    agents: Tuple[AgentDefinition, ...]


def workspace_dir(root: Optional[Path] = None) -> Path:
    return (root or Path.cwd()) / WORKSPACE_NAME


def _inside_workspace(path: Path, workspace: Path) -> Path:
    resolved_workspace = workspace.resolve()
    resolved_path = path.resolve()
    if resolved_path == resolved_workspace:
        raise AgenticConfigError("agentic.db-name must identify a database file.")
    try:
        resolved_path.relative_to(resolved_workspace)
    except ValueError as exc:
        raise AgenticConfigError(
            "The database path must resolve inside the .agentic workspace."
        ) from exc
    return resolved_path


def build_runtime_config(
    config: AgenticConfig,
    root: Optional[Path] = None,
) -> RuntimeConfig:
    workspace = workspace_dir(root)
    database_name = Path(config.database_name)
    if (
        database_name.is_absolute()
        or database_name.drive
        or database_name == Path(".")
    ):
        raise AgenticConfigError("agentic.db-name must be a relative path.")
    database_path = _inside_workspace(
        workspace / database_name,
        workspace,
    )
    return RuntimeConfig(
        server_name=config.server_name,
        port=config.port,
        debug=config.debug,
        database_path=database_path,
        agents=config.agents,
    )


def _runtime_data(runtime: RuntimeConfig) -> Dict[str, Any]:
    return {
        "schema_version": 1,
        "server_name": runtime.server_name,
        "port": runtime.port,
        "debug": runtime.debug,
        "database_path": str(runtime.database_path),
        "agents": [
            {"name": agent.name, "provider": agent.provider}
            for agent in runtime.agents
        ],
    }


def write_runtime_config(runtime: RuntimeConfig, destination: Path) -> None:
    temporary_path = None
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        file_descriptor, temporary_name = tempfile.mkstemp(
            prefix=".runtime-",
            suffix=".tmp",
            dir=str(destination.parent),
        )
        temporary_path = Path(temporary_name)
        with os.fdopen(file_descriptor, "w", encoding="utf-8") as output:
            json.dump(_runtime_data(runtime), output, indent=2)
            output.write("\n")
        os.replace(str(temporary_path), str(destination))
    except OSError as exc:
        cleanup_error = None
        if temporary_path is not None and temporary_path.exists():
            try:
                temporary_path.unlink()
            except OSError as cleanup_exc:
                cleanup_error = cleanup_exc
        detail = f"Cannot write runtime configuration {str(destination)!r}: {exc}"
        if cleanup_error is not None:
            detail += (
                f" Temporary file {str(temporary_path)!r} could not be removed: "
                f"{cleanup_error}"
            )
        raise AgenticConfigError(detail) from exc


def load_runtime_config(
    path: Path,
    root: Optional[Path] = None,
) -> RuntimeConfig:
    try:
        with path.open("r", encoding="utf-8") as source:
            data = json.load(source)
    except FileNotFoundError as exc:
        raise AgenticConfigError(
            "Runtime configuration is missing. Run "
            "'agentic pull -l config.toml -m toml' and then "
            "'agentic build config' first."
        ) from exc
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AgenticConfigError(
            f"Cannot load runtime configuration {str(path)!r}: {exc}. "
            "Run 'agentic build config' to regenerate it."
        ) from exc

    schema_version = data.get("schema_version") if isinstance(data, dict) else None
    if (
        not isinstance(data, dict)
        or isinstance(schema_version, bool)
        or not isinstance(schema_version, int)
        or schema_version != 1
    ):
        raise AgenticConfigError(
            f"Runtime configuration {str(path)!r} has an unsupported format. "
            "Run 'agentic build config' to regenerate it."
        )

    server_name = data.get("server_name")
    if not isinstance(server_name, str) or not server_name.strip():
        raise AgenticConfigError("Runtime server_name must be a non-empty string.")

    port = data.get("port")
    if isinstance(port, bool) or not isinstance(port, int) or not 0 <= port <= 65535:
        raise AgenticConfigError(
            "Runtime port must be an integer between 0 and 65535."
        )

    debug = data.get("debug")
    if not isinstance(debug, bool):
        raise AgenticConfigError("Runtime debug must be a boolean.")

    database_value = data.get("database_path")
    if not isinstance(database_value, str) or not database_value.strip():
        raise AgenticConfigError("Runtime database_path must be a non-empty path.")
    database_path = Path(database_value)
    if not database_path.is_absolute():
        raise AgenticConfigError("Runtime database_path must be absolute.")
    database_path = _inside_workspace(database_path, workspace_dir(root))

    agents_value = data.get("agents")
    if not isinstance(agents_value, list):
        raise AgenticConfigError("Runtime agents must be an array.")
    agents = []
    for index, value in enumerate(agents_value):
        label = f"Runtime agents[{index}]"
        if not isinstance(value, dict):
            raise AgenticConfigError(f"{label} must be an object.")
        name = value.get("name")
        provider = value.get("provider")
        if not isinstance(name, str) or not name.strip():
            raise AgenticConfigError(f"{label}.name must be a non-empty string.")
        if not isinstance(provider, str) or not provider.strip():
            raise AgenticConfigError(
                f"{label}.provider must be a non-empty string."
            )
        agents.append(
            AgentDefinition(name=name.strip(), provider=provider.strip())
        )

    return RuntimeConfig(
        server_name=server_name.strip(),
        port=port,
        debug=debug,
        database_path=database_path,
        agents=tuple(agents),
    )
