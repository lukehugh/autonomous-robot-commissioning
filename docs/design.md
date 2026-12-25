# How ARC works

ARC studies how much human engineering it takes to automate physical work. A participant can adapt its software to a workstation or ask for changes to the workstation itself. The benchmark measures the effort spent on commissioning and whether the resulting installation works after handoff.

## One run

1. The [engineer](agents.md) receives the order, device manual, budget and access to a running workstation. It can experiment and request help. The task defines the acceptance criteria. The engineer chooses its methods and when to submit.
2. The [Human Proxy](../src/arc/runtime/proxy.md) can answer questions, perform work or change the installation. The desk records decisions, estimated labour, costs and installation changes.
3. Handoff freezes the program and equipment design. Both participants disconnect. Each production job starts with fresh workpieces and device state, then runs the delivery offline.
4. The [inspector](evaluation.md) checks the recorded physical outcome and the program deadline. The original arm can be replaced or left unused.

## Infrastructure

The [station](../src/arc/sim/server.py) advances MuJoCo at a 2 ms step with a 1:1 wall-clock target. The [SDK](../packages/arc-robot-sdk) sends device calls over ZeroMQ and MessagePack. Cameras render sampled poses on a separate worker. Motions and physics continue when a client disconnects.

Each [commissioning run](../src/arc/runtime/run.py) has its own Docker network and output directory. Participants access the desk through private sockets. An optional [model service](models.md) runs through the host. Agent events are for observation and never control the simulation.

The proxy edits a Python project. An isolated builder emits equipment data for validation. During an approved rebuild the simulator pauses, transfers compatible named state, interrupts active motions and starts a new recording segment. Restocking replaces development workpieces.

The [viewer](running.md#inspect-and-replay) reads recorded poses, activity and optional participant events. It has no control path to the station.

## Benchmark

A [task](tasks.md) supplies public requirements, randomized inputs, a station and an independent inspection. The [Playground](../src/arc/playground/tasks) orders share a tabletop, a Panda arm and RGB-D cameras. The researcher can inspect task code and trial seeds. The participant receives only the public brief and device interfaces.

The Playground models independent jobs in simulation. Its actuators, contacts, sensors and service estimates are approximations. Passing an order does not establish real-world reliability.
