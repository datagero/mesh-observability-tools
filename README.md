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

Create your repo selection file (recommended):

```bash
cp repos.example.json repos.json
# edit repos.json as a list of:
#   {"repo": "...", "branches": ["...","..."], "workflows": ["Workflow Name 1", {"name":"Workflow Name 2", "latest_by_input": true, "max_runs": 500}]}
```

Scan an org:

```bash
PYTHONPATH=src python -m gh_workflow_audit --org twlabs
# or, if GITHUB_ORG is set in .env:
PYTHONPATH=src python -m gh_workflow_audit
```

List all repos visible to your token (debug):

```bash
PYTHONPATH=src python -m gh_workflow_audit --list-repos --org twlabs
# include archived/forks too:
PYTHONPATH=src python -m gh_workflow_audit --list-repos --org twlabs --include-archived --include-forks
# filter to one repo name:
PYTHONPATH=src python -m gh_workflow_audit --list-repos --org BritishAirways-Ent --include-archived --include-forks --repo-filter olympus-comm-loy-ba-members
```

Scan specific repos:

```bash
PYTHONPATH=src python -m gh_workflow_audit --repo owner1/repo1 --repo owner2/repo2
```

Scan repo(s) from `repos.json` (no flags):

```bash
PYTHONPATH=src python -m gh_workflow_audit
```

Write report files:

```bash
PYTHONPATH=src python -m gh_workflow_audit --org your-org --md-out out/gh-actions-audit.md --json-out out/gh-actions-audit.json
```

Generate an HTML dashboard:

```bash
PYTHONPATH=src python -m gh_workflow_audit --html-out out/gh-actions-audit.html
```

Exit non-zero if broken workflows exist (useful in CI):

```bash
PYTHONPATH=src python -m gh_workflow_audit --org your-org --fail-on-broken
```


