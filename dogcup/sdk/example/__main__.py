"""An external SDK pilot; can replace any unclaimed local example."""

import argparse
import time

from dogcup.sdk import Pilot
from dogcup.sdk.example import Striker


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("seat", nargs="?", default="red_1")
    parser.add_argument(
        "--client-gait", action="store_true", help="run a local acceleration-limited gait"
    )
    args = parser.parse_args()
    policy = Striker()
    with Pilot(args.url, args.seat) as pilot:
        if args.client_gait:
            from dogcup.sdk.gait import run_gait

            from .gait import SmoothWalk

            def command(view):
                if view["mode"] == "camera" and view.get("image_age_s", 1) >= 0.4:
                    return 0.0, 0.0, 0.0
                return policy(view)

            print(run_gait(pilot, SmoothWalk(), command)["score"])
            return
        while True:
            obs = pilot.observe()
            if obs["phase"] == "finished":
                print(obs["score"])
                return
            if obs["phase"] == "play" and (obs["mode"] != "camera" or obs.get("image_age_s", 1) < 0.4):
                try:
                    pilot.move(*policy(obs))
                except ValueError:
                    current = pilot.observe()
                    if (current["revision"], current["lease"]) == (obs["revision"], obs["lease"]):
                        raise
            time.sleep(0.06)


if __name__ == "__main__":
    main()
