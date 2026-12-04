#!/usr/bin/env python3
"""Flow statistics: per-pass numbers from Claude Code transcripts, and the final per-stage table.

Data source: the transcripts Claude Code writes for this session
(~/.claude/projects/<project>/<session>.jsonl and <session>/subagents/agent-<id>.jsonl).
Nothing is estimated: a number that is not in the transcript is not shown. The ledger
(~/.claude/flow-stats/<key>.jsonl) and the transcripts live in the container, so a replaced
container loses them; the report then warns that passes are missing.

  record --key PROJ-1 --stage systematic [--pass 2 --reason "retest after fix"] --agent ID
  record --key PROJ-1 --stage code-review --since ISO [--until ISO]     (every new sub-agent in the window)
  record --key PROJ-1 --stage main --main --since ISO --until ISO       (the main session's own work)
  report --key PROJ-1 [--lang ru]
"""
import argparse, glob, json, os, sys
from collections import Counter
from datetime import datetime, timezone

LEDGER_DIR = os.path.expanduser("~/.claude/qa-stats")
PROJECTS = os.path.expanduser("~/.claude/projects")
STAGE_ORDER = ["main", "planner", "plan-reviewer", "systematic", "explorer", "automator", "runner", "retest"]

TEXT = {
    "en": {"head": "| Role | Passes | Time (thinking) | API requests | Tokens: in / out | Cache: read / write | Peak context | Tool calls (errors) | Model; effort |",
           "total": "Total", "note": "The total time counts overlapping passes once.", "again": "Repeated passes:", "pass": "pass",
           "tools": "Tools over the whole flow: ", "warn": "Warning: passes were recorded in {n} sessions (the container changed); passes run in a lost container are missing.",
           "h": "h", "min": "min", "s": "s"},
    "ru": {"head": "| Роль | Проходов | Время (из них размышления) | Запросов к API | Токены: вход / выход | Кэш: чтение / запись | Пик контекста | Инструменты (ошибки) | Модель; effort |",
           "total": "Итого", "note": "Время в строке «Итого» считает пересекающиеся проходы один раз.", "again": "Повторные проходы:", "pass": "проход",
           "tools": "Инструменты за весь flow: ", "warn": "Внимание: проходы записаны в {n} разных сессиях (контейнер менялся); проходы, которые шли в потерянном контейнере, в таблицу не попали.",
           "h": "ч", "min": "мин", "s": "с"},
}
T = TEXT["en"]
TOKEN_KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def ts(s):
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)  # a time without an offset is UTC


def session_files():
    """(session id, main transcript, subagents dir) of this session; never another session's files."""
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    hits = glob.glob(os.path.join(PROJECTS, "*", f"{sid}.jsonl")) if sid else []
    if not hits:  # no session id: the newest transcript of the project of the current directory
        project = os.path.join(PROJECTS, os.getcwd().replace("/", "-"))
        hits = sorted(glob.glob(os.path.join(project, "*.jsonl")), key=os.path.getmtime)[-1:]
    if not hits:
        sys.exit("no transcript of this session found under ~/.claude/projects")
    main = hits[-1]
    return os.path.basename(main)[:-6], main, os.path.join(main[:-6], "subagents")


def load(path, since=None, until=None, main_only=False):
    rows = []
    for line in open(path, encoding="utf-8"):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        t = r.get("timestamp")
        if not t or (since and ts(t) <= since) or (until and ts(t) > until):
            continue
        if main_only and r.get("isSidechain"):
            continue
        rows.append(r)
    return rows


def summarize(groups):
    """Sum one pass: one list of transcript rows per agent. Claude Code writes one row per content block, so usage
    is counted once per requestId; wall time is the union of each agent's span, without the gaps between agents."""
    rows = [r for g in groups for r in g]
    seen, usage, tools, models, efforts = set(), Counter(), Counter(), Counter(), Counter()
    peak = think_ms = tool_errors = 0
    for r in rows:
        m = r.get("message") or {}
        for b in m.get("content") if isinstance(m.get("content"), list) else []:
            if b.get("type") == "tool_use":
                tools[b.get("name")] += 1
            elif b.get("type") == "tool_result" and b.get("is_error"):
                tool_errors += 1
        think_ms += r.get("thinkingDurationMs") or 0
        if r.get("type") != "assistant" or not m.get("usage"):
            continue
        rid = r.get("requestId") or m.get("id")
        if rid in seen:
            continue
        seen.add(rid)
        part = {k: m["usage"].get(k) or 0 for k in TOKEN_KEYS}
        usage.update(part)
        peak = max(peak, sum(part.values()) - part["output_tokens"])
        if m.get("model"):
            models[m["model"]] += 1
        if r.get("effort"):
            efforts[r["effort"]] += 1
    times = sorted(ts(r["timestamp"]) for r in rows)
    return {
        "start": times[0].isoformat() if times else None,
        "end": times[-1].isoformat() if times else None,
        "seconds": union_seconds([{"start": g[0]["timestamp"], "end": g[-1]["timestamp"]} for g in groups if g]),
        "thinking_seconds": round(think_ms / 1000),
        "api_requests": len(seen),
        "input": usage["input_tokens"], "output": usage["output_tokens"],
        "cache_read": usage["cache_read_input_tokens"], "cache_write": usage["cache_creation_input_tokens"],
        "peak_context": peak,
        "models": dict(models), "efforts": dict(efforts),
        "tool_calls": sum(tools.values()), "tools": dict(tools.most_common()), "tool_errors": tool_errors,
    }


def ledger(key):
    os.makedirs(LEDGER_DIR, exist_ok=True)
    p = os.path.join(LEDGER_DIR, f"{key}.jsonl")
    return p, ([json.loads(l) for l in open(p, encoding="utf-8") if l.strip()] if os.path.exists(p) else [])


def agent_id(path):
    return os.path.basename(path)[len("agent-"):-len(".jsonl")]


def cmd_record(a):
    path, rows_done = ledger(a.key)
    if any(r["stage"] == a.stage and r["pass"] == a.pass_no for r in rows_done):
        sys.exit(f"{a.stage} pass {a.pass_no} is already in the ledger; use the next pass number")
    sid, main, subdir = session_files()
    since, until = (ts(a.since) if a.since else None), (ts(a.until) if a.until else None)
    # where each agent's last recorded pass ended: a SendMessage continuation appends to the same transcript
    ended = {}
    for r in rows_done:
        for ag in r.get("agents", []):
            ended[ag] = max(ended.get(ag, r["end"]), r["end"])
    if a.main:
        groups, agents = [load(main, since, until, main_only=True)], ["main"]
    else:
        if a.agent:
            paths = [os.path.join(subdir, f"agent-{a.agent}.jsonl")]
            paths = [p for p in paths if os.path.exists(p)]
        else:  # every sub-agent with new rows in the window that is not recorded yet
            paths = [p for p in glob.glob(os.path.join(subdir, "agent-*.jsonl")) if agent_id(p) not in ended]
        groups, agents = [], []
        for p in paths:
            ag = agent_id(p)
            lo = max([t for t in (since, ts(ended[ag]) if ag in ended else None) if t], default=None)
            got = load(p, lo, until)
            if got:
                groups.append(got)
                agents.append(ag)
    if not any(groups):
        if a.agent and a.agent in ended:
            sys.exit(f"agent {a.agent} has no rows after its last recorded pass (ended {ended[a.agent]})")
        sys.exit("no transcript found for this pass")
    row = {"stage": a.stage, "pass": a.pass_no, "reason": a.reason, "session": sid, "agents": agents, **summarize(groups)}
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"recorded {a.stage} pass {a.pass_no}: agents {', '.join(agents)}; {row['seconds']} s, "
          f"{row['api_requests']} API requests, {row['output']} output tokens")


def fmt_time(s):
    h, rest = divmod(s, 3600)
    return (f"{h} {T['h']} {rest // 60:02d} {T['min']}" if h else f"{s // 60} {T['min']} {s % 60:02d} {T['s']}"
            if s >= 60 else f"{s} {T['s']}")


def fmt_k(n):
    return f"{n / 1e6:.2f} M" if n >= 1e6 else f"{n / 1e3:.1f} K" if n >= 1e3 else str(n)


def union_seconds(rows):
    """Wall time covered by the passes, overlaps counted once (the main session waits while a stage runs)."""
    spans = sorted((ts(r["start"]), ts(r["end"])) for r in rows if r.get("start"))
    total, cur = 0.0, None
    for s, e in spans:
        if cur and s <= cur[1]:
            cur = (cur[0], max(cur[1], e))
        else:
            if cur:
                total += (cur[1] - cur[0]).total_seconds()
            cur = (s, e)
    if cur:
        total += (cur[1] - cur[0]).total_seconds()
    return round(total)


def cmd_report(a):
    global T
    T = TEXT[a.lang]
    path, rows = ledger(a.key)
    if not rows:
        sys.exit(f"no ledger {path}")
    order = {s: i for i, s in enumerate(STAGE_ORDER)}
    stages = sorted({r["stage"] for r in rows}, key=lambda s: (order.get(s, 99), s))
    cols = ["seconds", "thinking_seconds", "api_requests", "input", "output", "cache_read", "cache_write", "tool_calls", "tool_errors"]
    print(T["head"])
    print("|---|---|---|---|---|---|---|---|---|")
    total = Counter()
    for s in stages:
        rs = [r for r in rows if r["stage"] == s]
        t = Counter()
        for r in rs:
            t.update({c: r.get(c) or 0 for c in cols})
        total.update(t)
        peak = max(r.get("peak_context") or 0 for r in rs)
        model = ", ".join(sorted({m for r in rs for m in r["models"]}))
        effort = ", ".join(sorted({e for r in rs for e in r["efforts"]}))
        print(f"| {s} | {len(rs)} | {fmt_time(t['seconds'])} ({fmt_time(t['thinking_seconds'])}) | {t['api_requests']} "
              f"| {fmt_k(t['input'])} / {fmt_k(t['output'])} | {fmt_k(t['cache_read'])} / {fmt_k(t['cache_write'])} "
              f"| {fmt_k(peak)} | {t['tool_calls']} ({t['tool_errors']}) | {model}{'; ' + effort if effort else ''} |")
    print(f"| **{T['total']}** | {len(rows)} | {fmt_time(union_seconds(rows))} ({fmt_time(total['thinking_seconds'])}) "
          f"| {total['api_requests']} | {fmt_k(total['input'])} / {fmt_k(total['output'])} "
          f"| {fmt_k(total['cache_read'])} / {fmt_k(total['cache_write'])} "
          f"| {fmt_k(max(r.get('peak_context') or 0 for r in rows))} | {total['tool_calls']} ({total['tool_errors']}) | |")
    print("\n" + T["note"])
    extra = [r for r in rows if r["pass"] > 1]
    if extra:
        print("\n" + T["again"])
        for r in extra:
            print(f"- {r['stage']}, {T['pass']} {r['pass']}: {r['reason']}")
    tools = Counter()
    for r in rows:
        tools.update(r.get("tools") or {})
    print("\n" + T["tools"] + ", ".join(f"{n} {c}" for n, c in tools.most_common(8)))
    sessions = {r.get("session") for r in rows}
    if len(sessions) > 1:
        print("\n" + T["warn"].format(n=len(sessions)))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record")
    r.add_argument("--key", required=True)
    r.add_argument("--stage", required=True)
    r.add_argument("--pass", dest="pass_no", type=int, default=1)
    r.add_argument("--reason", default="first pass")
    r.add_argument("--agent")
    r.add_argument("--since")
    r.add_argument("--until")
    r.add_argument("--main", action="store_true")
    p = sub.add_parser("report")
    p.add_argument("--key", required=True)
    p.add_argument("--lang", choices=sorted(TEXT), default="en")
    a = ap.parse_args()
    if a.cmd == "record":
        if a.main and (a.agent or not (a.since and a.until)):
            ap.error("--main needs --since and --until and no --agent")
        if not (a.main or a.agent or a.since):
            ap.error("record needs --agent, --since or --main")
    {"record": cmd_record, "report": cmd_report}[a.cmd](a)


if __name__ == "__main__":
    main()
