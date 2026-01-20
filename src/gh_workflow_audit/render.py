from __future__ import annotations

import html
from typing import List

from .audit import Report


def render_table(report: Report) -> str:
    lines: List[str] = []
    lines.append(f"Generated: {report.generated_at}")
    s = report.summary
    lines.append(
        f"Repos scanned: {s.repos_scanned} | Repo-branch targets: {s.repo_branch_targets} | "
        f"Workflows scanned: {s.workflows_scanned} | Broken: {s.broken_workflows} | No runs: {s.no_runs_workflows}"
    )
    lines.append("")

    if not report.problems:
        lines.append("No problems found.")
        return "\n".join(lines) + "\n"

    lines.append("PROBLEMS")
    lines.append("--------")
    for p in sorted(report.problems, key=lambda x: (x.repo, x.branch, x.workflow_name, x.status)):
        if not p.workflow_name:
            lines.append(f"- {p.repo}@{p.branch}: {p.reason} ({p.status})")
            continue
        line = f"- {p.repo}@{p.branch} :: {p.workflow_name} ({p.status}) - {p.reason}"
        if p.run_url:
            line += f" - {p.run_url}"
        lines.append(line)

    return "\n".join(lines) + "\n"


def render_markdown(report: Report) -> str:
    s = report.summary
    lines: List[str] = []
    lines.append("## gh-actions-audit report (PoC)")
    lines.append("")
    lines.append(f"- Generated: **{report.generated_at}**")
    lines.append(f"- Repos scanned: **{s.repos_scanned}**")
    lines.append(f"- Repo-branch targets: **{s.repo_branch_targets}**")
    lines.append(f"- Workflows scanned: **{s.workflows_scanned}**")
    lines.append(f"- Broken workflows: **{s.broken_workflows}**")
    lines.append(f"- Workflows with no runs: **{s.no_runs_workflows}**")
    lines.append("")

    if not report.problems:
        lines.append("No problems found.")
        return "\n".join(lines) + "\n"

    lines.append("### Findings")
    lines.append("")
    lines.append("| Status | Repo@Branch | Workflow | Reason | Run |")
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

    for p in sorted(report.problems, key=lambda x: (rank(x.status), x.repo, x.branch, x.workflow_name)):
        wf = p.workflow_name or "(repo-level)"
        lines.append(
            f"| {esc(p.status)} | {esc(p.repo)}@{esc(p.branch)} | {esc(wf)} | {esc(p.reason)} | {esc(p.run_url)} |"
        )

    return "\n".join(lines) + "\n"


def render_html(report: Report) -> str:
    """
    Self-contained HTML dashboard.
    """
    # Aggregate counts.
    status_counts = {"ok": 0, "broken": 0, "no_runs": 0, "missing_workflow": 0, "unknown": 0}
    for t in report.targets:
        for wf in t.workflows:
            if wf.latest_by_input:
                for it in wf.latest_by_input:
                    status = str(it.get("status", "unknown")).strip().lower()
                    if status not in status_counts:
                        status = "unknown"
                    status_counts[status] += 1
            else:
                status = (wf.status or "unknown").strip().lower()
                if status not in status_counts:
                    status = "unknown"
                status_counts[status] += 1

    total_wf = sum(status_counts.values())
    total_targets = len(report.targets)

    def esc(s: str) -> str:
        return html.escape(s or "", quote=True)

    def badge(status: str) -> str:
        s = (status or "").strip().lower()
        cls = {
            "ok": "badge ok",
            "broken": "badge broken",
            "no_runs": "badge no-runs",
            "missing_workflow": "badge missing",
            "unknown": "badge unknown",
        }.get(s, "badge unknown")
        return f'<span class="{cls}">{esc(s or "unknown")}</span>'

    def fmt_dt(iso: str) -> str:
        s = (iso or "").strip()
        if not s:
            return ""
        # Best-effort display: keep it compact and readable.
        # Examples:
        # 2026-01-19T16:59:21.942766+00:00 -> 2026-01-19 16:59 UTC
        try:
            if "T" in s:
                date, rest = s.split("T", 1)
                hhmm = rest[:5]
                return f"{date} {hhmm} UTC"
        except Exception:
            pass
        return s

    parts: List[str] = []
    parts.append("<!doctype html>")
    parts.append('<html lang="en">')
    parts.append("<head>")
    parts.append('<meta charset="utf-8">')
    parts.append('<meta name="viewport" content="width=device-width, initial-scale=1">')
    parts.append("<title>gh-actions-audit dashboard</title>")
    parts.append("<style>")
    parts.append(
        """
        :root {
          --bg: #0b1020;
          --panel: #121a33;
          --panel2: #0f1730;
          --text: #e6e9f2;
          --muted: #aeb6d1;
          --border: rgba(255,255,255,0.12);
          --ok: #2ecc71;
          --broken: #ff4d4f;
          --noRuns: #f5c542;
          --missing: #b07cff;
          --unknown: #9aa3b2;
          --link: #8ab4ff;
        }
        * { box-sizing: border-box; }
        body { margin: 0; font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, Arial, "Apple Color Emoji", "Segoe UI Emoji"; background: var(--bg); color: var(--text); }
        a { color: var(--link); text-decoration: none; }
        a:hover { text-decoration: underline; }
        .container { max-width: 1200px; margin: 0 auto; padding: 24px; }
        .header { display: flex; gap: 16px; align-items: baseline; justify-content: space-between; flex-wrap: wrap; }
        h1 { margin: 0; font-size: 20px; letter-spacing: 0.2px; }
        .sub { color: var(--muted); font-size: 13px; }
        .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin-top: 16px; }
        .kpi { background: linear-gradient(180deg, var(--panel), var(--panel2)); border: 1px solid var(--border); border-radius: 14px; padding: 14px; position: relative; overflow: hidden; min-height: 76px; }
        .kpi:before { content:""; position:absolute; left:0; top:0; bottom:0; width:4px; background: rgba(255,255,255,0.12); }
        .kpi.ok:before { background: var(--ok); }
        .kpi.broken:before { background: var(--broken); }
        .kpi.no_runs:before { background: var(--noRuns); }
        .kpi.missing_workflow:before { background: var(--missing); }
        .kpi.unknown:before { background: var(--unknown); }
        .kpi .label { color: var(--muted); font-size: 12px; }
        .kpi .value { font-size: 22px; font-weight: 720; margin-top: 6px; letter-spacing: 0.1px; }
        .kpi .sub { font-size: 11px; color: var(--muted); margin-top: 4px; }
        .filters { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; margin: 18px 0 10px; }
        .filters .chip { background: rgba(255,255,255,0.06); border: 1px solid var(--border); border-radius: 999px; padding: 6px 10px; font-size: 12px; color: var(--muted); }
        .filters input[type="search"] { background: rgba(255,255,255,0.06); border: 1px solid var(--border); border-radius: 10px; padding: 8px 10px; color: var(--text); min-width: 260px; outline: none; }
        .filters select { background: rgba(255,255,255,0.06); border: 1px solid var(--border); border-radius: 10px; padding: 7px 10px; color: var(--text); font-size: 12px; outline: none; }
        .filters label { display: inline-flex; gap: 6px; align-items: center; font-size: 12px; color: var(--muted); }
        .btn { background: rgba(255,255,255,0.06); border: 1px solid var(--border); color: var(--text); border-radius: 10px; padding: 7px 10px; font-size: 12px; cursor: pointer; }
        .btn:hover { background: rgba(255,255,255,0.10); }
        details { background: linear-gradient(180deg, var(--panel), var(--panel2)); border: 1px solid var(--border); border-radius: 12px; margin: 12px 0; overflow: hidden; }
        summary { cursor: pointer; list-style: none; padding: 12px 14px; display: flex; align-items: center; justify-content: space-between; gap: 12px; }
        summary::-webkit-details-marker { display: none; }
        .summary-right { display:flex; align-items:center; gap: 10px; }
        .chev { width: 18px; height: 18px; display:inline-flex; align-items:center; justify-content:center; color: var(--muted); border: 1px solid var(--border); border-radius: 8px; background: rgba(255,255,255,0.04); }
        details[open] .chev { transform: rotate(90deg); }
        .target-title { display: flex; gap: 10px; align-items: baseline; flex-wrap: wrap; }
        .target-title .name { font-weight: 650; }
        .target-title .meta { color: var(--muted); font-size: 12px; }
        .mini { display:inline-flex; gap: 6px; align-items:center; flex-wrap: wrap; }
        .table-wrap { overflow-x: auto; border-top: 1px solid var(--border); }
        table { width: 100%; border-collapse: collapse; }
        th, td { padding: 10px 12px; border-bottom: 1px solid rgba(255,255,255,0.08); font-size: 12px; vertical-align: top; }
        th { text-align: left; color: var(--muted); font-weight: 600; }
        tr:hover td { background: rgba(255,255,255,0.03); }
        .badge { display: inline-flex; padding: 3px 8px; border-radius: 999px; font-weight: 700; font-size: 11px; text-transform: uppercase; letter-spacing: 0.4px; }
        .badge.ok { background: rgba(46,204,113,0.15); color: var(--ok); border: 1px solid rgba(46,204,113,0.35); }
        .badge.broken { background: rgba(255,77,79,0.15); color: var(--broken); border: 1px solid rgba(255,77,79,0.35); }
        .badge.no-runs { background: rgba(245,197,66,0.15); color: var(--noRuns); border: 1px solid rgba(245,197,66,0.35); }
        .badge.missing { background: rgba(176,124,255,0.15); color: var(--missing); border: 1px solid rgba(176,124,255,0.35); }
        .badge.unknown { background: rgba(154,163,178,0.15); color: var(--unknown); border: 1px solid rgba(154,163,178,0.35); }
        .muted { color: var(--muted); }
        .small { font-size: 11px; color: var(--muted); }
        .bar { height: 10px; border-radius: 999px; overflow: hidden; background: rgba(255,255,255,0.06); border: 1px solid var(--border); }
        .bar > div { height: 100%; float: left; }
        .bar .ok { background: var(--ok); }
        .bar .broken { background: var(--broken); }
        .bar .no_runs { background: var(--noRuns); }
        .bar .missing_workflow { background: var(--missing); }
        .bar .unknown { background: var(--unknown); }
        """
    )
    parts.append("</style>")
    parts.append("</head>")
    parts.append("<body>")
    parts.append('<div class="container">')
    parts.append('<div class="header">')
    parts.append("<div>")
    parts.append("<h1>gh-actions-audit dashboard</h1>")
    parts.append(f'<div class="sub">Generated: <b>{esc(report.generated_at)}</b></div>')
    parts.append("</div>")
    parts.append(
        '<div class="sub">Tip: use the filters to focus on <b>broken</b>, <b>no_runs</b>, or <b>missing</b> workflows.</div>'
    )
    parts.append("</div>")

    # KPIs
    parts.append('<div class="kpis">')
    def pct(n: int) -> str:
        return "—" if total_wf == 0 else f"{(100.0 * n / total_wf):.1f}%"

    # Put “problem” KPIs first.
    parts.append(_kpi("Broken", str(status_counts["broken"]), cls="broken", sub=f"{pct(status_counts['broken'])} of workflows"))
    parts.append(_kpi("No runs", str(status_counts["no_runs"]), cls="no_runs", sub=f"{pct(status_counts['no_runs'])} of workflows"))
    parts.append(
        _kpi(
            "Missing workflow",
            str(status_counts["missing_workflow"]),
            cls="missing_workflow",
            sub=f"{pct(status_counts['missing_workflow'])} of workflows",
        )
    )
    parts.append(_kpi("Unknown", str(status_counts["unknown"]), cls="unknown", sub=f"{pct(status_counts['unknown'])} of workflows"))
    parts.append(_kpi("OK", str(status_counts["ok"]), cls="ok", sub=f"{pct(status_counts['ok'])} of workflows"))
    parts.append(_kpi("Workflows (total)", str(total_wf), cls="", sub="Across all repo@branch targets"))
    parts.append(_kpi("Targets (repo@branch)", str(total_targets), cls="", sub="Configured scan targets"))
    parts.append("</div>")

    # Stacked bar
    parts.append('<div style="margin-top: 14px;">')
    parts.append('<div class="small">Overall distribution</div>')
    parts.append('<div class="bar" aria-label="overall distribution bar">')
    def w(n: int) -> float:
        return 0.0 if total_wf == 0 else (100.0 * n / total_wf)
    parts.append(f'<div class="ok" style="width:{w(status_counts["ok"]):.4f}%"></div>')
    parts.append(f'<div class="broken" style="width:{w(status_counts["broken"]):.4f}%"></div>')
    parts.append(f'<div class="no_runs" style="width:{w(status_counts["no_runs"]):.4f}%"></div>')
    parts.append(f'<div class="missing_workflow" style="width:{w(status_counts["missing_workflow"]):.4f}%"></div>')
    parts.append(f'<div class="unknown" style="width:{w(status_counts["unknown"]):.4f}%"></div>')
    parts.append("</div>")
    parts.append("</div>")

    # Filters
    parts.append('<div class="filters">')
    parts.append('<span class="chip">Filters</span>')
    parts.append('<button class="btn" id="expand_all" type="button">Expand all</button>')
    parts.append('<button class="btn" id="collapse_all" type="button">Collapse all</button>')
    parts.append('<label><input type="checkbox" id="f_ok" checked> ok</label>')
    parts.append('<label><input type="checkbox" id="f_broken" checked> broken</label>')
    parts.append('<label><input type="checkbox" id="f_no_runs" checked> no_runs</label>')
    parts.append('<label><input type="checkbox" id="f_missing" checked> missing</label>')
    parts.append('<label><input type="checkbox" id="f_unknown" checked> unknown</label>')
    parts.append('<select id="f_action"><option value="">Action (all)</option></select>')
    parts.append('<select id="f_stack"><option value="">Stack (all)</option></select>')
    parts.append('<select id="f_account"><option value="">Account group (all)</option></select>')
    parts.append('<select id="f_env"><option value="">Environment (all)</option></select>')
    parts.append('<select id="f_ref"><option value="">Ref (all)</option></select>')
    parts.append('<input type="search" id="q" placeholder="Search repo/workflow/title/ref...">')
    parts.append("</div>")

    # Targets
    for t in report.targets:
        repo_branch = f"{t.full_name}@{t.branch}"
        # Default to collapsed; use Expand all if needed.
        parts.append("<details>")
        # Per-target counts
        c = {"ok": 0, "broken": 0, "no_runs": 0, "missing_workflow": 0, "unknown": 0}
        for wf in t.workflows:
            if wf.latest_by_input:
                for it in wf.latest_by_input:
                    st0 = str(it.get("status", "unknown")).strip().lower()
                    if st0 not in c:
                        st0 = "unknown"
                    c[st0] += 1
            else:
                st0 = (wf.status or "unknown").strip().lower()
                if st0 not in c:
                    st0 = "unknown"
                c[st0] += 1
        parts.append("<summary>")
        parts.append('<div class="target-title">')
        parts.append(f'<span class="name">{esc(repo_branch)}</span>')
        meta_bits = []
        if t.visibility:
            meta_bits.append(t.visibility)
        if t.archived:
            meta_bits.append("archived")
        if t.fork:
            meta_bits.append("fork")
        if meta_bits:
            parts.append(f'<span class="meta">{esc(" • ".join(meta_bits))}</span>')
        parts.append("</div>")
        parts.append('<div class="summary-right">')
        parts.append('<div class="mini">')
        if c["broken"]:
            parts.append(f'{badge("broken")}<span class="small">{c["broken"]}</span>')
        if c["no_runs"]:
            parts.append(f'{badge("no_runs")}<span class="small">{c["no_runs"]}</span>')
        if c["missing_workflow"]:
            parts.append(f'{badge("missing_workflow")}<span class="small">{c["missing_workflow"]}</span>')
        if c["unknown"]:
            parts.append(f'{badge("unknown")}<span class="small">{c["unknown"]}</span>')
        # ok is usually high-signal only when everything is ok
        if (c["broken"] == 0) and (c["no_runs"] == 0) and (c["missing_workflow"] == 0) and (c["unknown"] == 0):
            parts.append(f'{badge("ok")}<span class="small">{c["ok"]}</span>')
        parts.append("</div>")
        parts.append(f'<a class="small" href="{esc(t.html_url)}" target="_blank" rel="noreferrer">repo link</a>')
        parts.append('<span class="chev" aria-hidden="true">›</span>')
        parts.append("</div>")
        parts.append("</summary>")

        parts.append('<div class="table-wrap">')
        parts.append('<table>')
        parts.append("<thead><tr>")
        parts.append(
            "<th>Status</th><th>Workflow</th><th>Action</th><th>Stack</th><th>Account group</th><th>Environment</th><th>Ref</th><th>Latest run</th><th>Reason</th>"
        )
        parts.append("</tr></thead>")
        parts.append("<tbody>")
        for wf in t.workflows:
            if wf.latest_by_input:
                for it in wf.latest_by_input:
                    key = str(it.get("key", "") or "")
                    parsed = it.get("parsed") if isinstance(it.get("parsed"), dict) else {}
                    action = str((parsed or {}).get("action", "") or "")
                    stack = str((parsed or {}).get("stack", "") or "")
                    account = str((parsed or {}).get("aws_account_group", "") or "")
                    env = str((parsed or {}).get("environment", "") or "")
                    ref = str((parsed or {}).get("ref", "") or "")
                    st = str(it.get("status", "unknown")).strip().lower()
                    rsn = str(it.get("reason", "") or "")
                    latest = (it.get("latest_run") or {}) if isinstance(it, dict) else {}
                    row_text = f"{repo_branch} {wf.name} {key} {action} {stack} {account} {env} {ref} {st} {rsn}".lower()
                    run_url = latest.get("html_url", "")
                    run_cell = ""
                    if run_url:
                        run_cell = f'<a href="{esc(run_url)}" target="_blank" rel="noreferrer">run</a>'
                        conc = (latest.get("conclusion") or "").strip()
                        stat = (latest.get("status") or "").strip()
                        created = fmt_dt(str(latest.get("created_at", "") or ""))
                        if created:
                            run_cell += f'<div class="small">{esc(created)}</div>'
                        if conc or stat:
                            run_cell += f'<div class="small">{esc(stat)} {esc(conc)}</div>'
                    else:
                        run_cell = '<span class="muted">—</span>'
                    parts.append(
                        f'<tr class="wf-row" data-status="{esc(st)}" data-text="{esc(row_text)}" '
                        f'data-action="{esc(action)}" data-stack="{esc(stack)}" data-account="{esc(account)}" '
                        f'data-env="{esc(env)}" data-ref="{esc(ref)}">'
                        f"<td>{badge(st)}</td>"
                        f"<td>{esc(wf.name)}</td>"
                        f"<td><span class=\"muted\">{esc(action) if action else '—'}</span></td>"
                        f"<td><span class=\"muted\">{esc(stack) if stack else '—'}</span></td>"
                        f"<td><span class=\"muted\">{esc(account) if account else '—'}</span></td>"
                        f"<td><span class=\"muted\">{esc(env) if env else '—'}</span></td>"
                        f"<td><span class=\"muted\">{esc(ref) if ref else '—'}</span></td>"
                        f"<td>{run_cell}</td>"
                        f"<td><span class=\"muted\">{esc(rsn)}</span>"
                        + (f'<div class="small">{esc(key)}</div>' if key else "")
                        + "</td>"
                        "</tr>"
                    )
                continue

            st = (wf.status or "unknown").strip().lower()
            latest = wf.latest_run or {}
            title = str(latest.get("display_title", "") or "").strip()
            parsed = latest.get("parsed") if isinstance(latest.get("parsed"), dict) else {}
            action = str((parsed or {}).get("action", "") or "")
            stack = str((parsed or {}).get("stack", "") or "")
            account = str((parsed or {}).get("aws_account_group", "") or "")
            env = str((parsed or {}).get("environment", "") or "")
            ref = str((parsed or {}).get("ref", "") or "")
            row_text = f"{repo_branch} {wf.name} {title} {action} {stack} {account} {env} {ref} {st} {wf.reason}".lower()
            run_url = latest.get("html_url", "")
            run_cell = ""
            if run_url:
                run_cell = f'<a href="{esc(run_url)}" target="_blank" rel="noreferrer">run</a>'
                conc = (latest.get("conclusion") or "").strip()
                stat = (latest.get("status") or "").strip()
                created = fmt_dt(str(latest.get("created_at", "") or ""))
                if created:
                    run_cell += f'<div class="small">{esc(created)}</div>'
                if conc or stat:
                    run_cell += f'<div class="small">{esc(stat)} {esc(conc)}</div>'
            else:
                run_cell = '<span class="muted">—</span>'

            parts.append(
                f'<tr class="wf-row" data-status="{esc(st)}" data-text="{esc(row_text)}" '
                f'data-action="{esc(action)}" data-stack="{esc(stack)}" data-account="{esc(account)}" '
                f'data-env="{esc(env)}" data-ref="{esc(ref)}">'
                f"<td>{badge(st)}</td>"
                f"<td>{esc(wf.name)}</td>"
                f"<td><span class=\"muted\">{esc(action) if action else '—'}</span></td>"
                f"<td><span class=\"muted\">{esc(stack) if stack else '—'}</span></td>"
                f"<td><span class=\"muted\">{esc(account) if account else '—'}</span></td>"
                f"<td><span class=\"muted\">{esc(env) if env else '—'}</span></td>"
                f"<td><span class=\"muted\">{esc(ref) if ref else '—'}</span></td>"
                f"<td>{run_cell}</td>"
                f"<td><span class=\"muted\">{esc(wf.reason)}</span>"
                + (f'<div class="small">{esc(title)}</div>' if title else "")
                + "</td>"
                "</tr>"
            )
        parts.append("</tbody></table></div>")
        parts.append("</details>")

    parts.append("</div>")  # container

    # JS filtering
    parts.append("<script>")
    parts.append(
        """
        (function () {
          const q = document.getElementById('q');
          const f_ok = document.getElementById('f_ok');
          const f_broken = document.getElementById('f_broken');
          const f_no_runs = document.getElementById('f_no_runs');
          const f_missing = document.getElementById('f_missing');
          const f_unknown = document.getElementById('f_unknown');
          const f_action = document.getElementById('f_action');
          const f_stack = document.getElementById('f_stack');
          const f_account = document.getElementById('f_account');
          const f_env = document.getElementById('f_env');
          const f_ref = document.getElementById('f_ref');
          const expandAll = document.getElementById('expand_all');
          const collapseAll = document.getElementById('collapse_all');
          const details = Array.from(document.querySelectorAll('details'));
          const rows = Array.from(document.querySelectorAll('.wf-row'));

          function allowed(status) {
            if (status === 'ok') return f_ok.checked;
            if (status === 'broken') return f_broken.checked;
            if (status === 'no_runs') return f_no_runs.checked;
            if (status === 'missing_workflow') return f_missing.checked;
            return f_unknown.checked;
          }

          function apply() {
            const term = (q.value || '').trim().toLowerCase();
            const wantAction = (f_action.value || '').trim();
            const wantStack = (f_stack.value || '').trim();
            const wantAccount = (f_account.value || '').trim();
            const wantEnv = (f_env.value || '').trim();
            const wantRef = (f_ref.value || '').trim();
            for (const r of rows) {
              const st = r.getAttribute('data-status') || 'unknown';
              const text = (r.getAttribute('data-text') || '');
              const a = r.getAttribute('data-action') || '';
              const s = r.getAttribute('data-stack') || '';
              const ag = r.getAttribute('data-account') || '';
              const e = r.getAttribute('data-env') || '';
              const rf = r.getAttribute('data-ref') || '';
              const matchFields =
                (!wantAction || a === wantAction) &&
                (!wantStack || s === wantStack) &&
                (!wantAccount || ag === wantAccount) &&
                (!wantEnv || e === wantEnv) &&
                (!wantRef || rf === wantRef);
              const show = allowed(st) && matchFields && (!term || text.includes(term));
              r.style.display = show ? '' : 'none';
            }
          }

          function fillSelect(sel, values) {
            const keep = sel.value;
            const first = sel.options[0]; // "All"
            sel.innerHTML = '';
            sel.appendChild(first);
            for (const v of values) {
              const opt = document.createElement('option');
              opt.value = v;
              opt.textContent = v;
              sel.appendChild(opt);
            }
            // best-effort restore
            for (const opt of sel.options) {
              if (opt.value === keep) sel.value = keep;
            }
          }

          function buildFilters() {
            const actions = new Set();
            const stacks = new Set();
            const accounts = new Set();
            const envs = new Set();
            const refs = new Set();
            for (const r of rows) {
              const a = (r.getAttribute('data-action') || '').trim();
              const s = (r.getAttribute('data-stack') || '').trim();
              const ag = (r.getAttribute('data-account') || '').trim();
              const e = (r.getAttribute('data-env') || '').trim();
              const rf = (r.getAttribute('data-ref') || '').trim();
              if (a) actions.add(a);
              if (s) stacks.add(s);
              if (ag) accounts.add(ag);
              if (e) envs.add(e);
              if (rf) refs.add(rf);
            }
            fillSelect(f_action, Array.from(actions).sort());
            fillSelect(f_stack, Array.from(stacks).sort());
            fillSelect(f_account, Array.from(accounts).sort());
            fillSelect(f_env, Array.from(envs).sort());
            fillSelect(f_ref, Array.from(refs).sort());
          }

          q.addEventListener('input', apply);
          f_ok.addEventListener('change', apply);
          f_broken.addEventListener('change', apply);
          f_no_runs.addEventListener('change', apply);
          f_missing.addEventListener('change', apply);
          f_unknown.addEventListener('change', apply);
          f_action.addEventListener('change', apply);
          f_stack.addEventListener('change', apply);
          f_account.addEventListener('change', apply);
          f_env.addEventListener('change', apply);
          f_ref.addEventListener('change', apply);
          expandAll.addEventListener('click', () => { for (const d of details) d.open = true; });
          collapseAll.addEventListener('click', () => { for (const d of details) d.open = false; });
          buildFilters();
          apply();
        })();
        """
    )
    parts.append("</script>")
    parts.append("</body></html>")

    return "\n".join(parts) + "\n"


def _kpi(label: str, value: str, cls: str = "", sub: str = "") -> str:
    cls_attr = f" {cls}" if cls else ""
    return (
        f'<div class="kpi{cls_attr}"><div class="label">{html.escape(label)}</div>'
        f'<div class="value">{html.escape(value)}</div>'
        + (f'<div class="sub">{html.escape(sub)}</div>' if sub else "")
        + "</div>"
    )


