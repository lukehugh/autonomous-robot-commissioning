# Run ARC Playground

Start with the [standalone replay](playground.html?raw=true) to explore all four recorded tasks without installing ARC. Download the HTML file and open it locally in a current browser with WebGL 2, JavaScript and gzip decompression support. You can also [watch the video](spell-it.mp4?raw=true) without WebGL.

## Local workstation

Use [uv](https://docs.astral.sh/uv/getting-started/installation/) in the repository root. The workspace pins Python 3.12 for development. The packages support Python 3.12 and 3.13.

```bash
uv sync --locked
uv run arc list
uv run arc demo pick-and-place --watch
```

The terminal prints a new run directory and a local viewer URL. The demo runs once and stays available for replay until you press Ctrl+C. The workcell continues whether or not the browser is connected. Omit `--watch` to exit once the inspector finishes.

On a headless Debian or Ubuntu machine you can install Mesa and the OpenGL libraries with

```bash
sudo apt-get update
sudo apt-get install libegl1 libgl1 libglfw3 libegl-mesa0 libgl1-mesa-dri
```

ARC uses EGL by default on Linux. To explicitly select software rendering on a Mesa machine, try

```bash
EGL_PLATFORM=surfaceless LIBGL_ALWAYS_SOFTWARE=1 uv run arc demo light-chase
```

An existing `MUJOCO_GL` setting takes precedence. A local graphics driver or a working software renderer is required for RGB-D. The headless production path has been exercised on Linux. Other host platforms are unverified.

## Install from wheels

The source checkout includes the simulator, SDK, Docker build files and examples. To run local demos from downloaded wheels instead, place both matching wheels in an empty directory and run these commands there.

```bash
uv venv --python 3.12
uv pip install ./arc_robot_sdk-*.whl ./autonomous_robot_commissioning-*.whl
.venv/bin/arc list
.venv/bin/arc demo pick-and-place --watch
```

For a controller running on a separate computer, install just the [SDK](../packages/arc-robot-sdk) wheel. The distribution is `arc-robot-sdk` and its Python module is `arc_robot_sdk`.

## Try a new layout

```bash
uv run arc demo spell-it --word ARC --seed 3 --out runs/arc
uv run arc demo domino-relay --seed 5 --out runs/domino
uv run arc export runs/arc runs/domino -o runs/two-orders.html
```

Spell It accepts two to five ASCII letters, including duplicates. The default is ARC. The bundled controller reads the actual print in an overhead RGB-D exposure. It has the same job files as any submission.

`--out` always names a new directory. Use the default for unique, concurrent runs. Each demo binds its devices and optional viewer to separate automatic loopback ports. `--port` fixes the viewer port.

## Connect directly

```bash
uv run arc serve light-chase --watch --address 127.0.0.1:8000
```

In a second terminal use the [SDK](../packages/arc-robot-sdk/README.md). The station keeps stepping during client disconnects, API calls and pauses in your code. Use a different `--address` for concurrent manually controlled stations. Keep the endpoint on a trusted network. Device calls are unauthenticated and can move the virtual hardware.

Use `--no-cameras` to serve a station without rendering RGB-D. Motion, contact recording and the browser's geometry view still work. Public camera reads will wait for a frame and eventually time out. Ctrl+C closes the server and finalizes its recording.

## Inspect and replay

```bash
uv run arc view runs/arc
uv run arc verify runs/arc
uv run arc frame runs/arc --camera overhead --time 1.5 --out runs/exposure
```

The commands are independent. Open another terminal or close the viewer before running the next command. `arc view` works during a run or after it. Use `--clip development` or `--clip trial-002` with `arc frame` to select a particular stage. Use only your own or trusted run folders. They contain simulation models. Share the self-contained HTML when someone only needs to view a recording.

| Viewer control | Action |
| --- | --- |
| Drag, shift-drag, wheel | Orbit, pan, zoom |
| Space, left and right arrows | Play or pause, step one second |
| P and N | Step through agent and station events in time order |
| M or Key moments | Jump to a recorded milestone in a completed commissioning run |
| V or Present | Enter presentation mode with both feeds and optional fullscreen |
| Esc | Close an open dialog or exit the current viewing mode |
| Home and End | First and last frame of the selected stage |
| T, R, F, L | Toggle the TCP path, reset the view, focus, loop |
| Order | Open the contract, timing and contact summary |
| Devices | Inspect joint positions, gripper width and camera mounts |
| Checks | See the independent verdict and measurements |

During commissioning, **Agent** follows both participants while **Activity** follows the equipment. Select a card for details or its timestamp to seek. A link under a tool jumps to the first station event during that call. Other programs can operate the station at the same time. The arrows in **Agent** step through participant events alone.

On desktop, drag a window by its title bar, adjust its width along the inner edge or collapse it with the minus button. Double-click the title bar to restore it. On phones the current station action appears above the conversation. Choose **Engineering** in the stage menu to revisit the conversation after handoff.

Activity groups drive commands issued together. The workstation journal retains each call.

The 3D player redraws poses with display meshes. `arc frame` uses the original MuJoCo camera and writes RGB, optical-axis depth in metres and the timestamp. See [evaluation](evaluation.md) for details.

### Private recordings

Local viewers show messages, commands, results, images and any reasoning text supplied by the participant. Keep the printed URL private. The eye button hides reasoning previews on screen. Select a thinking card to read the text available at that point. For older recordings, **Est. timing** means the viewer spreads the text across the recorded turn duration.

Use `--no-thinking` with `arc view` or `arc run` to keep reasoning events out of the browser, or `--no-agent` to exclude the whole conversation. These switches leave the run logs intact.

By default, `arc export` embeds the full recorded conversation from both participants, including messages, tool calls, results, images, reports and available reasoning text. Files containing conversation events are created with owner-only permissions.

Use `--exclude-thinking` to omit reasoning events while keeping the rest. Use `--exclude-agent` to omit the entire conversation and keep the workstation replay, activity and checks. Both options apply to every run in the export.

```bash
uv run arc export runs/gantry -o runs/commissioning.html
uv run arc export runs/gantry --exclude-thinking -o runs/tools.html
uv run arc export runs/gantry --exclude-agent -o runs/workstation.html
```

Review the entire recording before sharing. Even collapsed cards are embedded in the file. Removing the conversation still leaves the order, workstation geometry, device names, activity and measurements in the replay. Keep personal exports under `runs/`, which Git ignores.

## Complete experiments with Docker

Use a local Linux Docker Engine with an isolated bridge network driver. ARC uses read-only mounts, Linux UIDs and a private Unix socket. Build the images once from the checkout, then rebuild after editing Python code, assets, locks or client scripts.

```bash
containers/build.sh
uv run arc evaluate pick-and-place src/arc/playground/tasks/pick-and-place/reference \
  --trials 3 --out runs/baseline
uv run arc verify runs/baseline
```

`arc evaluate` inspects a standalone program on fresh instances of the supplied installation. `arc run` includes the engineering shift, assistance and handoff. See the [scripted gantry example](../examples/gantry/README.md) and [agent guide](agents.md).

Docker uses Mesa software rendering by default. With a working NVIDIA Container Toolkit installation, add `--gpu` to give the simulator access to device 0. This does not expose the GPU to the delivery or either participant. Each additional experiment starts its own simulation, renderer and internal network. Watch the timing and dropped-exposure counters when choosing concurrency.

## Common setup issues

| Symptom | What to check |
| --- | --- |
| EGL initialization fails | Confirm a renderer is installed. Try the Docker path or a working MuJoCo backend. |
| Build-time package downloads time out on a local Docker bridge | On a trusted Linux build machine, `BUILD_NETWORK=host containers/build.sh` uses host networking for dependency installation. Runtime networks are still isolated. |
| No model responses | Check the [model service](models.md), key file permissions and request budget. |
| Empty replay at startup | Wait for the first state flush. Inspect `workstation.log` if the station process exited. |
| A run fails | Inspect `result.json`, the affected trial's `score.json`, `production.log` and `workstation.log`. A failed or missing handoff has an engineering status file. |
