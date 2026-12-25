"""Called only inside the disconnected builder. Its stdout is untrusted XML."""

import os
import runpy
import sys
from xml.etree import ElementTree as ET

os.chdir("/project")
sys.path.insert(0, "/project")
root = runpy.run_path("station.py")["blueprint"]()
sys.stdout.buffer.write(ET.tostring(root, encoding="utf-8"))
