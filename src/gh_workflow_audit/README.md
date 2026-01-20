# gh-actions-audit (module)

Audit GitHub Actions workflows across repos/branches and generate a self-contained HTML dashboard plus JSON/Markdown outputs.

## Setup

- **Python**: 3.10+
- **Token**: set `GITHUB_TOKEN` (classic PAT or fine-grained token with access to the repos + Actions metadata)

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp env.example .env
cp repos.example.json repos.json
```

## Configure (`repos.json`)

Edit `repos.json` (see `repos.example.json` for a representative template).

Key points:
- **Branches**: list branches/tags explicitly in `branches` (e.g. `["main", "v6.65.2"]`)
- **defaults.latest_by_input**: `true` groups deployments by parsed parameters (action/stack/account group/environment/ref) rather than raw titles
- **workflows**:
  - omit → scan all workflows (except ignored patterns)
  - map by workflow name → allow-list + per-workflow overrides (e.g. `run_name_expression`)

## Run

Generate outputs:

```bash
PYTHONPATH=src python -m gh_workflow_audit --repo-config repos.json \
  --json-out out/gh-actions-audit.json \
  --md-out out/gh-actions-audit.md \
  --html-out out/gh-actions-audit.html
```

## Auth (GitHub token)

The CLI uses your GitHub token via:
- **`.env` (recommended)**: `cp env.example .env` then set `GITHUB_TOKEN=...`
- **CLI flag**: `--token <TOKEN>` (overrides `GITHUB_TOKEN`)

If `--list-repos` shows fewer repos than expected, common causes:
- Your fine‑grained token is only granted access to selected repos
- Your org requires SSO and the token/user is not authorized for that org

List repos visible to your token (debug):

```bash
PYTHONPATH=src python -m gh_workflow_audit --list-repos --org <YOUR ORG> --include-archived --include-forks
```

## Status meanings

- **ok**: latest run completed with `success`
- **broken**: latest run completed with a non-success conclusion
- **no_runs**: workflow exists but has no runs on the selected branch
- **missing_workflow**: configured workflow name not found in the repo
- **unknown**: API error or latest run not completed yet


