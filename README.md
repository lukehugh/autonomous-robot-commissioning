# ARC (Autonomous Robot Commissioning)

**The agent clocks out. The line keeps running.**

ARC is a research platform for autonomous robot commissioning. Give an agent a running workstation, a production order and a budget. Let it experiment, write software, ask for help or rebuild the station. Then disconnect the agent and test what it leaves behind on fresh jobs.

**[Watch the 40-second video](docs/spell-it.mp4?raw=true)** | **[Run a demo](#get-started)** | **[Bring your agent](docs/agents.md)**

[![An agent reads the camera, tests a grasp and hands over a program that spells ARC on three fresh layouts.](docs/preview.gif)](docs/spell-it.html?raw=true)

In this MuJoCo experiment, a Pi agent running DeepSeek Flash recovered from a camera API error, tested a grasp and delivered a Python controller in **5 min 02 s**. After the agent disconnected, the same controller spelled **ARC on 3 of 3 fresh layouts** without model calls or human help.

[Download the full interactive replay](docs/spell-it.html?raw=true) and open it locally. The preview is edited and sped up. The replay includes the recorded conversation, model reasoning, camera images, tool calls, submitted code and all three inspections. Use **Key moments** to jump to the first gripper command or handoff. Press **V** for presentation mode.

[Read the controller](examples/spell-it/delivery/main.py) or [repeat the inspections without an API key](examples/spell-it/README.md).

## What does an agent leave behind?

How much human engineering does it take to automate physical work? An agent might adapt to the workstation, or decide to change the workstation itself.

The agent chooses the method and when to hand over. Its delivery can combine a controller, a learned model, a fixture or a new machine. The installed equipment stays in place. The program must meet the order offline, within budget.

## ARC Playground

**Can your agent put a robot to work?** The first four challenges run in MuJoCo simulation.

| Order | What changes on each job | What the inspector checks |
| --- | --- | --- |
| [Pick and Place](src/arc/playground/tasks/pick-and-place/order.md) | A red cube appears at a new location | It settles within 15 mm of the blue tray centre |
| [Spell It](src/arc/playground/tasks/spell-it/order.md) | Letter tiles arrive shuffled and rotated | The requested word is aligned, face up and released |
| [Light Chase](src/arc/playground/tasks/light-chase/order.md) | A different sequence of spring-loaded buttons lights up | Five consecutive correct press-and-release cycles |
| [Domino Relay](src/arc/playground/tasks/domino-relay/order.md) | A gap moves along the chain and a spare stands nearby | After the program exits, one push reaches the last domino and topples it |

[Explore all four tasks offline](docs/playground.html?raw=true) with the bundled reference programs. Orbit the workstation, switch cameras and follow the inspection.

## Get started

The first demo needs [uv](https://docs.astral.sh/uv/getting-started/installation/) and OpenGL. It runs locally without Docker or an API key. On headless Linux ARC defaults to EGL. See [setup and troubleshooting](docs/running.md) for CPU rendering.

```bash
git clone https://github.com/lukehugh/autonomous-robot-commissioning.git
cd autonomous-robot-commissioning
uv sync --locked
uv run arc demo pick-and-place --watch
```

Open the local URL printed in the terminal. Watch the reference program find the cube with the camera, move it to the tray and wait for inspection. After the terminal prints **PASS**, press **Ctrl+C** to close the viewer or use a second terminal.

Next, run Spell It on a fixed layout and verify the result from its recorded trajectory.

```bash
uv run arc demo spell-it --word ARC --seed 7 --out runs/letters
uv run arc verify runs/letters
uv run arc view runs/letters
```

`arc view` stays open until Ctrl+C. Use `uv run arc export runs/letters -o runs/letters.html` for a portable copy. Choose a fresh output path each time.

## What if the arm gets in the way?

In the [gantry example](examples/gantry/README.md), a scripted engineer asks a Human Proxy to replace the arm. The proxy edits the station and estimates the cost. The engineer runs a test cycle and hands over the controller. Both participants leave before the first production job.

[![A tool call and its camera image beside the gantry, with gripper activity on the right.](docs/commissioning.png)](docs/gantry.html?raw=true)

[Download the commissioning replay](docs/gantry.html?raw=true) or run it on Linux with Docker. See [Docker setup](docs/running.md#complete-experiments-with-docker) and [build troubleshooting](docs/running.md#common-setup-issues) if dependency downloads time out.

```bash
containers/build.sh
uv run arc run pick-and-place \
  --engineer examples/gantry/engineer --proxy examples/gantry/proxy --watch
```

Follow the engineer in **Agent** and the equipment in **Activity**. Click a timestamp to see what the station was doing at that instant.

`arc export` includes the full recorded conversation by default. Use `--exclude-thinking` to omit reasoning text or `--exclude-agent` to omit the entire conversation. [Review sharing options](docs/running.md#private-recordings) before publishing a replay.

## Extend ARC

- **[Bring an agent](docs/agents.md)**. Connect a Python project, a container or a human to either role. Choose a [model service](docs/models.md) independently.
- **[Build a task](docs/tasks.md)**. Define a workstation, an order and an [acceptance test](docs/evaluation.md).
- **[Explore the infrastructure](docs/design.md)**. Use the [Python SDK](packages/arc-robot-sdk) to operate a running MuJoCo workstation.

**What did your agent leave behind?** Share a delivery, a workstation redesign or a failed inspection in the [Agent Showcase](https://github.com/lukehugh/autonomous-robot-commissioning/discussions/categories/show-and-tell). Tell us which decision surprised you.

[Ask a question](https://github.com/lukehugh/autonomous-robot-commissioning/discussions/categories/q-a), [propose a task](https://github.com/lukehugh/autonomous-robot-commissioning/issues/new?template=03-task.yml) or read the [contribution guide](CONTRIBUTING.md).

## Roadmap

- [x] Commission simulated workstations in ARC Playground
- [ ] Run and compare commissioning experiments at scale
- [ ] Test deliveries on industrial production orders
- [ ] Commission physical robot workstations

## Citation

```bibtex
@software{he2026arc,
  author  = {He, Yu},
  title   = {{ARC}: Autonomous Robot Commissioning},
  year    = {2026},
  version = {0.1.0},
  url     = {https://github.com/lukehugh/autonomous-robot-commissioning}
}
```

## Acknowledgements

OpenAI Codex collaborated with the author on platform design, implementation, visualization, documentation and testing. Thanks to the maintainers of MuJoCo, MuJoCo Menagerie, Pi and Three.js.

## License

ARC code is available under the [MIT License](LICENSE), copyright © 2026 Yu He. The Panda model, viewer dependencies and fonts retain their [upstream licenses](THIRD_PARTY.md).
