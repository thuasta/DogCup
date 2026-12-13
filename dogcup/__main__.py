import argparse
import asyncio
from pathlib import Path

from .GameController import Rules
from .runtime.frames import CameraError
from .runtime.room import Room
from .runtime.server import run


def main():
    parser = argparse.ArgumentParser(description="DogCup | Go2 MuJoCo")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--open", action="store_true", help="open the host console")
    parser.add_argument("--play", action="store_true", help="start the clock immediately")
    parser.add_argument("--empty", action="store_true", help="no SDK examples in free seats")
    parser.add_argument("--gait", type=Path, help="alternative compatible Go2 ONNX walking policy")
    parser.add_argument(
        "--allow-client-gaits", action="store_true", help="allow SDK seats to stream Go2 joint targets"
    )
    parser.add_argument("--mode", choices=["full", "partial", "camera"], default="full")
    parser.add_argument(
        "--camera-renderer",
        choices=["ray", "three"],
        help="front images: CPU rays, or the shared Three.js arena (preferred with --open)",
    )
    parser.add_argument(
        "--camera-scale",
        type=int,
        choices=(1, 2, 3, 4),
        help="Three.js front images: multiply both dimensions of 320x180",
    )
    for key in ("length", "width", "blue", "red", "seconds"):
        parser.add_argument(
            "--" + key, type=float if key in ("length", "width") else int, default=getattr(Rules(), key)
        )
    args = parser.parse_args()
    args.camera_renderer = args.camera_renderer or ("auto" if args.open else "ray")
    args.camera_scale = args.camera_scale or (2 if args.camera_renderer == "auto" else 1)
    if args.camera_scale != 1 and args.camera_renderer == "ray":
        parser.error("--camera-scale requires --camera-renderer three")
    try:
        rules = Rules(**{k: getattr(args, k) for k in Rules.__annotations__})
        room = Room(
            rules, fill=not args.empty, gait=args.gait, allow_client_gaits=args.allow_client_gaits
        )
        if args.play:
            room.match.play()
        asyncio.run(
            run(
                room,
                args.port,
                launch=args.open,
                camera_renderer=args.camera_renderer,
                camera_scale=args.camera_scale,
            )
        )
    except KeyboardInterrupt:
        pass
    except CameraError as error:
        parser.exit(1, f"DogCup: {error}\n")
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
