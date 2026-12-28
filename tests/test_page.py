import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "web" / "index.html"


def test_page_loads_nothing_from_outside():
    html = PAGE.read_text()
    sources = re.findall(r"<(?:script|link|img|iframe)[^>]*(?:src|href)=\"([^\"]+)\"", html)
    assert sources == ["data.js"]
    assert "fetch(" not in html and "import " not in html


def _playwright() -> bool:
    node = shutil.which("node")
    return bool(node) and subprocess.run([node, "-e", "require('playwright')"], capture_output=True).returncode == 0


@pytest.mark.skipif(not _playwright(), reason="needs node with Playwright and Chromium")
def test_page_traces_each_answer_on_a_phone_offline():
    run = subprocess.run(["node", str(ROOT / "tests" / "page_check.js"), str(PAGE)],
                         capture_output=True, text=True, timeout=120, check=True)
    out = json.loads(run.stdout)
    assert out["count"] == "500 of 500 questions"
    assert out["errors"] == [] and out["external"] == [] and out["overflow"] <= 0
    assert out["answers"]["too early"] == "Not reported as of that date" and out["links"]["too early"] == 0
    assert out["links"]["lookup"] == 1 and out["links"]["restated"] == 1
    assert out["links"]["growth"] == 2 and out["links"]["margin"] == 2
    assert out["answers"]["growth"].endswith("%") and out["answers"]["lookup"].startswith(("$", "-$"))
    quarters = out["quarters"]
    assert quarters["count"] == "50 of 500 questions" and all(k.endswith("growth · quarter") for k in quarters["shown"])
    assert "from the same quarter a year earlier" in quarters["detail"] and "Same quarter a year earlier: " in quarters["detail"]
    neg = out["negative"]
    exact = f"-${-neg['value']:,}"
    assert neg["calc"] == f"{exact}, as reported" and neg["fact"] == f"Figure: {exact}"
    assert neg["answer"].startswith("-$") and "'s'" not in neg["question"]
