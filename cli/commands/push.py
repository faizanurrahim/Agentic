import argparse

from config.export import export_local_config
from config.loader import load_active_config
from config.push import get_push_setting, parse_push_target
from config.validator import validate_config


def push(args: argparse.Namespace) -> int:
    config, active_config_path, _source_format = load_active_config()
    validate_config(config, source=str(active_config_path))
    target = parse_push_target(
        get_push_setting(config),
        location_override=args.location,
        format_override=args.mode,
    )
    print("Agentic Push")
    print("------------")
    print("Target: Local")
    print(f"Destination: {target.destination}")
    print(f"Format: {target.output_format.upper()}")
    print()
    print("Exporting configuration...")

    export_local_config(config, target, active_config_path)

    print()
    print("Configuration pushed successfully.")
    return 0
