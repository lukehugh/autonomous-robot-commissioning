import os
import sys

import pytest

if sys.platform.startswith("linux"):
    os.environ.setdefault("MUJOCO_GL", "egl")


@pytest.fixture
def world():
    from arc.benchmark import load_task

    return load_task("pick-and-place").build(1, {})


def pytest_addoption(parser):
    parser.addoption("--render", action="store_true", help="Run real-time RGB-D integrations")
    parser.addoption("--docker", action="store_true", help="Run isolated ARC container tests")


def pytest_collection_modifyitems(config, items):
    for item in items:
        for name in ("render", "docker"):
            if name in item.keywords and not config.getoption("--" + name):
                item.add_marker(pytest.mark.skip(reason=f"Requires --{name}"))
