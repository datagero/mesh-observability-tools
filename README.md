# Mesh monitoring tools (PoC)

Small utilities (mostly “vibe-coded”) to help monitor a GitHub-based platform “mesh” using GitHub APIs + GitHub Actions signals.

## Included tools

- **`gh-actions-audit`**: scans repositories/branches and surfaces workflow health (broken/no-runs/missing/unknown), plus a self-contained HTML dashboard.
  - Module docs: `src/gh_workflow_audit/README.md`
  - Config template: `repos.example.json`

## Dev setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Add a token and repo config

```bash
cp env.example .env
cp repos.example.json repos.json
# edit .env and set GITHUB_TOKEN=...
# edit repos.json
```

## Run `gh-actions-audit`

```bash
PYTHONPATH=src python -m gh_workflow_audit --repo-config repos.json \
  --html-out out/gh-actions-audit.html \
  --json-out out/gh-actions-audit.json
```



