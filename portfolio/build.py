"""Render a portable HTML case study from public benchmark data and demo images."""

import base64
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build():
    results = json.loads((ROOT / "benchmarks/results.json").read_text())
    assets = [
        "data:image/png;base64,"
        + base64.b64encode((ROOT / f"docs/{name}.png").read_bytes()).decode()
        for name in ("demo", "ranking", "graph")
    ]
    template = (ROOT / "portfolio/template.html").read_text()
    rendered = template.replace(
        "__RESULTS__", json.dumps(results).replace("<", "\\u003c")
    ).replace("__SCREENS__", json.dumps(assets))
    target = ROOT / "dist" / "Cortex-portfolio.html"
    target.parent.mkdir(exist_ok=True)
    target.write_text(rendered)
    print(target)


if __name__ == "__main__":
    build()
