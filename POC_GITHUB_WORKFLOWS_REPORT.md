## Proof of Concept: GitHub workflows + broken pipeline reporting

### Goal

Build a lightweight, repeatable way to scan GitHub repositories and surface **broken CI pipelines** (GitHub Actions workflows) so teams can prioritize fixes.

### Scope (PoC)

This PoC focuses on GitHub Actions data that can be fetched via the GitHub API:
- Enumerate repos in an org (or scan an explicit repo list)
- Enumerate workflows per repo
- For each workflow, fetch the **latest run** (optionally on the repo’s default branch)
- Classify workflow health:
  - **ok**: latest run completed with conclusion `success`
  - **broken**: latest run completed with a non-success conclusion (e.g. `failure`, `timed_out`, `cancelled`, `action_required`, etc.)
  - **no_runs**: workflow exists but no runs were found on the checked branch
  - **unknown**: API errors or latest run is still `queued` / `in_progress`

### Deliverable

CLI: `gh_workflow_audit` (Python module)
- Output formats: table (stdout), JSON, Markdown
- Supports:
  - `--org <org>`
  - `--repo owner/name` (repeatable)
  - `--include-forks`, `--include-archived`, `--max-repos`
  - `--default-branch-only` (default true)
  - `--fail-on-broken` for CI gating

### Why this approach works

- **Low friction**: No need to clone repos or parse YAML; uses Actions metadata directly.
- **Actionable**: Broken workflows include a run URL when available.
- **Extensible**: Can be expanded to add owners, teams, labels, SLAs, age-based severity, etc.

### Data model captured (PoC)

At a minimum the report includes:
- Repo: `owner/name`, default branch, URL, fork/archived flags
- Workflow: id, name, path, state
- Latest run: status, conclusion, timestamps, run URL

### Limitations (known)

- “Broken” is defined by the latest run’s conclusion; it does not model flaky tests vs infra issues.
- If Actions are disabled or permissions restrict access, workflows/runs may be missing and appear as `unknown`/`no_runs`.
- Large orgs may require rate-limit handling and concurrency controls (easy follow-up).

### Next steps (production)

- Add retry/backoff and explicit rate-limit handling (respect `X-RateLimit-*` headers)
- Add severity:
  - broken for >N days
  - broken on default branch but green on feature branches, etc.
- Add ownership:
  - map repos to CODEOWNERS / teams (GitHub API) for routing
- Store historical snapshots:
  - daily JSON snapshots in S3/GCS or a small DB
  - trend charts (MTTR, broken % over time)
- Add a GitHub comment / Slack notification mode
- Support GitHub Enterprise base URL


