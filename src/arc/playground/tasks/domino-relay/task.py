"""An independent push after handoff tests a mechanical chain of contacts."""

from collections import defaultdict
from itertools import groupby
from operator import itemgetter

import numpy as np

from arc.benchmark import Verdict
from arc.playground.tabletop import Tabletop, paint, part

COUNT = 9
START = 0.284
PITCH = 0.041
LANE = 0.14
LAST = f"domino{COUNT - 1}"


def tilt(quat):
    # Cosine of the angle between the long local axis and vertical.
    return 1 - 2 * (quat[1] ** 2 + quat[2] ** 2)


def arrival(trial):
    """Time-ordered impacts on free or jointed parts, including multi-geom linkages."""
    m = trial.model
    bodies = {}
    for i, body in enumerate(m.geom_bodyid):
        name = m.geom(i).name or f"{m.body(body).name}#{i}"
        bodies[name] = m.body_weldid[body]
    reached = {bodies["domino0"]}
    hits = [
        e
        for e in trial.events
        if e["event"] == "contact_end"
        and e["start"] >= trial.exit_time - 1e-6
        and e["impulse_ns"] > 1e-5
    ]
    # Contacts beginning on the same step have no meaningful iteration order.
    hits.sort(key=itemgetter("start"))
    for time, group in groupby(hits, key=itemgetter("start")):
        edges = defaultdict(set)
        for hit in group:
            a, b = (bodies[name] for name in hit["geoms"])
            if a and b:
                edges[a].add(b)
                edges[b].add(a)
        pending = reached.intersection(edges)
        while pending:
            new = edges[pending.pop()] - reached
            reached.update(new)
            pending.update(new)
        if bodies[LAST] in reached:
            return time
    return None


class Challenge(Tabletop):
    title = "Domino Relay"
    timeout = 45
    observe = 2.0

    def populate(self, scene, rng):
        gap = int(rng.integers(2, COUNT - 2))
        for i in range(COUNT):
            centre = [START + i * PITCH, LANE]
            paint(
                scene, f"footprint{i}", [*centre, 0.00010], [0.017, 0.042, 0.00020], ".55 .71 .77 1"
            )
            if i == gap:
                centre = rng.uniform([0.34, -0.205], [0.54, -0.082])
            color = (
                ".98 .55 .08 1"
                if i == gap
                else (
                    ".14 .87 .74 1"
                    if i == 0
                    else ".99 .2 .14 1"
                    if i == COUNT - 1
                    else ".13 .49 .98 1"
                )
            )
            part(scene, f"domino{i}", centre, [0.012, 0.035, 0.064], color, density=850)

    def finish(self, world):
        ok = True
        for i in (0, COUNT - 1):
            j = world.data.joint(f"order_domino{i}")
            expected = [START + i * PITCH, LANE, 0.032]
            ok &= bool(
                np.linalg.norm(j.qpos[:3] - expected) < 0.006
                and tilt(j.qpos[3:]) > np.cos(np.deg2rad(5))
                and np.linalg.norm(j.qvel) < 0.1
            )
        world.emit("trigger", ready=ok)
        if ok:
            # One reproducible impulse to the starter only, directed down the lane.
            j = world.data.joint("order_domino0")
            j.qvel[0] += 0.192
            j.qvel[4] += 6.0

    def score(self, trial):
        ready = any(e["event"] == "trigger" and e["ready"] for e in trial.events)
        at = arrival(trial)
        final = trial.poses("order_" + LAST)[-1]
        angle = np.rad2deg(np.arccos(np.clip(tilt(final[3:]), -1, 1)))
        return Verdict(
            {"ready": ready, "relay": at is not None, "finish_fell": angle >= 50},
            {
                "finish_tilt_deg": round(float(angle), 2),
                "relay_s": round(at - trial.exit_time, 3) if at is not None else None,
            },
        )
