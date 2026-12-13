"""Measure delivered frames in an isolated 1v1 through the ordinary player SDK."""

import argparse
import json
import math
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dogcup.sdk import Pilot


def percentile(samples, fraction):
    return round(sorted(samples)[math.ceil(len(samples) * fraction) - 1], 2)


def measure(url, seat, seconds, poll_hz):
    ages, rtts, render = [], [], []
    with Pilot(url, seat) as pilot:
        pilot.get_image()
        start = time.monotonic() + 0.5
        deadline = time.monotonic()
        first = last = None
        frames = 0
        while deadline < start + seconds:
            time.sleep(max(0, deadline - time.monotonic()))
            sent = time.monotonic()
            view = pilot.observe()
            now = time.monotonic()
            deadline = max(deadline + 1 / poll_hz, now)
            if now < start or "jpeg" not in view:
                continue
            if first is None:
                first = now, view["elapsed"]
            elif last != view["image_tick"]:
                frames += 1
                if "image_render_s" in view:
                    render.append(view["image_render_s"] * 1000)
            last = view["image_tick"]
            ages.append(view["image_age_s"] * 1000)
            rtts.append((now - sent) * 1000)
    if not frames:
        raise RuntimeError(f"No new frames for {seat}")
    wall, sim = now - first[0], view["elapsed"] - first[1]
    return {
        "seat": seat,
        "frames": frames,
        "wall_hz": round(frames / wall, 2),
        "simulation_hz": round(frames / sim, 2),
        "realtime_factor": round(sim / wall, 3),
        "sim_age_ms_p50": percentile(ages, 0.5),
        "sim_age_ms_p95": percentile(ages, 0.95),
        "observe_rtt_ms_p95": percentile(rtts, 0.95),
        "render_ms_p50": percentile(render, 0.5) if render else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=5)
    parser.add_argument("--poll-hz", type=int, default=50)
    parser.add_argument("--clients", type=int, choices=(1, 2), default=1)
    parser.add_argument("--camera-renderer", choices=("ray", "three"), default="ray")
    parser.add_argument("--camera-scale", type=int, default=1)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.seconds < 1 or args.poll_hz < 1:
        parser.error("seconds and poll-hz must be positive")
    command = [sys.executable, "-m", "dogcup", "--empty", "--mode", "camera", "--play"]
    command.extend(
        ["--camera-renderer", args.camera_renderer, "--camera-scale", str(args.camera_scale)]
    )
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as server:
        try:
            line = server.stdout.readline()
            if not line.startswith("Player / SDK: "):
                raise RuntimeError("No SDK address from server")
            url = line.split()[-1]
            with ThreadPoolExecutor(args.clients) as pool:
                trials = [
                    pool.submit(measure, url, seat, args.seconds, args.poll_hz)
                    for seat in ("blue_1", "red_1")[: args.clients]
                ]
                results = [trial.result() for trial in trials]
        finally:
            server.send_signal(signal.SIGINT)
    report = {
        "renderer": args.camera_renderer,
        "scale": args.camera_scale,
        "seconds": args.seconds,
        "poll_hz": args.poll_hz,
        "clients": results,
    }
    text = json.dumps(report, indent=2)
    print(text)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n")


if __name__ == "__main__":
    main()
