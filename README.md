# poc-platform

This repo contains a Proof of Concept (PoC) CLI to audit GitHub Actions workflows across repositories and highlight broken pipelines.

## Quick start

Prereqs:
- Python 3.10+
- A GitHub token with permissions to read repos and Actions metadata (commonly `repo` scope for private org repos)

Install:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create your env file (recommended):

```bash
cp env.example .env
# then edit .env and set:
# GITHUB_TOKEN=...
# GITHUB_ORG=twlabs
```

Scan an org:

```bash
PYTHONPATH=src python -m gh_workflow_audit --org twlabs
# or, if GITHUB_ORG is set in .env:
PYTHONPATH=src python -m gh_workflow_audit
```

Scan specific repos:

```bash
PYTHONPATH=src python -m gh_workflow_audit --repo owner1/repo1 --repo owner2/repo2
```

Write report files:

```bash
PYTHONPATH=src python -m gh_workflow_audit --org your-org --md-out out/audit.md --json-out out/audit.json
```

Exit non-zero if broken workflows exist (useful in CI):

```bash
PYTHONPATH=src python -m gh_workflow_audit --org your-org --fail-on-broken
```


