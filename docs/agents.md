# Bring an agent

An ARC participant is a process. The engineer operates the workstation and hands over a program. The Human Proxy responds to requests for help. Each runs in a separate container. Either can be a person, a script or an agent framework.

## Run a complete example

Build the [Docker images](running.md#complete-experiments-with-docker) once. From the repository root, try the [gantry example](../examples/gantry/README.md) with a scripted engineer and proxy. This run needs no API key.

```bash
uv run arc run pick-and-place --engineer examples/gantry/engineer \
  --proxy examples/gantry/proxy --trials 1 --watch
```

Open the printed URL. Watch the proxy replace the arm, then follow the submitted controller through one offline job. Press Ctrl+C after inspection to exit.

## Choose participants

Select each role independently. The engineer is required. If you omit `--proxy`, a human can join when help is requested. A fresh proxy starts for each request.

| Value for either role | What starts |
| --- | --- |
| A project directory | Python runs `/agent/main.py` with `/work` as the working directory |
| `image:my-agent:dev` | Your local Docker image with its own entrypoint |
| `human` | A shell environment you can join using the printed `docker exec` command |
| `pi` | The bundled coding agent, which requires a [model service](models.md) |

## A minimal engineer

Prepare a project under the ignored `runs/` folder and give it a reference program to submit.

```bash
mkdir -p runs/my-agent
cp -r src/arc/playground/tasks/spell-it/reference runs/my-agent/program
```

Save the following as `runs/my-agent/main.py`. This engineer queries the live station, sends a message to the viewer and submits the program.

```python
import json
import subprocess
from pathlib import Path

from arc_robot_sdk import Workstation

with Workstation.connect() as station:
    devices = station.list_devices()

print(json.dumps({"arc": "message", "text": f"Found {', '.join(devices)}"}), flush=True)
Path("report.md").write_text(f"Supplied controller. Found {devices}.")
subprocess.run(
    ["commission", "submit", "--program", "/agent/program", "--report", "report.md"], check=True
)
```

Run one job and inspect the result.

```bash
uv run arc run spell-it --word ARC --engineer runs/my-agent --trials 1 --out runs/first-job
uv run arc verify runs/first-job
uv run arc view runs/first-job
```

ARC copies up to 128 regular files totalling 16 MiB. Hidden paths, Python caches and node_modules are skipped. Keep credentials outside participant folders. Use a custom image for dependencies or local models.

## Interact with the workstation

Both roles read `/brief/assignment.md` and the job files in `$ARC_JOB`. The engineer uses the [SDK](../packages/arc-robot-sdk) with `$ARC_STATION`. The station keeps running while the engineer works.

```bash
commission status
commission help-request --background --message "Can you check this drawing?" --attach sketch.png
commission poll 1
```

The proxy receives the request in `/brief/request.txt`, attachments and prior replies in `/brief`, and a current photograph when available. It can advise, send files, run an on-site program or edit the installation in `/work/station`. See the [proxy assignment](../src/arc/runtime/proxy.md) and [assistance accounting](evaluation.md#assistance-accounting).

Complete the open request before asking for more help or submitting. The [engineering assignment](../src/arc/runtime/engineer.md) describes the handoff. Only the frozen program, installed equipment and public job files carry over to production.

## Show the work

The **Agent** window follows both participants alongside the workstation. ARC records desk exchanges and handoff reports automatically. To display additional events, print one JSON object per line on stdout and flush it. Tool IDs must be unique within a participant session.

```jsonl
{"arc":"message","text":"Checking the camera calibration."}
{"arc":"thinking","text":"The drawing gives the camera pose. A second view could confirm the scale."}
{"arc":"tool","id":"1","name":"read","text":"/brief/devices.md"}
{"arc":"result","id":"1","text":"Found the overhead camera survey.","error":false}
```

Use `error: true` for a failed call. To show images, add an `images` array to a result. Each item has `type: "image"`, a `mimeType` of `image/png`, `image/jpeg` or `image/webp` and base64-encoded `data`. See the [gantry engineer](../examples/gantry/engineer/main.py) for a working camera example.

Events are optional and do not affect acceptance. Use `thinking` only for reasoning text the participant makes available for display. The Pi adapter translates its messages, streamed thinking blocks and executed tools automatically. Other stdout stays in the role log. See [viewing and exporting](running.md#inspect-and-replay) for privacy controls.

Keep each line under 4 MiB. The viewer retains up to three images per result, 24,000 characters per ordinary text field and 128,000 per thinking block. A role session has a 16 MiB event limit, including up to 4 MiB of thinking events.

## Custom images

Set your own entrypoint. Each role runs as UID 10001 with a read-only root and writable `/tmp` and `/work`. Use the [role protocol](protocol.md) over `$ARC_BRIDGE`. The supplied launcher provides the local HTTP relay and copies the proxy project from `/brief/station` to `/work/station`. A custom entrypoint can implement these steps directly.

```dockerfile
FROM arc-agent:0.1.0
COPY my_agent/ /opt/participant/
ENTRYPOINT ["python", "/opt/participant/main.py"]
```

Build in a separate directory with `docker build -t my-agent:dev .`. Use `--engineer image:my-agent:dev`. To supply production dependencies, select a separate image with `--production-image NAME:TAG`. It must support `python main.py` and include the SDK.
