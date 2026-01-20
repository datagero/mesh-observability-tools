from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from .audit import Auditor, Options
from .github_api import GitHubAPI
from .render import render_html, render_markdown, render_table


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="gh-actions-audit", description="Audit GitHub Actions workflows and broken runs.")
    p.add_argument("--org", default="", help="GitHub org to scan (required unless --repo is provided)")
    p.add_argument("--repo", action="append", default=[], help="Repo to scan in owner/name form (repeatable)")
    p.add_argument("--token", default="", help="GitHub token (or set GITHUB_TOKEN)")
    p.add_argument("--env-file", default=".env", help="Optional env file to load (default: .env)")
    p.add_argument(
        "--repo-config",
        default="repos.json",
        help='Optional JSON file listing repos and branches to audit (default: repos.json)',
    )
    p.add_argument("--base-url", default="https://api.github.com", help="GitHub API base URL (GitHub Enterprise)")
    p.add_argument("--include-forks", action="store_true", help="Include forked repos")
    p.add_argument("--include-archived", action="store_true", help="Include archived repos")
    p.add_argument("--max-repos", type=int, default=0, help="Max repos to scan (0 = no limit)")
    p.add_argument(
        "--list-repos",
        action="store_true",
        help="List all repos visible to the token for the org (simple output) and exit",
    )
    p.add_argument(
        "--repo-filter",
        default="",
        help="When used with --list-repos, only print repos whose name/full_name contains this string",
    )
    p.add_argument(
        "--default-branch-only",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Only check latest run on repo default branch (default: true)",
    )
    p.add_argument("--format", default="table", choices=["table", "json", "md"], help="Output format to stdout")
    p.add_argument("--json-out", default="", help="Write JSON output to path (optional)")
    p.add_argument("--md-out", default="", help="Write Markdown output to path (optional)")
    p.add_argument("--html-out", default="", help="Write HTML dashboard to path (optional)")
    p.add_argument("--fail-on-broken", action="store_true", help="Exit non-zero if any broken workflows are found")

    args = p.parse_args(argv)

    _load_env_file(args.env_file)

    token = args.token or os.getenv("GITHUB_TOKEN", "")
    if not token:
        print("missing GitHub token: set --token or GITHUB_TOKEN", file=sys.stderr)
        return 2

    org = (args.org or os.getenv("GITHUB_ORG", "")).strip()
    repos = list(args.repo or [])
    repo_branches: dict[str, list[str]] = {}
    repo_workflows: dict[str, list[dict]] = {}
    default_latest_by_input = False
    default_max_runs = 50
    ignore_workflow_name_regexes: list[str] = []
    repo_ignore_workflow_name_regexes: dict[str, list[str]] = {}
    if not repos:
        (
            repos,
            repo_branches,
            repo_workflows,
            default_latest_by_input,
            default_max_runs,
            ignore_workflow_name_regexes,
            repo_ignore_workflow_name_regexes,
        ) = _load_repo_config(args.repo_config)

    if (not org) and (not repos):
        print("missing --org (or provide one or more --repo)", file=sys.stderr)
        return 2

    gh = GitHubAPI(token=token, base_url=args.base_url)

    if args.list_repos:
        if not org:
            print("missing --org (or set GITHUB_ORG) for --list-repos", file=sys.stderr)
            return 2
        return _list_repos_and_exit(
            gh=gh,
            org=org,
            include_forks=args.include_forks,
            include_archived=args.include_archived,
            repo_filter=args.repo_filter,
        )

    auditor = Auditor(gh)

    opts = Options(
        org=org,
        repos=repos,
        repo_branches=repo_branches,
        repo_workflows=repo_workflows,
        default_latest_by_input=default_latest_by_input,
        default_max_runs=default_max_runs,
        ignore_workflow_name_regexes=ignore_workflow_name_regexes,
        repo_ignore_workflow_name_regexes=repo_ignore_workflow_name_regexes,
        include_forks=args.include_forks,
        include_archived=args.include_archived,
        max_repos=args.max_repos,
        default_branch_only=args.default_branch_only,
    )
    report = auditor.run(opts)

    if args.json_out:
        _write_text(args.json_out, json.dumps(report.to_dict(), indent=2, sort_keys=False) + "\n")
    if args.md_out:
        _write_text(args.md_out, render_markdown(report))
    if args.html_out:
        _write_text(args.html_out, render_html(report))

    if args.format == "json":
        print(json.dumps(report.to_dict(), indent=2, sort_keys=False))
    elif args.format == "md":
        print(render_markdown(report), end="")
    else:
        print(render_table(report), end="")

    if args.fail_on_broken and report.summary.broken_workflows > 0:
        return 3
    return 0


def _write_text(path: str, content: str) -> None:
    p = Path(path)
    if p.parent:
        p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")


def _load_env_file(path: str) -> None:
    p = Path(path)
    if not p.exists() or not p.is_file():
        return
    for raw_line in p.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        key = k.strip()
        val = v.strip().strip('"').strip("'")
        if not key:
            continue
        # Do not override already-set environment variables.
        os.environ.setdefault(key, val)


def _load_repo_config(
    path: str,
) -> tuple[
    list[str],
    dict[str, list[str]],
    dict[str, list[dict]],
    bool,
    int,
    list[str],
    dict[str, list[str]],
]:
    """
    Load repo targets from `repos.json`.

    Supported formats:

    - **Preferred format (object with defaults)**:
      {
        "defaults": {
          "latest_by_input": true,
          "max_runs": 500
        },
        "ignore_workflow_name_regexes": ["^_"],
        "repos": [
          {
            "repo": "owner/name",
            "branches": ["main", "v1.2.3"],
            "ignore_workflow_name_regexes": ["^internal-"],
            "workflows": {
              "Deploy Stack": {
                "latest_by_input": true,
                "max_runs": 500,
                "run_name_expression": "${{ ... }} ${{ inputs.stack }} to ${{ inputs.aws_account_group }}-${{ inputs.environment }} by @${{ github.actor }} release ${{ github.ref_name }}"
              }
            }
          }
        ]
      }

    - **Supported format (list)**:
      [
        {"repo": "owner/name", "branches": ["main", "develop"]},
        {"repo": "owner/name"}
      ]

    - **Backward compatible format (object)**:
      {
        "owner/name": ["main", "develop"],
        "owner/name": "main"
      }

    Notes:
    - `branches` is optional; if omitted/empty, branch selection falls back to the CLI flag `--default-branch-only`.
    - `workflows` may be omitted to scan all workflows (excluding ignored patterns).
    - If `workflows` is provided, it acts as an allow-list by workflow name.
    """
    p = Path(path)
    if not p.exists() or not p.is_file():
        return [], {}, {}, False, 50, [], {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        raise SystemExit(f"invalid repo config {path}: {e}")

    repos: list[str] = []
    branches: dict[str, list[str]] = {}
    workflows: dict[str, list[dict]] = {}
    default_latest_by_input = False
    default_max_runs = 50
    ignore_workflow_name_regexes: list[str] = []
    repo_ignore_workflow_name_regexes: dict[str, list[str]] = {}

    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, str):
                repo = item.strip()
                brs: list[str] = []
                wfs: list[dict] = []
                ign: list[str] = []
            elif isinstance(item, dict):
                repo = str(item.get("repo", "")).strip()
                brs = _parse_branches_value(item.get("branches", item.get("branch", "")))
                wfs = _parse_workflows_value(item.get("workflows", []))
                ign = _parse_regex_list(item.get("ignore_workflow_name_regexes", []))
            else:
                continue
            if not repo:
                continue
            repos.append(repo)
            if brs:
                branches[repo] = brs
            if wfs:
                workflows[repo] = wfs
            if ign:
                repo_ignore_workflow_name_regexes[repo] = ign
        return (
            repos,
            branches,
            workflows,
            default_latest_by_input,
            default_max_runs,
            ignore_workflow_name_regexes,
            repo_ignore_workflow_name_regexes,
        )

    if isinstance(raw, dict):
        # "New" schema: object with defaults + repos list
        if "repos" in raw and isinstance(raw.get("repos"), list):
            defaults = raw.get("defaults", {}) if isinstance(raw.get("defaults"), dict) else {}
            default_latest_by_input = bool(defaults.get("latest_by_input", False))
            try:
                default_max_runs = int(defaults.get("max_runs", 50) or 50)
            except Exception:
                default_max_runs = 50
            default_max_runs = max(1, min(default_max_runs, 20000))

            ignore_workflow_name_regexes = _parse_regex_list(raw.get("ignore_workflow_name_regexes", []))

            for item in raw.get("repos", []):
                if not isinstance(item, dict):
                    continue
                repo = str(item.get("repo", "")).strip()
                if not repo:
                    continue
                repos.append(repo)
                brs = _parse_branches_value(item.get("branches", item.get("branch", "")))
                if brs:
                    branches[repo] = brs
                wfs = _parse_workflows_value(item.get("workflows", []))
                if wfs:
                    workflows[repo] = wfs
                ign = _parse_regex_list(item.get("ignore_workflow_name_regexes", []))
                if ign:
                    repo_ignore_workflow_name_regexes[repo] = ign

            return (
                repos,
                branches,
                workflows,
                default_latest_by_input,
                default_max_runs,
                ignore_workflow_name_regexes,
                repo_ignore_workflow_name_regexes,
            )

        # Backward compatible schema: { "owner/repo": ["main", ...], ... }
        for k, v in raw.items():
            repo = str(k).strip()
            if not repo:
                continue
            brs = _parse_branches_value(v)
            repos.append(repo)
            if brs:
                branches[repo] = brs
        return (
            repos,
            branches,
            workflows,
            default_latest_by_input,
            default_max_runs,
            ignore_workflow_name_regexes,
            repo_ignore_workflow_name_regexes,
        )

    raise SystemExit(f"invalid repo config {path}: expected a JSON list or object")
    return (
        repos,
        branches,
        workflows,
        default_latest_by_input,
        default_max_runs,
        ignore_workflow_name_regexes,
        repo_ignore_workflow_name_regexes,
    )


def _parse_branches_value(v: object) -> list[str]:
    """
    Accept:
    - "main"
    - ["main", "develop"]
    - {"branches": [...]} / {"branch": "..."} (handled by caller)
    - null / "" => []
    """
    if v is None:
        return []
    if isinstance(v, str):
        s = v.strip()
        return [s] if s else []
    if isinstance(v, list):
        out: list[str] = []
        for item in v:
            s = str(item).strip()
            if s:
                out.append(s)
        return out
    if isinstance(v, dict):
        inner = v.get("branches", v.get("branch", ""))
        return _parse_branches_value(inner)
    s = str(v).strip()
    return [s] if s else []


def _parse_workflows_value(v: object) -> list[dict]:
    """
    Parse `workflows` from `repos.json`.

    Accepted forms:
    - null / "" => []
    - "Build" => [{"name": "Build"}]
    - ["Build", {"name": "Deploy", "latest_by_input": true, "max_runs": 500, "run_name_expression": "..."}]
    - {"Deploy": {"latest_by_input": true, "max_runs": 500, "run_name_expression": "..."}, "Build": {}}

    Returns a list of normalized workflow specs, each containing:
    - `name` (required)
    - optional `latest_by_input` (bool)
    - optional `max_runs` (int)
    - optional `run_name_expression` (string)
    """
    if v is None:
        return []
    if isinstance(v, str):
        s = v.strip()
        return [{"name": s}] if s else []
    if isinstance(v, dict):
        # Support { "Workflow Name": { ...spec... }, ... }
        out: list[dict] = []
        for k, vv in v.items():
            name = str(k).strip()
            if not name:
                continue
            if isinstance(vv, dict):
                spec = {"name": name, **vv}
            else:
                spec = {"name": name}
            out.append(_normalize_workflow_spec(spec))
        return out
    if isinstance(v, list):
        out: list[dict] = []
        for item in v:
            if isinstance(item, str):
                s = item.strip()
                if s:
                    out.append({"name": s})
                continue
            if isinstance(item, dict):
                name = str(item.get("name", "")).strip()
                if not name:
                    continue
                out.append(_normalize_workflow_spec(item))
                continue
            s = str(item).strip()
            if s:
                out.append({"name": s})
        return out
    s = str(v).strip()
    return [{"name": s}] if s else []


def _parse_regex_list(v: object) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        s = v.strip()
        return [s] if s else []
    if isinstance(v, list):
        out: list[str] = []
        for item in v:
            s = str(item).strip()
            if s:
                out.append(s)
        return out
    s = str(v).strip()
    return [s] if s else []


def _normalize_workflow_spec(item: Any) -> dict:
    if not isinstance(item, dict):
        return {}
    name = str(item.get("name", "")).strip()
    if not name:
        return {}

    spec: dict[str, Any] = {"name": name}

    if "latest_by_input" in item:
        spec["latest_by_input"] = bool(item.get("latest_by_input"))
    if "runs_per_branch" in item:
        try:
            # Backward compat: accept runs_per_branch as alias.
            spec["max_runs"] = int(item.get("runs_per_branch") or 0)
        except Exception:
            pass
    if "max_runs" in item:
        try:
            spec["max_runs"] = int(item.get("max_runs") or 0)
        except Exception:
            pass
    if "run_name_expression" in item:
        spec["run_name_expression"] = str(item.get("run_name_expression") or "").strip()

    return spec


def _list_repos_and_exit(
    gh: GitHubAPI, org: str, include_forks: bool, include_archived: bool, repo_filter: str
) -> int:
    raw = gh.list_org_repos_raw(org, max_repos=0)
    filtered = []
    filtered_out = 0
    name_filtered_out = 0
    rf = (repo_filter or "").strip().lower()
    for r in raw:
        if (not include_forks) and r.fork:
            filtered_out += 1
            continue
        if (not include_archived) and r.archived:
            filtered_out += 1
            continue
        if rf and (rf not in (r.full_name or "").lower()) and (rf not in (r.name or "").lower()):
            name_filtered_out += 1
            continue
        filtered.append(r)

    for r in filtered:
        flags = []
        vis = (r.visibility or "").strip().lower()
        if vis:
            flags.append(vis)
        elif r.private:
            flags.append("private")
        if r.archived:
            flags.append("archived")
        if r.fork:
            flags.append("fork")
        suffix = f" ({', '.join(flags)})" if flags else ""
        print(f"{r.full_name}{suffix}")

    print("", file=sys.stderr)
    print(
        f"repos_returned_by_api={len(raw)} repos_listed={len(filtered)} "
        f"filtered_out={filtered_out} name_filtered_out={name_filtered_out}",
        file=sys.stderr,
    )
    if len(raw) <= 5:
        print(
            "If you expected more repos, likely causes: fine-grained token only granted access to selected repos, "
            "SSO not authorized for the org, or your GitHub user/token lacks access to private org repos.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
