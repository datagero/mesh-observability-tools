from __future__ import annotations

from typing import List

from .audit import Report


def render_table(report: Report) -> str:
    lines: List[str] = []
    lines.append(f"Generated: {report.generated_at}")
    s = report.summary
    lines.append(
        f"Repos scanned: {s.repos_scanned} | Workflows scanned: {s.workflows_scanned} | "
        f"Broken: {s.broken_workflows} | No runs: {s.no_runs_workflows}"
    )
    lines.append("")

    if not report.problems:
        lines.append("No problems found.")
        return "\n".join(lines) + "\n"

    lines.append("PROBLEMS")
    lines.append("--------")
    for p in sorted(report.problems, key=lambda x: (x.repo, x.workflow_name, x.status)):
        if not p.workflow_name:
            lines.append(f"- {p.repo}: {p.reason} ({p.status})")
            continue
        line = f"- {p.repo} :: {p.workflow_name} ({p.status}) - {p.reason}"
        if p.run_url:
            line += f" - {p.run_url}"
        lines.append(line)

    return "\n".join(lines) + "\n"


def render_markdown(report: Report) -> str:
    s = report.summary
    lines: List[str] = []
    lines.append("## GitHub Actions audit report (PoC)")
    lines.append("")
    lines.append(f"- Generated: **{report.generated_at}**")
    lines.append(f"- Repos scanned: **{s.repos_scanned}**")
    lines.append(f"- Workflows scanned: **{s.workflows_scanned}**")
    lines.append(f"- Broken workflows: **{s.broken_workflows}**")
    lines.append(f"- Workflows with no runs: **{s.no_runs_workflows}**")
    lines.append("")

    if not report.problems:
        lines.append("No problems found.")
        return "\n".join(lines) + "\n"

    lines.append("### Findings")
    lines.append("")
    lines.append("| Status | Repo | Workflow | Reason | Run |")
    lines.append("|---|---|---|---|---|")

    def rank(status: str) -> int:
        status = (status or "").strip().lower()
        if status == "broken":
            return 0
        if status == "no_runs":
            return 1
        return 2

    def esc(s: str) -> str:
        return (s or "").replace("|", "\\|")

    for p in sorted(report.problems, key=lambda x: (rank(x.status), x.repo, x.workflow_name)):
        wf = p.workflow_name or "(repo-level)"
        lines.append(f"| {esc(p.status)} | {esc(p.repo)} | {esc(wf)} | {esc(p.reason)} | {esc(p.run_url)} |")

    return "\n".join(lines) + "\n"


