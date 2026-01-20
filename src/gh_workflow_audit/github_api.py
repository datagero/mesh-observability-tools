from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Tuple

import requests


DEFAULT_BASE_URL = "https://api.github.com"


@dataclass(frozen=True)
class Repo:
    full_name: str
    name: str
    owner_login: str
    archived: bool
    fork: bool
    default_branch: str
    private: bool
    visibility: str  # public|private|internal (may be empty if not returned)
    html_url: str


@dataclass(frozen=True)
class Workflow:
    id: int
    name: str
    path: str
    state: str


@dataclass(frozen=True)
class WorkflowRun:
    id: int
    html_url: str
    display_title: str
    status: str
    conclusion: Optional[str]
    event: str
    head_branch: str
    created_at: datetime
    updated_at: datetime


class GitHubAPI:
    def __init__(self, token: str, base_url: str = DEFAULT_BASE_URL, timeout_s: float = 30.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout_s = timeout_s
        self._session = requests.Session()
        self._session.headers.update(
            {
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "Authorization": f"Bearer {token}",
            }
        )

    def list_org_repos_raw(self, org: str, max_repos: int = 0) -> List[Repo]:
        url = f"{self._base_url}/orgs/{org}/repos"
        params = {"per_page": 100, "type": "all", "sort": "full_name", "direction": "asc"}

        out: List[Repo] = []
        for page_items, _next_url in self._get_paged(url, params=params):
            for raw in page_items:
                r = _parse_repo(raw)
                out.append(r)
                if max_repos > 0 and len(out) >= max_repos:
                    return out[:max_repos]
        return out

    def get_repo(self, owner: str, name: str) -> Repo:
        url = f"{self._base_url}/repos/{owner}/{name}"
        raw = self._get_json(url)
        return _parse_repo(raw)

    def list_workflows(self, owner: str, repo: str) -> List[Workflow]:
        url = f"{self._base_url}/repos/{owner}/{repo}/actions/workflows"
        raw = self._get_json(url, params={"per_page": 100})
        return [_parse_workflow(w) for w in raw.get("workflows", [])]

    def list_workflow_runs(
        self,
        owner: str,
        repo: str,
        workflow_id: int,
        branch: str | None,
        per_page: int = 1,
        page: int = 1,
    ) -> List[WorkflowRun]:
        per_page = max(1, min(per_page, 100))
        page = max(1, int(page))
        url = f"{self._base_url}/repos/{owner}/{repo}/actions/workflows/{workflow_id}/runs"
        params: Dict[str, Any] = {"per_page": per_page, "page": page}
        if branch:
            params["branch"] = branch
        raw = self._get_json(url, params=params)
        return [_parse_workflow_run(r) for r in raw.get("workflow_runs", [])]

    def _get_json(self, url: str, params: Optional[Dict[str, Any]] = None) -> Any:
        resp = self._session.get(url, params=params, timeout=self._timeout_s)
        if resp.status_code < 200 or resp.status_code >= 300:
            raise RuntimeError(f"github api {url} -> {resp.status_code}: {resp.text.strip()}")
        return resp.json()

    def _get_paged(
        self, url: str, params: Optional[Dict[str, Any]] = None
    ) -> Iterable[Tuple[List[Any], Optional[str]]]:
        next_url: Optional[str] = url
        next_params = dict(params or {})
        while next_url:
            resp = self._session.get(next_url, params=next_params, timeout=self._timeout_s)
            if resp.status_code < 200 or resp.status_code >= 300:
                raise RuntimeError(f"github api {next_url} -> {resp.status_code}: {resp.text.strip()}")
            data = resp.json()
            if not isinstance(data, list):
                raise RuntimeError(f"expected list response from {next_url}, got {type(data).__name__}")
            link = resp.headers.get("Link", "")
            next_url = _parse_next_link(link)
            next_params = {}  # next_url is already fully formed
            yield data, next_url


def _parse_next_link(link_header: str) -> Optional[str]:
    # Example:
    # <https://api.github.com/organizations/1/repos?per_page=100&page=2>; rel="next",
    # <https://api.github.com/organizations/1/repos?per_page=100&page=3>; rel="last"
    for part in link_header.split(","):
        p = part.strip()
        if 'rel="next"' not in p:
            continue
        start = p.find("<")
        end = p.find(">")
        if start >= 0 and end > start:
            return p[start + 1 : end]
    return None


def _parse_repo(raw: Dict[str, Any]) -> Repo:
    return Repo(
        full_name=raw.get("full_name", ""),
        name=raw.get("name", ""),
        owner_login=(raw.get("owner") or {}).get("login", ""),
        archived=bool(raw.get("archived", False)),
        fork=bool(raw.get("fork", False)),
        default_branch=raw.get("default_branch", ""),
        private=bool(raw.get("private", False)),
        visibility=str(raw.get("visibility", "")),
        html_url=raw.get("html_url", ""),
    )


def _parse_workflow(raw: Dict[str, Any]) -> Workflow:
    return Workflow(
        id=int(raw.get("id", 0)),
        name=raw.get("name", ""),
        path=raw.get("path", ""),
        state=raw.get("state", ""),
    )


def _parse_workflow_run(raw: Dict[str, Any]) -> WorkflowRun:
    return WorkflowRun(
        id=int(raw.get("id", 0)),
        html_url=raw.get("html_url", ""),
        display_title=str(raw.get("display_title", "")),
        status=str(raw.get("status", "")),
        conclusion=raw.get("conclusion", None),
        event=str(raw.get("event", "")),
        head_branch=str(raw.get("head_branch", "")),
        created_at=_parse_dt(str(raw.get("created_at", ""))),
        updated_at=_parse_dt(str(raw.get("updated_at", ""))),
    )


def _parse_dt(s: str) -> datetime:
    # GitHub returns RFC3339 timestamps (e.g. 2025-01-01T12:34:56Z)
    s = (s or "").strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    return datetime.fromisoformat(s)


