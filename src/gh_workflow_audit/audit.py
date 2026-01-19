from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import Dict, List, Optional, Sequence, Tuple

from .github_api import GitHubAPI, Repo, WorkflowRun


@dataclass(frozen=True)
class Options:
    org: str = ""
    repos: Sequence[str] = ()
    include_forks: bool = False
    include_archived: bool = False
    max_repos: int = 0
    default_branch_only: bool = True


@dataclass
class Summary:
    repos_scanned: int = 0
    workflows_scanned: int = 0
    broken_workflows: int = 0
    no_runs_workflows: int = 0


@dataclass
class WorkflowReport:
    id: int
    name: str
    path: str
    state: str
    latest_run: Optional[Dict] = None
    status: str = "unknown"  # ok|broken|no_runs|unknown
    reason: str = ""
    checked_branch: str = ""


@dataclass
class RepoReport:
    owner: str
    name: str
    full_name: str
    html_url: str
    default_branch: str
    archived: bool
    fork: bool
    workflows: List[WorkflowReport]


@dataclass
class ProblemItem:
    repo: str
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
    repos: List[RepoReport]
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

        repos = self._resolve_repos(opts)
        summary = Summary()
        repo_reports: List[RepoReport] = []
        problems: List[ProblemItem] = []

        for repo in repos:
            try:
                workflows = self._gh.list_workflows(repo.owner_login, repo.name)
            except Exception as e:  # noqa: BLE001
                problems.append(
                    ProblemItem(repo=repo.full_name, status="unknown", reason=f"failed to list workflows: {e}")
                )
                continue

            rr = RepoReport(
                owner=repo.owner_login,
                name=repo.name,
                full_name=repo.full_name,
                html_url=repo.html_url,
                default_branch=repo.default_branch,
                archived=repo.archived,
                fork=repo.fork,
                workflows=[],
            )

            for wf in workflows:
                summary.workflows_scanned += 1
                checked_branch = repo.default_branch if opts.default_branch_only else ""
                try:
                    runs = self._gh.list_workflow_runs(repo.owner_login, repo.name, wf.id, checked_branch, per_page=1)
                except Exception as e:  # noqa: BLE001
                    rr.workflows.append(
                        WorkflowReport(
                            id=wf.id,
                            name=wf.name,
                            path=wf.path,
                            state=wf.state,
                            status="unknown",
                            reason=f"failed to list runs: {e}",
                            checked_branch=checked_branch,
                        )
                    )
                    problems.append(
                        ProblemItem(
                            repo=repo.full_name,
                            workflow_name=wf.name,
                            workflow_path=wf.path,
                            status="unknown",
                            reason=f"failed to list runs: {e}",
                        )
                    )
                    continue

                wr = WorkflowReport(
                    id=wf.id, name=wf.name, path=wf.path, state=wf.state, checked_branch=checked_branch
                )

                if not runs:
                    wr.status = "no_runs"
                    wr.reason = (
                        "no workflow runs found (new workflow, disabled Actions, or no triggers on the checked branch)"
                    )
                    summary.no_runs_workflows += 1
                    rr.workflows.append(wr)
                    problems.append(
                        ProblemItem(
                            repo=repo.full_name,
                            workflow_name=wf.name,
                            workflow_path=wf.path,
                            status=wr.status,
                            reason=wr.reason,
                        )
                    )
                    continue

                latest = runs[0]
                status, reason = classify_latest_run(latest)
                wr.status = status
                wr.reason = reason
                wr.latest_run = _workflow_run_to_dict(latest)
                rr.workflows.append(wr)

                if status == "broken":
                    summary.broken_workflows += 1
                    problems.append(
                        ProblemItem(
                            repo=repo.full_name,
                            workflow_name=wf.name,
                            workflow_path=wf.path,
                            status=status,
                            reason=reason,
                            run_url=latest.html_url,
                        )
                    )

            summary.repos_scanned += 1
            repo_reports.append(rr)

        return Report(
            generated_at=datetime.now(timezone.utc).isoformat(),
            options=asdict(opts),
            summary=summary,
            repos=repo_reports,
            problems=problems,
        )

    def _resolve_repos(self, opts: Options) -> List[Repo]:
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
                    return out[: opts.max_repos]
            return out

        return self._gh.list_org_repos(opts.org, opts.include_forks, opts.include_archived, opts.max_repos)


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


