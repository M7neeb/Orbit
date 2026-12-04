"""Run by the release workflow with the bundled Python: skills can be read, and a skill script runs on its own."""
import subprocess
import sys

import yaml

meta = yaml.safe_load('name: pdf\ndescription: Test\nmetadata:\n  orbit-scripts: "yes"\n')
assert meta["metadata"]["orbit-scripts"] == "yes", meta
# Skill scripts run isolated (-I) and without site-packages (-S); that must still start.
out = subprocess.run([sys.executable, "-I", "-S", "-c", "import json; print(json.dumps([1]))"],
                     capture_output=True, text=True, timeout=60)
assert out.returncode == 0 and out.stdout.strip() == "[1]", out
print("ok")
