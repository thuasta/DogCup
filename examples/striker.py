"""An external SDK pilot; can replace any unclaimed local example."""

import argparse
import time

from dogcup.players import Striker
from dogcup.sdk import Pilot


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("seat", nargs="?", default="red_1")
    args = parser.parse_args()
    policy = Striker()
    with Pilot(args.url, args.seat) as pilot:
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
