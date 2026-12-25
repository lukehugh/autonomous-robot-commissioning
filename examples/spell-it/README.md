# Spell It from commissioning to production

In this independent [recorded experiment](../../docs/spell-it.html?raw=true), a Pi coding agent used DeepSeek Flash to commission the [Spell It](../../src/arc/playground/tasks/spell-it/order.md) workstation in MuJoCo. The order was to spell **ARC**. The agent had the task brief, the public SDK and a running station. It made no assistance requests.

Open the downloaded HTML locally. Press **M** for key moments or **P** and **N** to step through events. Click a command to read its input and output. A [40-second video](../../docs/spell-it.mp4?raw=true) is available for browsers without WebGL.

| Engineering time | What to look for |
| --- | --- |
| 00:06 | The first camera read returns a frame object. The agent calls a dictionary method on it, gets an error and changes how it reads the frame. |
| 01:10 | The agent inspects a crop of the scattered letters. |
| 02:06 | It tests a grasp on C, then checks the new position from above. |
| 04:13 | It writes [main.py](delivery/main.py) and runs it on the live workstation. |
| 05:02 | It submits the program and disconnects. Three new layouts follow. |

The agent spent 301.85 seconds commissioning the station. Its 30 model calls cost at most USD 0.0731 at the [recorded peak rates](../../docs/models.md#metered-deepseek-adapter). The simulated service charge was USD 0. The controller used one overhead camera, the arm and the gripper. It checked the row after placement and included a retry loop for missed targets.

## Inspect the delivered program

The replay preserves the original tool calls and submitted source. Each recorded job started a fresh offline container with the same program. ARC inspected the physical state independently of the program's own checks.

| Job | Layout seed | Program time | Maximum position error | Verdict |
| --- | ---: | ---: | ---: | --- |
| 1 | 7781602287778163 | 34.55 s | 0.82 mm | Pass |
| 2 | 7781602287778164 | 32.98 s | 0.64 mm | Pass |
| 3 | 7781602287778165 | 33.88 s | 0.43 mm | Pass |

The [runnable copy](delivery/main.py) changes only the SDK import to `arc_robot_sdk`. We repeated all three jobs with that copy and all three passed. [Inspection records](inspections.json) include the SHA-256 of each program, layout seeds and both sets of measurements.

To inspect the same layouts from the repository root, follow the [Linux setup](../../docs/running.md#complete-experiments-with-docker) and run the following commands. This path needs no model service. Timing and physical measurements can vary.

```bash
uv run arc evaluate spell-it examples/spell-it/delivery --word ARC \
  --test-seed 7781602287778163 --trials 3 --out runs/inspection
uv run arc verify runs/inspection
```

## Start a new commissioning run

Configure the [DeepSeek adapter](../../docs/models.md#metered-deepseek-adapter) first. This command makes paid API calls and draws new production layouts after handoff. The agent may choose a different approach.

```bash
uv run arc run spell-it --word ARC --seed 3 --engineer pi --proxy pi \
  --deepseek --trials 3 --out runs/spell-it --watch
```

This example records a single commissioning run. The three jobs test the same delivery.
