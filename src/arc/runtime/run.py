"""Participants leave before the first fresh production job is drawn."""

import json
import secrets
import time
from pathlib import Path

from arc.benchmark.experiment import judge, summarize
from arc.sim.server import write_json

from .artifacts import copy_project, manifest
from .containers import Cell, pinned_images, run_offline, share
from .desk import Desk
from .gateway import connect
from .roles import Role


def participant(selection, kind, root):
    if selection.startswith("image:") or selection in {"pi", "human"}:
        return selection
    source = root / "participants" / kind
    files = copy_project(Path(selection), source)
    share(source)
    write_json(source.with_suffix(".json"), files)
    return source


def commission(task, root, args, images):
    engineer = participant(args.engineer, "engineer", root)
    proxy = participant(args.proxy, "operator", root)
    provider = connect(args, root)
    spec = {
        "seconds": args.seconds,
        "proxy_seconds": args.proxy_seconds,
        "seed": args.seed,
        "trials": args.trials,
        "service_usd": args.service_usd,
        "engineer": args.engineer,
        "proxy": args.proxy,
        "gateway": type(provider).__name__ if provider else None,
        "models": provider.models if provider else {},
        "images": images,
    }
    write_json(root / "commissioning.json", spec)
    write_json(
        root / "job" / "contract.json",
        {
            "jobs": args.trials,
            "all_must_pass": True,
            "commissioning_s": args.seconds,
            "request_limit_s": args.proxy_seconds,
            "service_usd": args.service_usd,
            "production_cpus": 2,
            "production_memory_mib": 2048,
        },
    )
    cell = Cell(task, root / "development", args.seed, images, development=True, gpu=args.gpu)
    with cell.running():
        start = time.monotonic()
        deadline = start + args.seconds
        desk = Desk(
            cell,
            root,
            provider,
            deadline,
            proxy,
            args.proxy_seconds,
            args.service_usd,
        )
        role = Role(
            "engineer",
            root / "engineering",
            provider,
            deadline,
            images["engineer"],
            desk.engineer,
            engineer,
        )
        prompt = desk.prepare(role)
        cell.note("agent", "Engineer connected", "Workshop available")
        print("Commissioning started", flush=True)
        try:
            status = role.run(prompt, network=cell.network)
        finally:
            desk.close()
        costs = provider.status() if provider else {}
        details = {
            "development_s": round(time.monotonic() - start, 3),
            "requests": len(desk.requests),
            "service": desk.services.totals(),
            "model": costs,
            "reason": status["reason"],
        }
        if desk.delivery is None:
            print(f"No handoff ({status['reason']}). Inspect {role.root} for details.", flush=True)
            return None, details
        print("Handoff accepted. Closing development.", flush=True)
        return desk.delivery, details


def execute(task, root, args):
    stages = {
        "world": "world",
        "offline": "image:" + args.production_image if args.production_image else "offline",
    }
    if args.command == "run":
        stages["engineer"] = args.engineer if args.engineer.startswith("image:") else "agent"
        stages["operator"] = args.proxy if args.proxy.startswith("image:") else "proxy"
        # Even a custom proxy compiles proposals in the standard disconnected builder.
        stages["proxy"] = "proxy"
    with pinned_images(stages) as images:
        return _execute(task, root, args, images)


def _execute(task, root, args, images):
    if args.command == "run":
        delivery, details = commission(task, root, args, images)
        if not delivery:
            return summarize(root, [], **details)
    else:
        details = {}
        program = root / "delivery" / "program"
        copy_project(args.program, program)
        delivery = {"layout": {}, "files": manifest(program.parent)}
        write_json(root / "handoff.json", delivery)

    first = args.test_seed if args.test_seed is not None else secrets.randbits(53)
    write_json(
        root / "production.json",
        {"images": images, "trials": args.trials, "seed": first, "gpu_rendering": args.gpu},
    )
    verdicts = []
    for i in range(args.trials):
        folder = root / f"trial-{i + 1:03d}"
        cell = Cell(task, folder, first + i, images, delivery["layout"], gpu=args.gpu)
        if manifest(root / "delivery") != delivery["files"]:
            raise ValueError("Frozen delivery changed")
        with cell.running():
            outcome = run_offline(cell, root / "delivery" / "program", timeout=task.timeout)
            cell.inspect()
        verdicts.append(judge(task, folder, outcome))
    summary = summarize(root, verdicts, **details)
    print(json.dumps(summary, indent=2))
    return summary
