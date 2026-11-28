import argparse

from config.loader import load_active_config
from config.runtime import (
    RUNTIME_CONFIG_NAME,
    build_runtime_config,
    workspace_dir,
    write_runtime_config,
)
from config.validator import validate_config


def build_config(_args: argparse.Namespace) -> int:
    workspace = workspace_dir()
    configuration, source, _mode = load_active_config()
    config = validate_config(configuration, source=str(source))
    runtime = build_runtime_config(config)
    destination = workspace / RUNTIME_CONFIG_NAME
    write_runtime_config(runtime, destination)

    print(f"Built runtime configuration: {destination}")
    print(f"Database path: {runtime.database_path}")
    return 0
