import argparse

from cli.commands.build import build_config
from cli.commands.pull import pull
from cli.commands.push import push
from cli.commands.run import run_server


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agentic",
        description="Agentic - Multi-Agent Orchestration Framework",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    pull_parser = commands.add_parser(
        "pull",
        help="Import and validate a configuration file",
    )
    pull_parser.add_argument(
        "-l",
        "--location",
        required=True,
        help="Source configuration file path",
    )
    pull_parser.add_argument(
        "-m",
        "--mode",
        choices=("toml", "xml"),
        default="toml",
        help="Configuration format: toml or xml (default: toml)",
    )
    pull_parser.set_defaults(handler=pull)

    push_parser = commands.add_parser(
        "push",
        help="Export the active configuration",
    )
    push_parser.add_argument(
        "-l",
        "--location",
        default=None,
        help="Override the configured local destination",
    )
    push_parser.add_argument(
        "-m",
        "--mode",
        default=None,
        help="Override the configured output format",
    )
    push_parser.set_defaults(handler=push)

    build_parser = commands.add_parser(
        "build",
        help="Build generated Agentic artifacts",
    )
    build_commands = build_parser.add_subparsers(
        dest="build_command",
        required=True,
    )
    config_parser = build_commands.add_parser(
        "config",
        help="Validate the imported configuration and build runtime settings",
    )
    config_parser.set_defaults(handler=build_config)

    run_parser = commands.add_parser(
        "run",
        help="Start the Agentic web server",
    )
    run_parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="Override the configured server port",
    )
    debug_options = run_parser.add_mutually_exclusive_group()
    debug_options.add_argument(
        "--debug",
        dest="debug",
        action="store_true",
        help="Enable debug mode",
    )
    debug_options.add_argument(
        "--no-debug",
        dest="debug",
        action="store_false",
        help="Disable debug mode",
    )
    run_parser.set_defaults(handler=run_server, debug=None)

    return parser
