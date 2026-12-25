"""ARC command line. Keep simulator imports out of --help."""

import argparse
import math
import os
import shlex
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path

from . import __version__
from .runtime.budget import RUN_USD


def options(parser):
    parser.add_argument(
        "task", nargs="?", default="pick-and-place", help="Task name or trusted task directory"
    )
    parser.add_argument("--word", help="Target for Spell It (default ARC)")
    parser.add_argument("--seed", type=int, default=0, help="Development or demo layout seed")
    parser.add_argument("--out", type=Path, help="New run directory (default runs/<unique id>)")
    parser.add_argument(
        "--watch",
        action="store_true",
        help="Serve the viewer during this run and keep it open afterwards",
    )
    parser.add_argument(
        "--port", type=int, default=0, help="Loopback viewer port, default automatic"
    )


def parser():
    p = argparse.ArgumentParser(prog="arc", description="Autonomous Robot Commissioning (ARC)")
    p.add_argument("--version", action="version", version=f"ARC {__version__}")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="List Playground tasks")
    options(sub.add_parser("demo", help="Run a bundled reference on a real-time station"))
    serve = sub.add_parser("serve", help="Start a persistent workstation for SDK clients")
    options(serve)
    serve.add_argument("--address", default="127.0.0.1:8000", help="Device endpoint host:port")
    serve.add_argument("--no-cameras", action="store_true", help="Disable RGB-D rendering")
    run = sub.add_parser("run", help="Commission a cell and inspect the delivery in Docker")
    evaluate = sub.add_parser(
        "evaluate", help="Check a standalone program in offline Docker trials"
    )
    for cmd in (run, evaluate):
        options(cmd)
        cmd.add_argument("--trials", type=int, default=3, help="Number of fresh production jobs")
        cmd.add_argument("--test-seed", type=int, help="First inspection seed, random by default")
        cmd.add_argument(
            "--gpu", action="store_true", help="Render station cameras on NVIDIA device 0"
        )
        cmd.add_argument("--production-image", help="Preinstalled production environment image")
    evaluate.add_argument("program", type=Path, help="Submission directory with main.py")
    actors = "a directory containing main.py, image:TAG, human, or pi"
    run.add_argument("--engineer", required=True, help=actors)
    run.add_argument("--proxy", default="human", help=actors + " (default human)")
    run.add_argument("--seconds", type=int, default=1200, help="Commissioning deadline")
    run.add_argument(
        "--proxy-seconds", type=int, default=420, help="Maximum time per assistance request"
    )
    run.add_argument(
        "--service-usd",
        type=float,
        default=225,
        help="Simulated assistance allowance in USD (default 225)",
    )
    models = run.add_argument_group("optional model service")
    gateway = models.add_mutually_exclusive_group()
    gateway.add_argument(
        "--base-url", help="Host-side chat completions base URL, including any /v1"
    )
    gateway.add_argument("--gateway", type=Path, help="Trusted Python adapter on the host")
    gateway.add_argument(
        "--deepseek", action="store_true", help="Use the metered DeepSeek adapter (paid)"
    )
    models.add_argument("--model", help="Model ID for the selected endpoint or adapter")
    models.add_argument(
        "--proxy-model", help="Alternate model ID for the proxy on the same service"
    )
    models.add_argument("--key-file", type=Path, help="Private bearer token file for --base-url")
    models.add_argument(
        "--api-usd", type=float, help=f"DeepSeek reservation budget in USD (default {RUN_USD})"
    )
    models.add_argument(
        "--calls", type=int, default=160, help="Run-wide limit for built-in gateways (default 160)"
    )
    view = sub.add_parser("view", help="Watch a live or completed run in a browser")
    view.add_argument("run", type=Path)
    view.add_argument("--port", type=int, default=0)
    for cmd in (view, run):
        cmd.add_argument(
            "--no-agent",
            action="store_true",
            help="Hide private messages and tool events in the viewer",
        )
        cmd.add_argument(
            "--no-thinking", action="store_true", help="Omit participant reasoning from the viewer"
        )
    export = sub.add_parser(
        "export",
        help="Export a standalone HTML replay with the recorded conversation",
        description=(
            "The replay includes the full recorded conversation, tool results, images "
            "and available reasoning text by default. Review it before sharing."
        ),
    )
    export.add_argument("run", type=Path, nargs="+")
    export.add_argument("-o", "--output", type=Path, default=Path("replay.html"))
    export.add_argument(
        "--exclude-agent",
        dest="include_agent",
        action="store_false",
        help="Omit the entire conversation, including tools, images and reasoning",
    )
    export.add_argument(
        "--exclude-thinking",
        dest="include_thinking",
        action="store_false",
        help="Omit reasoning events and keep the rest of the conversation",
    )
    verify = sub.add_parser(
        "verify", help="Check local evidence and repeat inspection without running the submission"
    )
    verify.add_argument("run", type=Path)
    verify.add_argument("--task-dir", type=Path, help="Trusted task source for a custom order")
    frame = sub.add_parser("frame", help="Re-render one recorded RGB-D exposure in MuJoCo")
    frame.add_argument("run", type=Path)
    frame.add_argument("--clip", default="trial-001", help="development or trial-NNN")
    frame.add_argument("--camera", default="overhead", help="Recorded camera name")
    frame.add_argument("--time", type=float, help="Simulation time in seconds (default last)")
    frame.add_argument(
        "--out",
        type=Path,
        default=Path("exposure"),
        help="New folder for rgb.png, depth.npy and metadata",
    )
    return p


def replay_command(root: Path):
    runner = "uv run " if os.environ.get("UV_RUN_RECURSION_DEPTH") else ""
    return f"{runner}arc view {shlex.quote(str(root))}"


def start(args):
    from .benchmark import load_task, task_dirs
    from .benchmark.experiment import create
    from .runtime.station import demo, serve, station
    from .sim.server import write_json

    if args.command == "list":
        for directory in task_dirs():
            task = load_task(directory)
            print(f"{task.slug:<18} {task.title:<18} {task.timeout:>3}s")
        return True
    if args.command in ("export", "view"):
        from .viewer import export, watch

        if args.command == "export":
            if args.output.exists():
                raise FileExistsError(f"{args.output} already exists. Choose a new file with -o.")
            export(
                args.run,
                args.output,
                include_agent=args.include_agent,
                include_thinking=args.include_thinking,
            )
        else:
            if args.run.is_file() and args.run.suffix.lower() in {".html", ".htm"}:
                raise ValueError(
                    f"Open {args.run} directly in a browser. 'arc view' takes a run directory."
                )
            with watch(
                args.run,
                args.port,
                include_agent=not args.no_agent,
                include_thinking=not args.no_thinking,
            ) as viewer:
                viewer.wait()
        return True
    if args.command in ("verify", "frame"):
        from .benchmark.audit import exposure, verify

        if args.command == "verify":
            return verify(args.run, args.task_dir)
        if args.out.exists():
            raise FileExistsError(f"{args.out} already exists. Choose a new directory with --out.")
        exposure(args.run, args.clip, args.camera, args.time, args.out)
        return True
    if args.seed < 0:
        raise ValueError("Expected a nonnegative seed")
    if args.command in {"run", "evaluate"}:
        if args.trials < 1 or (args.test_seed is not None and args.test_seed < 0):
            raise ValueError("Choose at least one trial and a nonnegative test seed")
    if args.command == "run":
        if any(n < 1 for n in (args.seconds, args.proxy_seconds, args.calls)) or any(
            not math.isfinite(x) or x < 0 for x in (args.api_usd or 0, args.service_usd)
        ):
            raise ValueError("Check time, call and monetary budgets")
        from .runtime.gateway import validate

        validate(args)
    if args.word and args.task != "spell-it":
        raise ValueError("--word requires spell-it")
    if args.command == "demo" and args.task not in [d.name for d in task_dirs()]:
        raise ValueError("Demos run bundled tasks only. Use 'arc serve' for your own task.")
    task = load_task(args.task, {"word": args.word} if args.word else None)
    root = create(task, args.command, args.out)
    viewer = nullcontext()
    if args.watch:
        from .viewer import watch

        viewer = watch(
            root,
            args.port,
            include_agent=not getattr(args, "no_agent", False),
            include_thinking=not getattr(args, "no_thinking", False),
        )
    with viewer as handle:
        passed = True
        if args.command == "serve":
            dev = root / "development"
            dev.mkdir()
            write_json(dev / "input.json", {"seed": args.seed})
            addr = args.address.removeprefix("tcp://")
            print(f"Connect with ARC_STATION={addr}", flush=True)
            serve(
                station(
                    task,
                    dev,
                    args.seed,
                    "tcp://" + addr,
                    development=True,
                    cameras=not args.no_cameras,
                )
            )
        elif args.command == "demo":
            passed = demo(task, root, args.seed)["passed"]
        elif args.command in {"evaluate", "run"}:
            from .runtime.run import execute

            passed = execute(task, root, args)["passed"]
        if handle and args.command != "serve":
            handle.wait()
    print(f"Replay with  {replay_command(root)}")
    return passed


def main():
    if sys.platform.startswith("linux"):
        os.environ.setdefault("MUJOCO_GL", "egl")
    args = parser().parse_args()
    try:
        return 0 if start(args) else 1
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as err:
        print(f"arc: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
