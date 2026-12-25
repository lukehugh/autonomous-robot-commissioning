# Evaluate an installation

A commissioning run answers two questions. What did it take to get the station ready? Can the resulting installation meet the order when the engineer and the Human Proxy have left?

Use `arc run` to measure both. Use `arc evaluate` for a standalone program on the supplied installation. `arc demo` runs a trusted reference locally for illustration. A persistent `arc serve` session has no inspector.

## Acceptance

The engineer chooses when to submit. ARC freezes the program and installation, closes development and draws a starting seed. Use `--test-seed` to specify it. Each successive job increments the seed by one.

Every job starts with fresh parts, device state and local storage. The program must exit successfully within its deadline. The inspector then observes the station and applies the checks below. All jobs must pass. Missing a handoff fails the run. An interrupted recording cannot establish a pass.

| Order | Job deadline | Observation after exit | Physical evidence |
| --- | ---: | ---: | --- |
| [Pick and Place](../src/arc/playground/tasks/pick-and-place/order.md) | 35 s | 1 s | Stable, released cube on the tray, within horizontal and height tolerances |
| [Spell It](../src/arc/playground/tasks/spell-it/order.md) | 105 s | 1 s | Correct sequence and settled, released tiles within position and rotation tolerances |
| [Light Chase](../src/arc/playground/tasks/light-chase/order.md) | 55 s | 1 s | Five consecutive correct release events by program exit |
| [Domino Relay](../src/arc/playground/tasks/domino-relay/order.md) | 45 s | 2 s | Ready end pieces, a time-ordered impact path after the push and a fallen finisher |

For the placement orders, the final half-second requires translational speed below 10 mm/s and angular speed below 0.3 rad/s at every sample. Continuous exclusive support uses contact episodes from the physics loop. The relay inspector infers propagation from new contacts with normal impulse above 0.00001 newton seconds. This is a physical proxy for propagation. It cannot establish that a particular impulse was necessary.

## Resource contract

| Resource | Default | Scope |
| --- | ---: | --- |
| Commissioning | 1,200 s | Whole engineering shift, including waits for help |
| Proxy | 420 s | One request, bounded by the remaining shift |
| Assistance | USD 225 | Simulated work charged to `--service-usd` |
| Built-in model service, when enabled | 160 calls | Shared across both roles. See [model settings](models.md) for provider limits. |
| Production | 3 jobs | Same submission and installation each time |
| Offline process | 2 CPUs, 2 GiB RAM | Per job, up to 768 MiB of /work and 512 MiB of /tmp, both memory backed |
| Submitted files | 128 files, 16 MiB | One program or attachment tree |

The job deadline includes Docker process launch and Python startup. Station startup and post-exit inspection are separate. The default production image supports NumPy, SciPy, Pillow and the SDK. A researcher can preinstall additional local dependencies in a production image. The `--gpu` flag affects the station cameras only. Production has access to the workcell via an internal network. Neither commissioning role, a model gateway nor an Internet connection is supplied to the program. Method, mechanism and use of the original arm are open choices.

## Assistance accounting

The [factory scenario](../src/arc/runtime/factory.json) supplies fictional rates and calibration examples. The proxy estimates quantities, justifies each step and distinguishes incurred work from proposed work. A human can fill the same schema. Estimates are modelling assumptions. Record which proxy and factory revision produced them.

```json
{
  "incurred": {
    "lead_min": 5,
    "steps": [
      {
        "work": "Measure the available rail clearance",
        "basis": "One accessible dimension, using the factory measurement anchor",
        "evidence": "anchor",
        "tech_min": 5
      }
    ]
  },
  "quote": {
    "lead_min": 35,
    "steps": [
      {
        "work": "Draw a rail bracket",
        "basis": "Similar to a new small part in the factory drawing example",
        "evidence": "analogy",
        "eng_min": 35
      }
    ]
  }
}
```

The measurement costs USD 1.13 after rounding. The drawing is a quote and leaves the budget unchanged. An approved installation, restock, returned files or on-site program needs an incurred bill. On-site work is charged even if the delegated program fails. A rejected installation can be revised before the deadline. There is no fixed catalogue of allowed modifications.

| Resource | Field | USD per unit |
| --- | --- | ---: |
| Technician minute | `tech_min` | 0.225 |
| Engineer minute | `eng_min` | 0.45 |
| Machine minute | `machine_min` | 0.15 |
| Purchases in USD | `buy_usd` | 1.00 |
| Outage minute | `down_min` | 0.30 |

Enter totals per step and omit unused resources. Each step needs work, basis, evidence and a positive cost. Enter the total lead time in `lead_min`, allowing for parallel work and waiting. Outage cannot exceed lead time. Each estimate supports up to 64 steps. ARC rounds the total to cents.

The low and high totals multiply each line by its evidence range. `anchor` uses 0.9–1.15, `analogy` 0.7–1.5 and `rough` 0.5–2. These illustrate sensitivity, with no probabilistic interpretation. Separate reported human time, actual model usage, measured waiting time and the short simulation rebuild pause. ARC does not wait for a fictional procurement lead time.

## Evidence

Each run gets a new directory. Relevant files depend on the mode.

| Path | Contents |
| --- | --- |
| `session.json`, `job/` | Format, ARC version, task and public inputs |
| `commissioning.json`, `engineering/`, `assistance/` | Role configuration, development records and request history |
| `services.json`, `handoff.json` | Work orders, cost estimates and fingerprints of the delivery |
| `installed/`, `delivery/` | Installed project when available, frozen program and optional report |
| `production.json`, `trial-NNN/input.json` | Image IDs, seeds, selected options and installed layout for container jobs |
| `development/world/`, `trial-NNN/world/` | Events, telemetry and one scene per installation revision |
| `trial-NNN/process.json`, `score.json`, `checksums.json` | Exit, time, checks, metrics and evidence digests in each trial |
| `result.json` | Aggregate acceptance, plus commissioning totals when applicable |

Each scene contains MuJoCo XML and assets, device metadata and little-endian float64 state rows at 30 Hz. Rows hold simulation time, joint positions and velocities and motion-capture poses. The journal stores commands, motion and contact episodes. Video is omitted. Use `arc frame` to render the nearest saved state with MuJoCo. A live camera may skip exposures under load. The WebGL player uses interpolated transforms, separate lighting and display meshes. The recording supports review and regrading, without promising exact simulation restart or pixel-identical images across drivers.

The workstation targets 500 steps/s. Timing events cover complete windows of about one second. `telemetry.json` summarizes device calls, rejected calls, contact count, peak normal force and geometry pair, skipped camera exposures, worst step lag, pauses and simulator faults. Report performance alongside timing and contact evidence. A contact peak is an observation, without an assumed universal injury or damage threshold. Simulator instability invalidates the evidence.

```bash
uv run arc verify runs/letters
uv run arc frame runs/letters --clip trial-001 --time 3 --out runs/exposure
```

Verification checks local SHA-256 digests and repeats inspection without executing the submitted program. For container jobs it also compares the frozen delivery, installed source if present, seeds and trial layouts against the handoff and production plan. A verified failure is still a failure. Checksums detect accidental changes. Trust the source of the recording, the task and the manifests. Raw run directories may contain submitted files, provider exchanges, drawings and private logs. Review any export before sharing.
