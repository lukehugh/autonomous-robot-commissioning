# Swap the arm for a gantry

This scripted example demonstrates the commissioning protocol. Both participants are ordinary Python projects. Their decisions are fixed in the example. There are no model calls. Open [the portable replay](../../docs/gantry.html?raw=true) locally to watch the equipment change and one fresh job.

From the repository root with a local Docker Engine, run

```bash
containers/build.sh
uv run arc run pick-and-place --engineer examples/gantry/engineer \
  --proxy examples/gantry/proxy --trials 2 --test-seed 200 --out runs/gantry --watch
```

1. The [engineer](engineer/main.py) checks the initial device list, makes a background request and attaches the public drawing requirements.
2. The [proxy](proxy/main.py) submits the [replacement station](proxy/station.py), a calibration file and a simulated service bill. A disconnected process evaluates the source. The live simulator receives a data-only installation.
3. The engineer checks the nominal origin and new devices, runs the [standalone program](engineer/program/main.py) on the development cell, records overhead images before and after the cycle, then submits it.
4. Both participants leave. Fresh orders use the approved geometry. The original tray tolerance, contact rules and deadline still apply.

Press **V** for presentation mode. Compare the two `list_devices` results in **Agent**. Select the station events under `test_cycle` to see the drives move in **Activity**. At handoff the agent window closes and production begins. `uv run arc verify runs/gantry` repeats inspection from the recorded states and contacts.

The XYZ mechanism is an idealized example with gravity compensation. The simulated installation costs USD 198, including USD 162 for the kit and USD 36 for labour and downtime. See [assistance accounting](../../docs/evaluation.md#assistance-accounting) for the factory assumptions.
