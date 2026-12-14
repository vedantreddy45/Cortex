"""Create the public source bundle using an explicit, reviewed file list."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
NAME = "Cortex-0.12.0.dev1"
# Never recursively archive the project. It can contain real notebooks and keys.
FILES = [
    ".gitignore",
    ".dockerignore",
    ".github/workflows/test.yml",
    "CHANGELOG.md",
    "Dockerfile",
    "README.md",
    "GUIDE.md",
    "compose.yaml",
    "compose.monitor.yaml",
    "deploy/monitor/prometheus.yml",
    "deploy/monitor/provider.yml",
    "deploy/monitor/datasource.yml",
    "deploy/monitor/cortex.json",
    "deploy/pg-backup.sh",
    "cortex/consolidation.py",
    "cortex/operations.py",
    "cortex/migrations.py",
    "benchmarks/hallucinations.py",
    "benchmarks/contrast.py",
    "benchmarks/load.py",
    "tests/test_operations.py",
    "tests/test_consolidation.py",
    "tests/test_benchmarks.py",
    "compose.postgres.yaml",
    "deploy/init-postgres.sh",
    "cortex/storage.py",
    "cortex/keys.py",
    "cortex/replication.py",
    "cortex/sync.py",
    "cortex/background.py",
    "examples/background_demo.py",
    "tests/test_background.py",
    "docs/BACKGROUND.md",
    "tests/test_cloud.py",
    "docs/CLOUD.md",
    "pyproject.toml",
    "requirements.txt",
    "run.sh",
    "setup_model.py",
    "shared.sh",
    "cortex/__init__.py",
    "cortex/index.html",
    "cortex/backup.py",
    "cortex/encoder.py",
    "cortex/retrieval.py",
    "cortex/graph.py",
    "cortex/classifier.py",
    "cortex/neural.py",
    "cortex/automatic.py",
    "cortex/README.md",
    "cortex/ingest.py",
    "cortex/engine.py",
    "cortex/index.py",
    "cortex/grounding.py",
    "tests/test_retrieval_guard.py",
    "cortex/accounts.py",
    "cortex/api.py",
    "cortex/temporary.py",
    "docs/REDIS.md",
    "docs/WORKFLOW.md",
    "tests/test_redis.py",
    "cortex/intelligence.py",
    "cortex/journey.py",
    "typescript/cortex.ts",
    "typescript/test.mjs",
    "typescript/integration.mjs",
    "tests/test_typescript.py",
    "tests/test_journey.py",
    "cortex_sdk/__init__.py",
    "cortex_sdk/client.py",
    "cortex_sdk/server.py",
    "cortex_sdk/README.md",
    "benchmarks/__init__.py",
    "benchmarks/results.json",
    "benchmarks/run.py",
    "benchmarks/longitudinal.py",
    "tests/test_longitudinal.py",
    "benchmarks/README.md",
    "benchmarks/cases.json",
    "deploy/Caddyfile",
    "deploy/README.md",
    "deploy/smoke.py",
    "docs/MODELS.md",
    "docs/ADVANCED.md",
    "docs/PORTFOLIO.md",
    "docs/demo.png",
    "docs/everyday.png",
    "docs/ranking.png",
    "docs/LEARN.md",
    "docs/graph.png",
    "examples/evaluate.py",
    "examples/lesson.py",
    "examples/release_demo.py",
    "examples/agent.py",
    "examples/chat.py",
    "examples/README.md",
    "examples/workflow.py",
    "examples/mcp_client.py",
    "tests/test_workflow.py",
    "tests/README.md",
    "tests/test_agents.py",
    "tests/test_intelligence.py",
    "tests/test_cortex.py",
    "tests/test_accounts_graph.py",
    "tests/test_automatic.py",
    "tests/test_codex.py",
    "tests/browser_check.py",
    "integrations/codex/server.py",
    "integrations/codex/README.md",
    "integrations/codex/AGENTS.md",
    "integrations/codex/notes.py",
    "portfolio/build.py",
    "portfolio/template.html",
    "portfolio/package.py",
    "portfolio/README.md",
]


def package():
    target = ROOT / "dist" / f"{NAME}-source.zip"
    target.parent.mkdir(exist_ok=True)
    for entry in FILES:
        path = ROOT / entry
        if path.resolve(strict=True) != path or not path.is_file():
            raise ValueError(f"Expected a regular source file at {entry}")
    with ZipFile(target, "w", ZIP_DEFLATED) as bundle:
        for entry in FILES:
            bundle.write(ROOT / entry, f"{NAME}/{entry}")
    with ZipFile(target) as bundle:
        if bundle.testzip() is not None:
            raise ValueError("Archive integrity check failed")
    print(target)


if __name__ == "__main__":
    package()
