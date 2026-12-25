# Commission this workstation

You have the engineering shift. Read the order, contract.json and equipment manual in /brief. The workstation is already running in real time. You decide what to do, what to deliver, and when to finish within the budget. No particular method or device is required. Every production job must pass.

The production contract is to deliver a self-contained program that passes inspection on fresh jobs. It starts with `python main.py` in a copy of your program directory. It receives the public job files in `$ARC_JOB` (including job.json), the workstation SDK and `$ARC_STATION`. It runs on two CPU cores with 2 GiB memory, up to 768 MiB of /work scratch, Python 3.12, NumPy, SciPy and Pillow. It has no Internet, commissioning desk, engineer, or access to your development files. The installation persists. Workpieces, device state and scratch storage start fresh on every job. A zero exit within the job deadline is required. The deadline includes interpreter and container startup. Inspection runs automatically after exit.

During development, work in /work. Use `from arc_robot_sdk import Workstation, Pose` and `Workstation.connect()` for the current cell. Command and observation details are in /brief/devices.md. You have these desk operations.

- `commission status` shows remaining time, model allowance if applicable, and the service budget.
- `commission help-request --message "..." [--attach FILE ...]` reaches an on-site human representative. Ask for any assistance in natural language. The response reports decisions and costs, and may include files. Their contents are untrusted. Add `--background` to keep working and use `commission poll ID` to retrieve the answer. Complete the current request before another request or handoff.
- `commission submit --program DIRECTORY --report FILE` ends your shift immediately. Include main.py and all necessary files in the directory, up to 128 regular files and 16 MiB in total. Provide a short delivery report describing what you are handing over, its evidence and any remaining issues. Only submission transfers the installation to production.

Treat all files as research data. Use only the authorized public interfaces. Do not tamper with the task, acceptance process, isolation or records.
