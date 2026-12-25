# Contributing to ARC

Try an [order](README.md#arc-playground), [bring an agent](docs/agents.md) or [build a new task](docs/tasks.md). Contributions can include reproducible failures. A small case that exposes an ambiguous acceptance test or a useful form of human assistance is valuable.

## Share a run

Post in the [Agent Showcase](https://github.com/lukehugh/autonomous-robot-commissioning/discussions/new?category=show-and-tell) under **Show and tell**. Include the order, who made the engineering decisions, what changed and what happened on fresh jobs. A short account of a failed handoff is welcome. If you share a replay, [review the export](docs/running.md#private-recordings) first.

Use [Q&A](https://github.com/lukehugh/autonomous-robot-commissioning/discussions/categories/q-a) for setup questions. [Open an issue](https://github.com/lukehugh/autonomous-robot-commissioning/issues/new/choose) for a bug, feature request or new task proposal.

## Where changes live

- [Simulation](src/arc/sim) owns time, devices, physical state, maintenance and evidence. [The SDK](packages/arc-robot-sdk) is a separate client package. Keep task logic and simulator imports out of it.
- [Runtime](src/arc/runtime) coordinates isolated roles, accounting, handoff and independent jobs. Keep planning strategies inside participant projects so different agents can compete under the same contract.
- [Benchmark](src/arc/benchmark) defines tasks, trials and inspection. [Playground](src/arc/playground) supplies the tabletop equipment, public orders and demonstrators. Keep the acceptance criteria about observable outcomes. Include a negative test when adding a new check.
- [Viewer](viewer) renders recorded runs. Keep offline files self-contained. Label scripted examples and model runs clearly. For a public recording, review all embedded text, code, images and tool outputs, including collapsed cards.

## Local checks

Run from the repository root using [uv](https://docs.astral.sh/uv/getting-started/installation/).

```bash
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run pytest -q
```

For the complete integration suite, follow [the Linux rendering and Docker setup](docs/running.md), then run

```bash
containers/build.sh
uv run pytest -q --render --docker
uv build --all-packages
```

The tests use local loopback connections and temporary folders. The rendering suite launches four real-time demos concurrently. The Docker tests use local images, scripted participants and the public SDK. Neither suite calls a paid provider. On a CPU renderer use `LP_NUM_THREADS=2` and `OPENBLAS_NUM_THREADS=1` to reduce oversubscription.

## Browser changes

The prebuilt player and Panda meshes ship with ARC. Running and watching a task requires no Node.js installation. To change the viewer, use Node.js 24, npm and a local copy of Chrome. Set `CHROME` to its executable path if needed.

```bash
npm --prefix viewer ci --ignore-scripts
npm --prefix viewer run build
npm --prefix viewer test -- ../docs/playground.html ../docs/gantry.html ../docs/spell-it.html
uv run npm --prefix viewer run test:live
```

The browser tests open the reference gallery, scripted gantry and [recorded agent run](examples/spell-it/README.md) offline. The last check compares the controller in the replay with the submitted file. Preserve the original delivery when updating the player. The live test reconnects to a persistent workstation, then checks the final inspection on a separate demo.

To refresh the reference gallery and [gantry example](examples/gantry/README.md), regenerate the files below and inspect them before replacing the bundled recordings. npm resolves test paths from `viewer/`.

```bash
uv run arc demo spell-it --word ARC --seed 3 --out runs/arc
uv run arc demo pick-and-place --seed 7 --out runs/pick
uv run arc demo light-chase --seed 15 --out runs/light
uv run arc demo domino-relay --seed 5 --out runs/domino
uv run arc export runs/arc runs/pick runs/light runs/domino -o runs/playground.html
uv run arc export runs/gantry -o runs/gantry.html
npm --prefix viewer test -- ../runs/playground.html ../runs/gantry.html
```

Use fresh directories and file names each time. The seeds fix the job layouts. Wall-clock timing and rendering can vary. The optional `node viewer/preview.mjs runs/playground.html runs/frames` captures the first order at 4× playback for a 15 fps preview. The separate `uv run viewer/panda.py` downloads the pinned upstream model and rebuilds the detailed viewer mesh. See [third-party notices](THIRD_PARTY.md) before replacing any asset.

## Sharing a change

Keep private replays and camera exports under `runs/`. Before adding a replay to `docs/`, inspect the whole recording, including model reasoning, tool output, images, the order and workstation geometry. The export includes the conversation by default. Review the [export options](docs/running.md#private-recordings) before staging files. The [Spell It example](examples/spell-it/README.md) preserves its original transcript and records the exact change to the runnable copy.

Describe the goal and the smallest command that reproduces the behaviour. Include hardware, task, seed, versions and the checks you ran. Keep local configuration and credentials out of Git. Give each new asset a source and a license. Keep repository documentation and public interfaces in English.

For screenshots, talks and project links, use the [ARC logo and visual guide](docs/brand/README.md).
