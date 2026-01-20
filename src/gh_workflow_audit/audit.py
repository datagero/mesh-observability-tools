from __future__ import annotations

import re
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import Dict, List, Optional, Sequence, Tuple

from .github_api import GitHubAPI, Repo, WorkflowRun


@dataclass(frozen=True)
class Options:
    org: str = ""
    repos: Sequence[str] = ()
    repo_branches: Optional[Dict[str, List[str]]] = None  # full_name -> branches override
    repo_workflows: Optional[Dict[str, List[Dict]]] = None  # full_name -> workflow specs
    default_latest_by_input: bool = False
    default_max_runs: int = 50
    ignore_workflow_name_regexes: List[str] = ()
    repo_ignore_workflow_name_regexes: Optional[Dict[str, List[str]]] = None  # full_name -> ignore regexes
    include_forks: bool = False
    include_archived: bool = False
    max_repos: int = 0
    default_branch_only: bool = True


@dataclass
class Summary:
    repos_returned: int = 0
    repos_filtered_out: int = 0
    repo_branch_targets: int = 0
    repos_scanned: int = 0
    workflows_scanned: int = 0
    workflows_configured: int = 0
    broken_workflows: int = 0
    no_runs_workflows: int = 0


@dataclass
class WorkflowReport:
    id: int
    name: str
    path: str
    state: str
    latest_run: Optional[Dict] = None
    latest_by_input: Optional[List[Dict]] = None  # [{key,status,reason,latest_run}]
    status: str = "unknown"  # ok|broken|no_runs|missing_workflow|unknown
    reason: str = ""
    checked_branch: str = ""
    branch_filter_applied: bool = True


@dataclass
class TargetReport:
    owner: str
    name: str
    full_name: str
    html_url: str
    default_branch: str
    archived: bool
    fork: bool
    visibility: str
    branch: str  # single branch, or "*" for any-branch scan
    workflows: List[WorkflowReport]


@dataclass
class ProblemItem:
    repo: str
    branch: str = ""
    group: str = ""  # input/display_title key (when using latest_by_input)
    workflow_name: str = ""
    workflow_path: str = ""
    status: str = ""
    reason: str = ""
    run_url: str = ""


@dataclass
class Report:
    generated_at: str
    options: Dict
    summary: Summary
    targets: List[TargetReport]
    problems: List[ProblemItem]

    def to_dict(self) -> Dict:
        d = asdict(self)
        # Ensure Summary stays a dict as well.
        d["summary"] = asdict(self.summary)
        return d


class Auditor:
    def __init__(self, gh: GitHubAPI) -> None:
        self._gh = gh

    def run(self, opts: Options) -> Report:
        if (not opts.org.strip()) and (not opts.repos):
            raise ValueError("either org or repos must be provided")

        repo_branches = opts.repo_branches or {}
        repo_workflows = opts.repo_workflows or {}
        repo_ignore = opts.repo_ignore_workflow_name_regexes or {}

        repos, resolve_stats = self._resolve_repos(opts)
        summary = Summary(
            repos_returned=resolve_stats.get("repos_returned", 0),
            repos_filtered_out=resolve_stats.get("repos_filtered_out", 0),
        )
        targets: List[TargetReport] = []
        problems: List[ProblemItem] = []

        for repo in repos:
            branches = _branches_for_repo(repo=repo, opts=opts, repo_branches=repo_branches)
            summary.repo_branch_targets += len(branches)

            for branch in branches:
                branch_filter_applied = branch != "*"
                branch_param = branch if branch_filter_applied else ""

                try:
                    workflows = self._gh.list_workflows(repo.owner_login, repo.name)
                except Exception as e:  # noqa: BLE001
                    problems.append(
                        ProblemItem(
                            repo=repo.full_name,
                            branch=branch,
                            status="unknown",
                            reason=f"failed to list workflows: {e}",
                        )
                    )
                    continue

                workflows_filter = repo_workflows.get(repo.full_name) or []
                # Apply ignore patterns only when scanning all workflows (not when an explicit allow-list is provided).
                if not workflows_filter:
                    ignore_patterns = list(opts.ignore_workflow_name_regexes or [])
                    ignore_patterns.extend(repo_ignore.get(repo.full_name) or [])
                    workflows = _filter_ignored_workflows(workflows, ignore_patterns)

                wf_specs: List[Tuple] = []
                missing_specs: List[Dict] = []
                if workflows_filter:
                    # Filter & keep per-workflow configuration.
                    api_map = {_norm_workflow_name(w.name): w for w in workflows}
                    for spec in workflows_filter:
                        name = str(spec.get("name", "")).strip()
                        if not name:
                            continue
                        summary.workflows_configured += 1
                        w = api_map.get(_norm_workflow_name(name))
                        if w is None:
                            missing_specs.append({"name": name})
                        else:
                            wf_specs.append((w, spec))
                else:
                    wf_specs = [(w, {}) for w in workflows]
                    missing_specs = []

                tr = TargetReport(
                    owner=repo.owner_login,
                    name=repo.name,
                    full_name=repo.full_name,
                    html_url=repo.html_url,
                    default_branch=repo.default_branch,
                    archived=repo.archived,
                    fork=repo.fork,
                    visibility=repo.visibility,
                    branch=branch,
                    workflows=[],
                )

                # Add synthetic entries for configured workflows that don't exist in the repo.
                for ms in missing_specs:
                    missing_name = str(ms.get("name", "")).strip() or "unknown"
                    tr.workflows.append(
                        WorkflowReport(
                            id=0,
                            name=missing_name,
                            path="",
                            state="",
                            status="missing_workflow",
                            reason="configured workflow name not found in this repo",
                            checked_branch=branch,
                            branch_filter_applied=branch_filter_applied,
                        )
                    )
                    problems.append(
                        ProblemItem(
                            repo=repo.full_name,
                            branch=branch,
                            workflow_name=missing_name,
                            workflow_path="",
                            status="missing_workflow",
                            reason="configured workflow name not found in this repo",
                        )
                    )

                for wf, spec in wf_specs:
                    summary.workflows_scanned += 1
                    latest_by_input = bool(spec.get("latest_by_input", opts.default_latest_by_input))
                    max_runs = int(spec.get("max_runs", spec.get("runs_per_branch", opts.default_max_runs)) or 50)
                    max_runs = max(1, min(max_runs, 20000))
                    run_name_expression = str(spec.get("run_name_expression", "") or "").strip()
                    try:
                        runs = self._gh.list_workflow_runs(
                            repo.owner_login,
                            repo.name,
                            wf.id,
                            branch_param if branch_filter_applied else None,
                            per_page=1,
                        )
                    except Exception as e:  # noqa: BLE001
                        tr.workflows.append(
                            WorkflowReport(
                                id=wf.id,
                                name=wf.name,
                                path=wf.path,
                                state=wf.state,
                                status="unknown",
                                reason=f"failed to list runs: {e}",
                                checked_branch=branch,
                                branch_filter_applied=branch_filter_applied,
                            )
                        )
                        problems.append(
                            ProblemItem(
                                repo=repo.full_name,
                                branch=branch,
                                workflow_name=wf.name,
                                workflow_path=wf.path,
                                status="unknown",
                                reason=f"failed to list runs: {e}",
                            )
                        )
                        continue

                    wr = WorkflowReport(
                        id=wf.id,
                        name=wf.name,
                        path=wf.path,
                        state=wf.state,
                        checked_branch=branch,
                        branch_filter_applied=branch_filter_applied,
                    )

                    if not runs:
                        wr.status = "no_runs"
                        if branch_filter_applied:
                            wr.reason = f"hasn't run this workflow on selected branch '{branch}'"
                        else:
                            wr.reason = "hasn't run this workflow on any branch"
                        summary.no_runs_workflows += 1
                        tr.workflows.append(wr)
                        problems.append(
                            ProblemItem(
                                repo=repo.full_name,
                                branch=branch,
                                workflow_name=wf.name,
                                workflow_path=wf.path,
                                status=wr.status,
                                reason=wr.reason,
                            )
                        )
                        continue

                    if latest_by_input:
                        all_runs = _fetch_runs_for_titles(
                            gh=self._gh,
                            owner=repo.owner_login,
                            repo=repo.name,
                            workflow_id=wf.id,
                            branch=(branch_param if branch_filter_applied else None),
                            max_runs=max_runs,
                        )
                        grouped = _latest_by_group_key(all_runs, run_name_expression=run_name_expression)
                        wr.latest_by_input = []
                        any_broken = False
                        for key, latest, parsed in grouped:
                            st, rsn = classify_latest_run(latest)
                            wr.latest_by_input.append(
                                {
                                    "key": key,
                                    "parsed": parsed,
                                    "status": st,
                                    "reason": rsn,
                                    "latest_run": _workflow_run_to_dict(latest),
                                }
                            )
                            if st == "broken":
                                any_broken = True
                                summary.broken_workflows += 1
                                problems.append(
                                    ProblemItem(
                                        repo=repo.full_name,
                                        branch=branch,
                                        group=key,
                                        workflow_name=wf.name,
                                        workflow_path=wf.path,
                                        status=st,
                                        reason=rsn,
                                        run_url=latest.html_url,
                                    )
                                )
                        wr.status = "broken" if any_broken else "ok"
                        wr.reason = (
                            f"latest per input/title (grouped), scanned_runs={min(len(all_runs), max_runs)}"
                            + (" (parsed)" if run_name_expression else "")
                        )
                        tr.workflows.append(wr)
                    else:
                        latest = runs[0]
                        status, reason = classify_latest_run(latest)
                        wr.status = status
                        wr.reason = reason
                        wr.latest_run = _workflow_run_to_dict(latest)
                        tr.workflows.append(wr)

                        if status == "broken":
                            summary.broken_workflows += 1
                            problems.append(
                                ProblemItem(
                                    repo=repo.full_name,
                                    branch=branch,
                                    workflow_name=wf.name,
                                    workflow_path=wf.path,
                                    status=status,
                                    reason=reason,
                                    run_url=latest.html_url,
                                )
                            )

                targets.append(tr)

            summary.repos_scanned += 1

        return Report(
            generated_at=datetime.now(timezone.utc).isoformat(),
            options=asdict(opts),
            summary=summary,
            targets=targets,
            problems=problems,
        )

    def _resolve_repos(self, opts: Options) -> Tuple[List[Repo], Dict[str, int]]:
        if opts.repos:
            out: List[Repo] = []
            for full in opts.repos:
                owner, name = _split_owner_repo(full)
                repo = self._gh.get_repo(owner, name)
                if (not opts.include_forks) and repo.fork:
                    continue
                if (not opts.include_archived) and repo.archived:
                    continue
                out.append(repo)
                if opts.max_repos > 0 and len(out) >= opts.max_repos:
                    return out[: opts.max_repos], {"repos_returned": len(opts.repos), "repos_filtered_out": 0}
            return out, {"repos_returned": len(opts.repos), "repos_filtered_out": 0}

        raw = self._gh.list_org_repos_raw(opts.org, max_repos=0)
        filtered: List[Repo] = []
        filtered_out = 0
        for r in raw:
            if (not opts.include_forks) and r.fork:
                filtered_out += 1
                continue
            if (not opts.include_archived) and r.archived:
                filtered_out += 1
                continue
            filtered.append(r)
            if opts.max_repos > 0 and len(filtered) >= opts.max_repos:
                return filtered[: opts.max_repos], {"repos_returned": len(raw), "repos_filtered_out": filtered_out}
        return filtered, {"repos_returned": len(raw), "repos_filtered_out": filtered_out}


def classify_latest_run(r: WorkflowRun) -> Tuple[str, str]:
    # Treat any non-success completion as broken; in-flight is unknown.
    if (r.status or "").strip().lower() != "completed":
        s = (r.status or "").strip().lower()
        return "unknown", f"latest run is {s} (not completed yet)"
    conclusion = (r.conclusion or "").strip().lower()
    if conclusion == "success":
        return "ok", ""
    if conclusion == "":
        return "unknown", "completed without a conclusion (unexpected)"
    return "broken", f"latest run conclusion={conclusion}"


def _workflow_run_to_dict(r: WorkflowRun) -> Dict:
    return {
        "id": r.id,
        "html_url": r.html_url,
        "display_title": r.display_title,
        "status": r.status,
        "conclusion": r.conclusion,
        "event": r.event,
        "head_branch": r.head_branch,
        "created_at": r.created_at.isoformat(),
        "updated_at": r.updated_at.isoformat(),
    }


def _split_owner_repo(full: str) -> Tuple[str, str]:
    full = (full or "").strip()
    if "/" not in full:
        raise ValueError(f'invalid repo "{full}" (expected owner/name)')
    owner, name = full.split("/", 1)
    owner = owner.strip()
    name = name.strip()
    if not owner or not name:
        raise ValueError(f'invalid repo "{full}" (expected owner/name)')
    return owner, name


def _norm_workflow_name(name: str) -> str:
    return " ".join((name or "").strip().split()).lower()


def _filter_ignored_workflows(workflows: List, ignore_patterns: List[str]) -> List:
    if not ignore_patterns:
        return workflows
    compiled: List[re.Pattern] = []
    for pat in ignore_patterns:
        try:
            compiled.append(re.compile(str(pat)))
        except re.error:
            continue
    if not compiled:
        return workflows
    out = []
    for w in workflows:
        n = w.name or ""
        if any(p.search(n) for p in compiled):
            continue
        out.append(w)
    return out


def _latest_by_group_key(
    runs: List[WorkflowRun], run_name_expression: str = ""
) -> List[Tuple[str, WorkflowRun, Dict[str, str]]]:
    """
    Group runs by a derived key (prefer parsed action/stack/env/ref from display_title) and return latest per key.
    """
    best: Dict[str, Tuple[WorkflowRun, Dict[str, str]]] = {}
    rx = _compile_run_name_expression(run_name_expression) if run_name_expression else None
    for r in runs:
        parsed = _parse_display_title(r.display_title or "", rx=rx)
        key = _group_key(parsed)
        if not key:
            key = (r.display_title or "").strip()
        if not key:
            key = f"{(r.event or '').strip()}:{(r.head_branch or '').strip()}"
        prev = best.get(key)
        if prev is None or r.created_at > prev[0].created_at:
            best[key] = (r, parsed)
    items = [(k, v[0], v[1]) for k, v in best.items()]
    items.sort(key=lambda kv: kv[1].created_at, reverse=True)
    return items


def _compile_run_name_expression(expr: str) -> Optional[re.Pattern]:
    expr = (expr or "").strip()
    if not expr:
        return None

    # Convert a GitHub Actions `run-name:` expression-ish string to a best-effort regex.
    # Strategy: keep literal text, and replace `${{ ... }}` blocks with named capture groups
    # when we recognize the variable.
    parts: List[str] = []
    i = 0
    first_unknown = True
    while i < len(expr):
        start = expr.find("${{", i)
        if start < 0:
            lit = expr[i:]
            parts.append(_regex_escape_literal(lit))
            break
        lit = expr[i:start]
        parts.append(_regex_escape_literal(lit))
        end = expr.find("}}", start)
        if end < 0:
            # malformed; treat the rest as literal
            parts.append(_regex_escape_literal(expr[start:]))
            break
        inner = expr[start + 3 : end].strip()
        group = None
        if "inputs.stack" in inner or "inputs.cdk_stack" in inner:
            group = "stack"
        elif "inputs.environment" in inner:
            group = "environment"
        elif "inputs.aws_account_group" in inner:
            group = "aws_account_group"
        elif "github.actor" in inner:
            group = "actor"
        elif "github.ref_name" in inner:
            group = "ref"
        else:
            if first_unknown:
                group = "action"
                first_unknown = False
        if group:
            parts.append(fr"(?P<{group}>.+?)")
        else:
            parts.append(r".+?")
        i = end + 2

    pattern = r"^\s*" + "".join(parts) + r"\s*$"
    try:
        return re.compile(pattern)
    except re.error:
        return None


def _regex_escape_literal(s: str) -> str:
    # Escape, but treat whitespace as flexible.
    esc = re.escape(s)
    esc = re.sub(r"(\\\s)+", r"\\s+", esc)
    return esc


def _parse_display_title(title: str, rx: Optional[re.Pattern]) -> Dict[str, str]:
    title = (title or "").strip()
    out: Dict[str, str] = {"action": "", "stack": "", "aws_account_group": "", "environment": "", "ref": "", "actor": ""}

    if rx is not None and title:
        m = rx.match(title)
        if m:
            for k, v in (m.groupdict() or {}).items():
                out[k] = (v or "").strip()

    if title and not (out["action"] or out["stack"] or out["environment"] or out["ref"]):
        # Fallback heuristic: "<action> <stack> to <env> by @<actor> release <ref>"
        m = re.match(
            r"^(?P<action>.+?)\s+(?P<stack>.+?)\s+to\s+(?P<environment>.+?)\s+by\s+@?(?P<actor>.+?)\s+release\s+(?P<ref>.+?)$",
            title,
            flags=re.IGNORECASE,
        )
        if m:
            for k, v in (m.groupdict() or {}).items():
                if k in out:
                    out[k] = (v or "").strip()

    # If environment is combined like "group-env", split on last '-'.
    # Also support the case where aws_account_group is already present and environment is like "olympus-oprn-dev":
    #   aws_account_group="ba", environment="olympus-oprn-dev" => aws_account_group="ba-olympus-oprn", environment="dev"
    if out["environment"] and "-" in out["environment"]:
        grp, env = _split_last_hyphen(out["environment"])
        if grp and env:
            if out["aws_account_group"]:
                out["aws_account_group"] = f'{out["aws_account_group"]}-{grp}'.strip("-").strip()
            else:
                out["aws_account_group"] = grp
            out["environment"] = env

    # Normalize whitespace
    for k in list(out.keys()):
        out[k] = " ".join((out[k] or "").split())
    return out


def _split_last_hyphen(s: str) -> Tuple[str, str]:
    s = (s or "").strip()
    if "-" not in s:
        return "", ""
    a, b = s.rsplit("-", 1)
    return a.strip(), b.strip()


def _group_key(parsed: Dict[str, str]) -> str:
    if not parsed:
        return ""
    action = parsed.get("action", "")
    stack = parsed.get("stack", "")
    ag = parsed.get("aws_account_group", "")
    env = parsed.get("environment", "")
    ref = parsed.get("ref", "")
    key = "|".join([action, stack, ag, env, ref]).strip("|").strip()
    return key


def _fetch_runs_for_titles(
    gh: GitHubAPI,
    owner: str,
    repo: str,
    workflow_id: int,
    branch: Optional[str],
    max_runs: int,
) -> List[WorkflowRun]:
    """
    Fetch up to max_runs workflow runs (paged) so we can discover all unique display_title values
    in the scanned history, and then pick the latest run per title.
    """
    per_page = 100
    out: List[WorkflowRun] = []
    page = 1
    while len(out) < max_runs:
        batch = gh.list_workflow_runs(owner, repo, workflow_id, branch=branch, per_page=per_page, page=page)
        if not batch:
            break
        out.extend(batch)
        if len(batch) < per_page:
            break
        page += 1
        if page > 50:  # safety cap
            break
    return out[:max_runs]


def _branches_for_repo(repo: Repo, opts: Options, repo_branches: Dict[str, List[str]]) -> List[str]:
    override = repo_branches.get(repo.full_name) or []
    override = [b.strip() for b in override if (b or "").strip()]
    if override:
        return override
    if opts.default_branch_only:
        return [repo.default_branch]
    return ["*"]


