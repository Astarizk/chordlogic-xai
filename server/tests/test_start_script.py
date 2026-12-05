"""The start script finds the full ChordLogic-Local folder, even when a half copy (llama.cpp only) is inside the clone."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "start_fretbot.ps1"


@pytest.mark.skipif(not shutil.which("powershell"), reason="needs Windows PowerShell")
def test_a_half_copy_inside_the_clone_is_skipped(tmp_path):
    clone = tmp_path / "chordlogic-xai"
    (clone / "ChordLogic-Local" / "llama.cpp").mkdir(parents=True)
    (clone / "ChordLogic-Local" / "llama.cpp" / "llama-server.exe").write_text("")
    full = tmp_path / "ChordLogic-Local"
    (full / "llama.cpp").mkdir(parents=True)
    (full / "llama.cpp" / "llama-server.exe").write_text("")
    (full / "adapters_gguf" / "final_model").mkdir(parents=True)
    (full / "adapters_gguf" / "final_model" / "adapter.gguf").write_text("")
    # only the two folder-search functions of the script are run
    src = SCRIPT.read_text(encoding="utf-8")
    funcs = "\n".join(m.group(0) for m in re.finditer(r"(?ms)^function (Find-ModelDir|Find-LocalDir)\b.*?^}", src))
    command = f"$env:CHORDLOGIC_LOCAL=''; $root='{clone}'\n{funcs}\nFind-LocalDir"
    out = subprocess.run(["powershell", "-NoProfile", "-Command", command], capture_output=True, text=True)
    assert out.stdout.strip() == str(full)
