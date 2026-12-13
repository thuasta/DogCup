import argparse
import asyncio
from pathlib import Path

from .engine import Rules
from .runtime.room import Room
from .runtime.server import run


def main():
    parser = argparse.ArgumentParser(description="DogCup | Go2 MuJoCo")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--open", action="store_true", help="open the host console")
    parser.add_argument("--play", action="store_true", help="start the clock immediately")
    parser.add_argument("--empty", action="store_true", help="no SDK examples in free seats")
    parser.add_argument("--gait", type=Path, help="alternative compatible Go2 ONNX walking policy")
    parser.add_argument("--mode", choices=["full", "partial", "camera"], default="full")
    for key in ("length", "width", "blue", "red", "seconds"):
        parser.add_argument(
            "--" + key, type=float if key in ("length", "width") else int, default=getattr(Rules(), key)
        )
    args = parser.parse_args()
    try:
        rules = Rules(**{k: getattr(args, k) for k in Rules.__annotations__})
        room = Room(rules, fill=not args.empty, gait=args.gait)
        if args.play:
            room.match.play()
        asyncio.run(run(room, args.port, launch=args.open))
    except KeyboardInterrupt:
        pass
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
