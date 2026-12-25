# Build a task

A task is a trusted Python directory with an order and an independent inspector. Its interface is [Task](../src/arc/benchmark/task.py). The researcher chooses the directory. Never load a submission or an operator attachment as a task. The runner executes task code on the host.

## A small example

Suppose a customer supplies a flat pad instead of a tray. The part now has to land accurately without help from a rim. This example deliberately reuses the pickup area, part colour and destination of Pick and Place, so an existing delivery can be tested against the new order.

Create a directory `pad/` alongside the repository's `src/`. Save this as `pad/order.md`.

```markdown
# Landing on a pad

Move the upright red 40 mm cube (64 g) to the centre of the blue pad.
The initial centre is uniform on x = 350–540 mm, y = −235 to −105 mm.
The pad is a 120 mm square centred at (480, 190) mm, 6 mm thick.
Throughout the last 0.5 s, the cube must rest on the pad alone, with
horizontal error at most 10 mm and centre height 26 ± 2 mm.
```

Save the following as `pad/task.py`. Every task exports a class named `Challenge`.

```python
import numpy as np

from arc.benchmark import Verdict
from arc.playground.tabletop import Tabletop, box, part

TARGET = (0.480, 0.190)


class Challenge(Tabletop):
    title = "Landing on a pad"
    version = 1
    timeout = 35
    observe = 1.0

    def populate(self, scene, rng):
        xy = rng.uniform([0.35, -0.235], [0.54, -0.105])
        part(scene, "cube", xy, [0.04] * 3, ".94 .12 .08 1", density=1000)
        box(scene, "pad", (*TARGET, 0.003), (0.12, 0.12, 0.006), ".06 .40 1 1")

    def score(self, trial):
        poses = trial.poses("order_cube")
        error = np.linalg.norm(poses[:, :2] - TARGET, axis=1).max()
        return Verdict(
            {
                "centred": error <= 0.010,
                "height": np.abs(poses[:, 2] - 0.026).max() <= 0.002,
                "released": trial.supported("cube", "pad"),
                "settled": trial.stable("order_cube"),
            },
            {"offset_mm": round(float(error * 1000), 2)},
        )
```

Start the live station locally. Connect an [SDK client](../packages/arc-robot-sdk/README.md) in another terminal or stop the station with Ctrl+C.

```bash
uv run arc serve ./pad --watch
```

To test the unchanged controller, use the [Docker setup](running.md) and a fresh output directory.

```bash
uv run arc evaluate ./pad src/arc/playground/tasks/pick-and-place/reference \
  --test-seed 12 --trials 1 --out runs/pad
uv run arc verify runs/pad --task-dir ./pad
uv run arc view runs/pad
```

Use `arc run ./pad --engineer ... --proxy ...` for a complete commissioning experiment. Custom orders work by path. `arc list` and `arc demo` are reserved for the bundled Playground.

## What belongs where

| Component | Who sees it | Purpose |
| --- | --- | --- |
| `order.md`, `devices.md`, optional `spec/` | Both participants and the production program | Public instructions, equipment capabilities, drawings and part specifications |
| `job.json` | Same | Runner-generated identifier, version, job timeout and public options |
| `equipment/` | Human Proxy | Editable equipment project when the task supports it |
| `task.py`, seeds and final inspection | Researcher and simulation | Station construction, randomized inputs, physical testing and scoring |
| Optional `reference/main.py` | Repository readers | A demonstrator that consumes the same SDK and job inputs as a submission |

[Tabletop](../src/arc/playground/tabletop.py) supplies the device manual and editable installation. Lengths are metres, angles radians, and `box` and `part` take **full** dimensions. The table is at z = 0. `part` adds a free joint named `order_<name>`. `paint` adds a visible marking without contact or mass. Use stable, unique names for all objects the inspector reads.

- Use the supplied random generator. Each fresh job builds a world from the installed layout and a seed. Avoid random draws in the inspector.
- Use `attach(world, rng)` for a sensor or an independent per-step process. [Light Chase](../src/arc/playground/tasks/light-chase/task.py) records the lamp in the simulation state and emits a decision on each release. Implement state transfer for a process that should survive maintenance.
- Use `finish(world)` to perform a physical test once the program exits. [Domino Relay](../src/arc/playground/tasks/domino-relay/task.py) applies a single push. `observe` controls how long physics runs afterwards.
- Use `score(trial)` only to read the captured evidence. [Trial](../src/arc/benchmark/trial.py) exposes sampled poses, velocities, contacts and timestamped events. Return a `Verdict` with at least one named check. Every value must be a Python or NumPy boolean. Put measurements in the optional JSON metrics dictionary. The runner reserves `inspection`, `deadline` and `program`. A reserved name or invalid check stops grading with a task definition error.
- For a different workcell, subclass `Task` directly. Supply a manual, implement `build(seed, layout)` with an [ARC World](../src/arc/sim/world.py) and register devices. The supplied proxy builder speaks the Playground equipment format. A different modification interface requires a matching builder and `revise` implementation.

## Before sharing

Publish the task version and the acceptance tolerances. Increase the version when the contract or physical setup changes. Keep the public brief self-contained. Test a valid delivery, an empty program, near misses and the limits of the randomization. Confirm that an alternative mechanism can pass if it satisfies the same physical order. The [Playground tests](../tests/test_playground.py) exercise inspectors without a model or a camera renderer.

If you publish a comparison, include the task source and parameters with it. A task path alone does not save its source in a recording.
