"""Use a local AgenticCyberdog source tree; no server, DDS, network or LLM required."""

import argparse
import json
import sys
from pathlib import Path

from dogcup.agentic import evaluate


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--repo", type=Path, default=Path(__file__).resolve().parents[2] / "AgenticCyberdog"
    )
    parser.add_argument("--program", type=Path, help="Agentic steps JSON, or saved push_ball skill")
    parser.add_argument("--ball", type=float, nargs=2, default=(0.9, 0.0))
    parser.add_argument("--out", type=Path, default=Path(".run/agentic"))
    args = parser.parse_args()
    code = args.repo.resolve() / "code"
    if not (code / "go2_mcp_lite" / "server.py").is_file():
        parser.error("Pass --repo /path/to/AgenticCyberdog")
    sys.path.insert(0, str(code))
    steps = None
    if args.program:
        steps = json.loads(args.program.read_text())
        if isinstance(steps, dict):
            if steps.get("goal", {"kind": "push_ball"}) != {"kind": "push_ball"}:
                parser.error("This judge accepts the standard push_ball goal")
            steps = steps["steps"]
    result = evaluate(args.out, steps, args.ball)
    path = args.out / "result.json"
    path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "trace"}, indent=2))
    print(path)
    return int(not result["ok"])


if __name__ == "__main__":
    sys.exit(main())
