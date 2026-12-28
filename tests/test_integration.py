"""Runs the end-to-end shell tests (relay + agent + real tmux). Skipped without tmux, curl or bash."""
import os, shutil, subprocess, sys
from pathlib import Path
import pytest

HERE = Path(__file__).parent
needs = pytest.mark.skipif(not all(shutil.which(x) for x in ("tmux", "curl", "bash", "sha256sum")) or sys.platform.startswith("win"),
                           reason="needs tmux, curl, bash and sha256sum (macOS: brew install coreutils, or run inside WSL/Linux)")


@needs
@pytest.mark.parametrize("script", ["test_e2e.sh", "test_unstuck.sh", "test_security_e2e.sh"])
def test_script(script):
    r = subprocess.run(["bash", str(HERE / script)], capture_output=True, text=True, timeout=180)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
