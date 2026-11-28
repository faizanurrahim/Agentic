import argparse
import os

from config.errors import AgenticConfigError
from config.runtime import RUNTIME_CONFIG_NAME, load_runtime_config, workspace_dir


def run_server(args: argparse.Namespace) -> int:
    runtime_path = workspace_dir() / RUNTIME_CONFIG_NAME
    runtime = load_runtime_config(runtime_path)

    port = runtime.port if args.port is None else args.port
    debug = runtime.debug if args.debug is None else args.debug
    if not 0 <= port <= 65535:
        raise AgenticConfigError(
            "The server port override must be between 0 and 65535."
        )

    from Nexa import NXserver

    environment_key = "AGENTIC_DB_PATH"
    previous_database_path = os.environ.get(environment_key)
    os.environ[environment_key] = str(runtime.database_path)
    try:
        from routes.api import api
    finally:
        if previous_database_path is None:
            os.environ.pop(environment_key, None)
        else:
            os.environ[environment_key] = previous_database_path

    app = NXserver(runtime.server_name, port=port, debug=debug)
    app.register_blueprint(api)

    print(f"Starting {runtime.server_name} server on port {port}...")
    app.run()
    return 0
