"""An order specifies outcomes. Implementations and role choices live outside the task."""

import json
import runpy
import shutil
from abc import ABC, abstractmethod
from pathlib import Path

from arc.sim import World

from .trial import Trial, Verdict

TASKS = Path(__file__).parents[1] / "playground" / "tasks"


class Task(ABC):
    title: str
    version = 1
    timeout = 45
    observe = 1.0
    equipment: Path | None = None
    camera: str | None = None

    def __init__(self, root: Path, options: dict):
        self.root = root
        self.options = options
        self.slug = root.name

    def order(self) -> str:
        return (self.root / "order.md").read_text()

    def manual(self) -> str:
        return (self.root / "devices.md").read_text()

    def brief(self, dest: Path):
        """Present the same public inputs in the workshop and in production."""
        dest.mkdir(parents=True, exist_ok=True)
        if (self.root / "spec").is_dir():
            shutil.copytree(self.root / "spec", dest, dirs_exist_ok=True)
        (dest / "order.md").write_text(self.order())
        (dest / "devices.md").write_text(self.manual())
        (dest / "job.json").write_text(
            json.dumps(
                {
                    "task": self.slug,
                    "version": self.version,
                    "timeout_s": self.timeout,
                    "options": self.options,
                },
                indent=2,
            )
            + "\n"
        )

    @abstractmethod
    def build(self, seed: int, layout: dict) -> World:
        """Bind public devices in a fresh instance of the installed station."""

    def finish(self, world: World):
        """Optional independent physical test after the delivered process exits."""
        return None

    def revise(self, config: dict, request: dict) -> tuple[dict, set[str]]:
        """Return the prospective layout and the joints to initialize afresh."""
        raise ValueError("This station does not support maintenance")

    @abstractmethod
    def score(self, trial: Trial) -> Verdict:
        """Inspect physical evidence without executing the submission."""


def task_dirs():
    return sorted(f.parent for f in TASKS.glob("*/task.py"))


def load_task(name: str | Path, options: dict | None = None) -> Task:
    """The researcher chooses a trusted task directory, never an agent-controlled path."""
    root = (TASKS / name) if str(name) in {path.name for path in task_dirs()} else Path(name)
    root = root.resolve()
    if not (root / "task.py").is_file():
        raise ValueError(f"Unknown task {name}. See 'arc list' or supply a task directory.")
    cls = runpy.run_path(str(root / "task.py"))["Challenge"]
    if not issubclass(cls, Task):
        raise TypeError("Challenge must extend arc.benchmark.Task")
    return cls(root, options or {})
