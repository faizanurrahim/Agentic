
import argparse
import sys
from typing import List, Optional

from cli.parser import create_parser
from config.errors import AgenticConfigError


def main(argv: Optional[List[str]] = None) -> int:
    parser = create_parser()
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except AgenticConfigError as exc:
        print(f"agentic: error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
