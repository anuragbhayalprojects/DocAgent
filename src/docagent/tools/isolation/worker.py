"""Worker entrypoint executed inside the isolated OS subprocess (ADR-0017).

Reads tool parameters from an input JSON file, executes the tool, and writes
the output to an output JSON file before exiting.
"""

import argparse
import json
import sys
from pathlib import Path

from docagent.tools.registry import ToolRegistry


def main() -> int:
    parser = argparse.ArgumentParser(description="DocAgent Isolated Tool Worker")
    parser.add_argument("--tool", required=True, help="Tool ID to execute")
    parser.add_argument("--input", required=True, help="Path to input JSON parameters file")
    parser.add_argument("--output", required=True, help="Path to output JSON result file")
    parser.add_argument("--module", help="Optional Python module where tool class is defined")
    parser.add_argument("--class-name", help="Optional Python class name of tool")
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)

    if not input_path.exists():
        sys.stderr.write(f"Worker error: Input file '{input_path}' not found\n")
        return 1

    try:
        raw_input = input_path.read_text(encoding="utf-8")
        parameters = json.loads(raw_input)
    except Exception as e:
        sys.stderr.write(f"Worker error: Failed to parse input JSON: {e}\n")
        return 1

    tool = None
    if args.module and args.class_name:
        try:
            import importlib

            mod = importlib.import_module(args.module)
            cls = getattr(mod, args.class_name)
            tool = cls()
        except Exception as e:
            sys.stderr.write(
                f"Worker error: Failed to import {args.class_name} from {args.module}: {e}\n"
            )
            return 2

    if not tool:
        # Fall back to registry lookup
        registry = ToolRegistry()
        registry.load_from_yaml()
        tool = registry.get_tool(args.tool)

    if not tool:
        sys.stderr.write(f"Worker error: Tool '{args.tool}' not found in registry\n")
        return 2

    try:
        result = tool.execute(parameters)
        output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        return 0
    except Exception as e:
        sys.stderr.write(f"Worker execution error: {e}\n")
        return 3


if __name__ == "__main__":
    sys.exit(main())
