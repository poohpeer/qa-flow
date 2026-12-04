#!/usr/bin/env python3
"""qa-flow statistics: a store in the project and an HTML dashboard. Python 3.8+, standard library only.

The store is three JSON-lines files in qa/stats/ (committed with the autotests):
  passes.jsonl   one row per pass (a run of a role over a task): model, effort, time, tokens, bugs it reported
  bugs.jsonl     one row per bug: severity, which passes found it, confirmed or a false positive
  escaped.jsonl  bugs found after the task was reported as tested (by developers, users, production)

  stats.py pass    --task PROJ-1 --level heavy --preset balanced --role explorer --pass 1 --model opus --effort high
                   --start ISO --end ISO [--tokens-in N --tokens-out N --requests N --tool-calls N] [--reason "..."]
  stats.py bug     --task PROJ-1 --id BUG-1 --severity major --title "..." --found-by systematic:1,explorer:1
                   [--status confirmed|false_positive|duplicate]
  stats.py escaped --task PROJ-1 --severity major --title "..." --where production [--missed-by systematic]
  stats.py import-claude --task PROJ-1      fill tokens, requests, tool calls, model and effort of the passes from the
                                            Claude Code adapter's ledger (~/.claude/qa-stats/PROJ-1.jsonl)
  stats.py table   --task PROJ-1 [--lang ru]  the per-pass table for the task's report (Markdown)
  stats.py html    [--lang ru]               writes qa/stats/index.html (all tasks: charts, recommendations, tables)
Options for all: --dir qa/stats
"""
import argparse
import html
import json
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone

MIN_TASKS = 10      # below this the recommendations say "not enough data"
MIN_PASSES = 5      # a model/effort config needs this many passes of a role to be compared
NEAR_BEST = 0.8     # a cheaper config is recommended when it finds at least this share of the best config's bugs
SEVERITY_WEIGHT = {"critical": 8, "major": 4, "minor": 2, "trivial": 1}
BUG_ROLES = ("systematic", "explorer", "runner", "retest")  # roles that look for bugs; the bug charts show only these

L = {
    "en": dict(
        title="qa-flow statistics", generated="Generated", tasks="Tasks", passes="Passes", confirmed="Confirmed bugs",
        escaped="Escaped bugs", tokens="Tokens (in + out)", fp="False positives",
        c_bugs="Confirmed bugs per pass, by role and model", c_bugs_sub="Severity-weighted (critical 8, major 4, minor 2, trivial 1). Higher is better.",
        c_unique="Bugs only this pass found", c_unique_sub="Per pass. What a pass adds that no other pass of the task caught.",
        c_cost="Tokens per confirmed bug", c_cost_sub="Lower is cheaper. Configs with no confirmed bug are not shown.",
        c_fp="False-positive rate", c_fp_sub="Share of reported bugs that were not real. Lower is better.",
        c_second="Second pass value (heavy tasks)", c_second_sub="Share of heavy tasks where the explorer found a bug the systematic pass missed.",
        c_escaped="Escaped bugs per task, by preset", c_escaped_sub="Bugs found after the report. Lower is better; this is the cost of saving tokens.",
        c_trend_bugs="Confirmed bugs per task", c_trend_tokens="Tokens per task", trend_sub="In the order the tasks were tested.",
        rec="Recommendations", rec_few="Not enough data yet: {n} of {m} tasks. The charts are indicative only.",
        rec_role="{role}: {cheap} finds {share:.0%} of the bugs of {best} at {cost:.0%} of its tokens per pass. Consider {cheap}.",
        rec_role_keep="{role}: keep {best}; no cheaper config with at least {min} passes comes close ({share:.0%} at best).",
        rec_second_low="The second pass found something the first missed in {share:.0%} of {n} heavy tasks: consider the economy preset for the explorer, or dropping it on medium-risk heavy tasks.",
        rec_second_high="The second pass found something the first missed in {share:.0%} of {n} heavy tasks: keep it, on the strong model.",
        rec_escaped="Escaped bugs per task: {lines}. A preset with more escapes is too cheap for these tasks.",
        rec_none="No comparison is possible yet: every role ran with a single config, or with fewer than {min} passes each.",
        t_passes="All passes", t_bugs="All bugs", t_escaped="Escaped bugs",
        h_task="Task", h_level="Level", h_preset="Preset", h_role="Role", h_pass="Pass", h_model="Model", h_effort="Effort",
        h_time="Time", h_tin="Tokens in", h_tout="Tokens out", h_req="Requests", h_tools="Tool calls", h_bugs="Bugs",
        h_id="ID", h_sev="Severity", h_title="Title", h_found="Found by", h_status="Status", h_where="Where", h_missed="Missed by",
        h_config="Model, effort", per_pass="per pass", no_data="No data yet.", total="Total"),
    "ru": dict(
        title="Статистика qa-flow", generated="Собрано", tasks="Задач", passes="Проходов", confirmed="Подтверждённых багов",
        escaped="Пропущенных багов", tokens="Токенов (вход + выход)", fp="Ложных срабатываний",
        c_bugs="Подтверждённые баги на проход, по роли и модели", c_bugs_sub="С весом серьёзности (critical 8, major 4, minor 2, trivial 1). Больше — лучше.",
        c_unique="Баги, которые нашёл только этот проход", c_unique_sub="На проход. Что проход добавил сверх остальных проходов задачи.",
        c_cost="Токенов на подтверждённый баг", c_cost_sub="Меньше — дешевле. Конфигурации без подтверждённых багов не показаны.",
        c_fp="Доля ложных срабатываний", c_fp_sub="Доля заявленных багов, которые не подтвердились. Меньше — лучше.",
        c_second="Польза второго прохода (тяжёлые задачи)", c_second_sub="Доля тяжёлых задач, где explorer нашёл баг, пропущенный систематическим проходом.",
        c_escaped="Пропущенные баги на задачу, по пресету", c_escaped_sub="Баги, найденные после отчёта. Меньше — лучше; это цена экономии токенов.",
        c_trend_bugs="Подтверждённые баги по задачам", c_trend_tokens="Токены по задачам", trend_sub="В порядке тестирования задач.",
        rec="Рекомендации", rec_few="Данных пока мало: {n} из {m} задач. Графики только ориентир.",
        rec_role="{role}: {cheap} находит {share:.0%} багов от {best} при {cost:.0%} его токенов на проход. Стоит перейти на {cheap}.",
        rec_role_keep="{role}: оставить {best}; дешёвые конфигурации с {min}+ проходами не дотягивают (лучшая — {share:.0%}).",
        rec_second_low="Второй проход нашёл то, что пропустил первый, в {share:.0%} из {n} тяжёлых задач: можно перевести explorer на эконом или убрать его на тяжёлых задачах среднего риска.",
        rec_second_high="Второй проход нашёл то, что пропустил первый, в {share:.0%} из {n} тяжёлых задач: оставить его, на сильной модели.",
        rec_escaped="Пропущенных багов на задачу: {lines}. Пресет с бо́льшим числом пропусков слишком дешёв для этих задач.",
        rec_none="Сравнить пока нельзя: каждая роль шла на одной конфигурации или меньше чем {min} проходов на каждой.",
        t_passes="Все проходы", t_bugs="Все баги", t_escaped="Пропущенные баги",
        h_task="Задача", h_level="Уровень", h_preset="Пресет", h_role="Роль", h_pass="Проход", h_model="Модель", h_effort="Усилие",
        h_time="Время", h_tin="Токены вход", h_tout="Токены выход", h_req="Запросы", h_tools="Вызовы", h_bugs="Баги",
        h_id="ID", h_sev="Серьёзность", h_title="Название", h_found="Нашли", h_status="Статус", h_where="Где", h_missed="Пропустил",
        h_config="Модель, усилие", per_pass="на проход", no_data="Данных пока нет.", total="Итого"),
}


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(s):
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def path(a, name):
    return os.path.join(a.dir, name)


def read(a, name):
    p = path(a, name)
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


def write_all(a, name, rows):
    os.makedirs(a.dir, exist_ok=True)
    with open(path(a, name), "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def append(a, name, row):
    os.makedirs(a.dir, exist_ok=True)
    with open(path(a, name), "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def pass_id(task, role, n):
    return f"{task}#{role}:{n}"


# ---- commands that record ------------------------------------------------------------------------------

def cmd_pass(a):
    rows = read(a, "passes.jsonl")
    pid = pass_id(a.task, a.role, a.pass_no)
    if any(r["id"] == pid for r in rows):
        sys.exit(f"{pid} is already recorded; use the next pass number")
    seconds = round((parse_ts(a.end) - parse_ts(a.start)).total_seconds()) if a.start and a.end else None
    row = {"id": pid, "task": a.task, "level": a.level, "preset": a.preset, "role": a.role, "pass": a.pass_no,
           "model": a.model, "effort": a.effort, "start": a.start, "end": a.end, "seconds": seconds,
           "tokens_in": a.tokens_in, "tokens_out": a.tokens_out, "requests": a.requests, "tool_calls": a.tool_calls,
           "reason": a.reason, "recorded": now()}
    append(a, "passes.jsonl", row)
    print(f"recorded pass {pid}")


def cmd_bug(a):
    rows = read(a, "bugs.jsonl")
    found = []
    for item in a.found_by.split(","):
        role, _, n = item.strip().partition(":")
        found.append(pass_id(a.task, role, int(n or 1)))
    row = {"id": a.id, "task": a.task, "severity": a.severity, "title": a.title, "found_by": found,
           "status": a.status, "recorded": now()}
    rows = [r for r in rows if not (r["task"] == a.task and r["id"] == a.id)] + [row]  # re-recording updates it
    write_all(a, "bugs.jsonl", rows)
    known = {r["id"] for r in read(a, "passes.jsonl")}
    missing = [f for f in found if f not in known]
    print(f"recorded bug {a.task} {a.id}" + (f" (warning: passes not recorded yet: {', '.join(missing)})" if missing else ""))


def cmd_escaped(a):
    append(a, "escaped.jsonl", {"task": a.task, "severity": a.severity, "title": a.title, "where": a.where,
                                "missed_by": a.missed_by, "recorded": now()})
    print(f"recorded escaped bug for {a.task}")


def cmd_import_claude(a):
    ledger = os.path.expanduser(f"~/.claude/qa-stats/{a.task}.jsonl")
    if not os.path.exists(ledger):
        sys.exit(f"no Claude Code ledger {ledger}")
    with open(ledger, encoding="utf-8") as f:
        led = {(r["stage"], r["pass"]): r for r in (json.loads(x) for x in f if x.strip())}
    rows, n = read(a, "passes.jsonl"), 0
    for r in rows:
        x = led.get((r["role"], r["pass"]))
        if r["task"] != a.task or not x:
            continue
        r.update(tokens_in=x.get("input"), tokens_out=x.get("output"), requests=x.get("api_requests"),
                 tool_calls=x.get("tool_calls"), seconds=x.get("seconds", r.get("seconds")),
                 model=", ".join(sorted(x.get("models") or {})) or r.get("model"),
                 effort=", ".join(sorted(x.get("efforts") or {})) or r.get("effort"))
        n += 1
    write_all(a, "passes.jsonl", rows)
    print(f"filled {n} passes of {a.task} from {ledger}")


# ---- analysis -----------------------------------------------------------------------------------------

def config(p):
    return f"{p.get('model') or '?'}, {p.get('effort') or '?'}"


def tokens(p):
    return (p.get("tokens_in") or 0) + (p.get("tokens_out") or 0)


def analyse(passes, bugs, escaped):
    confirmed = [b for b in bugs if b.get("status", "confirmed") == "confirmed"]
    by_pass = defaultdict(list)          # pass id -> confirmed bugs it found
    unique = defaultdict(list)           # pass id -> confirmed bugs only it found
    reported = Counter()                 # pass id -> all bugs it reported
    fps = Counter()                      # pass id -> false positives it reported
    for b in bugs:
        for pid in b["found_by"]:
            reported[pid] += 1
            if b.get("status") == "false_positive":
                fps[pid] += 1
    for b in confirmed:
        for pid in b["found_by"]:
            by_pass[pid].append(b)
        if len(b["found_by"]) == 1:
            unique[b["found_by"][0]].append(b)
    groups = defaultdict(list)           # (role, config) -> passes
    for p in passes:
        groups[(p["role"], config(p))].append(p)
    stats = []
    for (role, cfg), ps in sorted(groups.items()):
        n = len(ps)
        weight = sum(SEVERITY_WEIGHT.get(b.get("severity"), 1) for p in ps for b in by_pass[p["id"]])
        found = sum(len(by_pass[p["id"]]) for p in ps)
        uniq = sum(len(unique[p["id"]]) for p in ps)
        tok = sum(tokens(p) for p in ps)
        rep = sum(reported[p["id"]] for p in ps)
        stats.append(dict(role=role, config=cfg, passes=n, weighted_per_pass=weight / n, found=found,
                          unique_per_pass=uniq / n, tokens=tok, tokens_per_pass=tok / n,
                          tokens_per_bug=(tok / found) if found and tok else None,
                          fp_rate=(sum(fps[p["id"]] for p in ps) / rep) if rep else None))
    tasks = {}
    for p in sorted(passes, key=lambda p: p.get("start") or p.get("recorded") or ""):
        t = tasks.setdefault(p["task"], dict(task=p["task"], level=p.get("level"), preset=p.get("preset"),
                                              first=p.get("start") or p.get("recorded"), tokens=0, bugs=0))
        t["tokens"] += tokens(p)
    for b in confirmed:
        if b["task"] in tasks:
            tasks[b["task"]]["bugs"] += 1
    heavy = [t for t in tasks.values() if t["level"] == "heavy"]
    heavy_with_unique = sum(1 for t in heavy if any(unique[p["id"]] for p in passes
                                                    if p["task"] == t["task"] and p["role"] == "explorer"))
    esc = Counter(e["task"] for e in escaped)
    by_preset = defaultdict(list)
    for t in tasks.values():
        by_preset[t["preset"] or "?"].append(esc.get(t["task"], 0))
    return dict(confirmed=confirmed, by_pass=by_pass, unique=unique, stats=stats,
                tasks=sorted(tasks.values(), key=lambda t: t["first"] or ""), heavy=heavy,
                heavy_with_unique=heavy_with_unique,
                escaped_per_task={k: sum(v) / len(v) for k, v in by_preset.items()},
                fp_total=sum(1 for b in bugs if b.get("status") == "false_positive"))


def recommendations(an, T):
    out = []
    n = len(an["tasks"])
    if n < MIN_TASKS:
        out.append(T["rec_few"].format(n=n, m=MIN_TASKS))
    compared = False
    for role in sorted({s["role"] for s in an["stats"]}):
        cands = [s for s in an["stats"] if s["role"] == role and s["passes"] >= MIN_PASSES]
        if len(cands) < 2:
            continue
        compared = True
        best = max(cands, key=lambda s: s["weighted_per_pass"])
        cheaper = [s for s in cands if s is not best and s["tokens_per_pass"] < best["tokens_per_pass"]]
        if not best["weighted_per_pass"] or not cheaper:
            out.append(T["rec_role_keep"].format(role=role, best=best["config"], min=MIN_PASSES, share=1.0))
            continue
        share = lambda s: s["weighted_per_pass"] / best["weighted_per_pass"]
        good = [s for s in cheaper if share(s) >= NEAR_BEST]
        if good:
            c = min(good, key=lambda s: s["tokens_per_pass"])
            out.append(T["rec_role"].format(role=role, cheap=c["config"], best=best["config"], share=share(c),
                                            cost=c["tokens_per_pass"] / best["tokens_per_pass"] if best["tokens_per_pass"] else 0))
        else:
            out.append(T["rec_role_keep"].format(role=role, best=best["config"], min=MIN_PASSES,
                                                 share=max(share(s) for s in cheaper)))
    if not compared:
        out.append(T["rec_none"].format(min=MIN_PASSES))
    h = len(an["heavy"])
    if h >= 3:
        share = an["heavy_with_unique"] / h
        if share < 0.1:
            out.append(T["rec_second_low"].format(share=share, n=h))
        elif share >= 0.3:
            out.append(T["rec_second_high"].format(share=share, n=h))
    if len(an["escaped_per_task"]) > 1 or any(an["escaped_per_task"].values()):
        out.append(T["rec_escaped"].format(lines=", ".join(f"{k} {v:.2f}" for k, v in sorted(an["escaped_per_task"].items()))))
    return out


# ---- output -------------------------------------------------------------------------------------------

def fmt_k(n):
    if n is None:
        return "-"
    return f"{n / 1e6:.2f} M" if n >= 1e6 else f"{n / 1e3:.1f} K" if n >= 1e3 else f"{n:g}" if isinstance(n, float) else str(n)


def fmt_time(s):
    if s is None:
        return "-"
    s = int(s)
    return f"{s // 3600}h {s % 3600 // 60:02d}m" if s >= 3600 else f"{s // 60}m {s % 60:02d}s" if s >= 60 else f"{s}s"


def cmd_table(a):
    T = L[a.lang]
    passes = [p for p in read(a, "passes.jsonl") if p["task"] == a.task]
    bugs = [b for b in read(a, "bugs.jsonl") if b["task"] == a.task]
    if not passes:
        sys.exit(f"no passes recorded for {a.task}")
    an = analyse(passes, bugs, [])
    print(f"| {T['h_role']} | {T['h_pass']} | {T['h_model']} | {T['h_effort']} | {T['h_time']} | {T['h_tin']} | "
          f"{T['h_tout']} | {T['h_req']} | {T['h_tools']} | {T['h_bugs']} |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for p in passes:
        found = an["by_pass"][p["id"]]
        uniq = {b["id"] for b in an["unique"][p["id"]]}
        bl = ", ".join(b["id"] + ("*" if b["id"] in uniq else "") for b in found) or "-"
        print(f"| {p['role']} | {p['pass']} | {p.get('model') or '-'} | {p.get('effort') or '-'} | {fmt_time(p.get('seconds'))} "
              f"| {fmt_k(p.get('tokens_in'))} | {fmt_k(p.get('tokens_out'))} | {p.get('requests') or '-'} "
              f"| {p.get('tool_calls') or '-'} | {bl} |")
    tot = sum(tokens(p) for p in passes)
    print(f"| **{T['total']}** | {len(passes)} | | | {fmt_time(sum(p.get('seconds') or 0 for p in passes))} | "
          f"{fmt_k(sum(p.get('tokens_in') or 0 for p in passes))} | {fmt_k(sum(p.get('tokens_out') or 0 for p in passes))} "
          f"| | | {len(an['confirmed'])} |")
    print("\n`*` = " + ("найден только этим проходом" if a.lang == "ru" else "found only by this pass") +
          (f"; tokens total {fmt_k(tot)}" if a.lang == "en" else f"; токенов всего {fmt_k(tot)}"))


def esc(s):
    return html.escape(str(s), quote=True)


def bar_chart(items, fmt, title, sub, T, lower_better=False):
    """Horizontal single-series bars. items: [(label, value, tooltip)]."""
    items = [i for i in items if i[1] is not None]
    if not items:
        return f'<section class="card"><h2>{esc(title)}</h2><p class="sub">{esc(sub)}</p><p class="empty">{esc(T["no_data"])}</p></section>'
    label_w, bar_w, row_h, gap = 200, 190, 22, 10
    vmax = max(v for _, v, _ in items) or 1
    h = len(items) * (row_h + gap) + 8
    parts = [f'<svg viewBox="0 0 {label_w + bar_w + 70} {h}" style="max-width:{label_w + bar_w + 70}px" role="img" aria-label="{esc(title)}">']
    for i, (lab, v, tip) in enumerate(items):
        y = 4 + i * (row_h + gap)
        w = max(2.0, bar_w * v / vmax)
        r = min(4, w / 2)
        x0 = label_w
        d = (f"M{x0},{y} H{x0 + w - r} Q{x0 + w},{y} {x0 + w},{y + r} V{y + row_h - r} "
             f"Q{x0 + w},{y + row_h} {x0 + w - r},{y + row_h} H{x0} Z")
        parts.append(f'<text class="lab" x="{label_w - 10}" y="{y + row_h / 2}" text-anchor="end" dominant-baseline="middle">{esc(lab)}</text>')
        parts.append(f'<g class="hit" data-tip="{esc(tip)}"><rect x="{x0}" y="{y - gap / 2}" width="{bar_w + 70}" height="{row_h + gap}" fill="transparent"/>'
                     f'<path class="bar" d="{d}"/></g>')
        parts.append(f'<text class="val" x="{x0 + w + 8}" y="{y + row_h / 2}" dominant-baseline="middle">{esc(fmt(v))}</text>')
    parts.append(f'<line class="base" x1="{label_w}" x2="{label_w}" y1="0" y2="{h}"/></svg>')
    return f'<section class="card"><h2>{esc(title)}</h2><p class="sub">{esc(sub)}</p>{"".join(parts)}</section>'


def line_chart(points, fmt, title, sub, T):
    """points: [(x label, value, tooltip)] in order; one series."""
    if not points:
        return f'<section class="card half"><h2>{esc(title)}</h2><p class="sub">{esc(sub)}</p><p class="empty">{esc(T["no_data"])}</p></section>'
    W, H, l, r, t, b = 440, 220, 56, 16, 12, 34
    vmax = max(v for _, v, _ in points) or 1
    n = len(points)
    xs = [l + (W - l - r) * (i / (n - 1) if n > 1 else 0.5) for i in range(n)]
    ys = [t + (H - t - b) * (1 - v / vmax) for _, v, _ in points]
    parts = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{esc(title)}">']
    for k in range(5):
        gy = t + (H - t - b) * k / 4
        parts.append(f'<line class="grid" x1="{l}" x2="{W - r}" y1="{gy}" y2="{gy}"/>')
        parts.append(f'<text class="axis" x="{l - 6}" y="{gy}" text-anchor="end" dominant-baseline="middle">{esc(fmt(vmax * (1 - k / 4)))}</text>')
    parts.append(f'<line class="base" x1="{l}" x2="{W - r}" y1="{H - b}" y2="{H - b}"/>')
    parts.append('<polyline class="line" points="' + " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys)) + '"/>')
    step = max(1, -(-n // 5))
    shown = [i for i in range(n) if i % step == 0]
    if n - 1 not in shown and (n - 1 - shown[-1]) >= step * 0.75:
        shown.append(n - 1)
    for i, (lab, v, tip) in enumerate(points):
        if i in shown:
            parts.append(f'<text class="axis" x="{xs[i]}" y="{H - b + 16}" text-anchor="middle">{esc(lab)}</text>')
        parts.append(f'<g class="hit" data-tip="{esc(tip)}"><circle cx="{xs[i]}" cy="{ys[i]}" r="12" fill="transparent"/>'
                     f'<circle class="dot" cx="{xs[i]}" cy="{ys[i]}" r="4"/></g>')
    parts.append("</svg>")
    return f'<section class="card half"><h2>{esc(title)}</h2><p class="sub">{esc(sub)}</p>{"".join(parts)}</section>'


def table(head, rows):
    return ('<div class="tw"><table><thead><tr>' + "".join(f"<th>{esc(h)}</th>" for h in head) + "</tr></thead><tbody>"
            + "".join("<tr>" + "".join(f"<td>{esc(c)}</td>" for c in r) + "</tr>" for r in rows) + "</tbody></table></div>")


CSS = """
:root{--surface:#fcfcfb;--page:#f9f9f7;--ink:#0b0b0b;--ink2:#52514e;--muted:#898781;--grid:#e1e0d9;--base:#c3c2b7;--s1:#2a78d6;--border:#e1e0d9}
@media (prefers-color-scheme: dark){:root{--surface:#1a1a19;--page:#0d0d0d;--ink:#f0efec;--ink2:#c3c2b7;--muted:#898781;--grid:#2c2c2a;--base:#383835;--s1:#3987e5;--border:#2c2c2a}}
*{box-sizing:border-box}body{margin:0;background:var(--page);color:var(--ink);font:14px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:1180px;margin:0 auto;padding:28px 20px 60px}h1{font-size:22px;margin:0 0 4px}.meta{color:var(--ink2);margin:0 0 22px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-bottom:18px}
.kpi{background:var(--surface);border:1px solid var(--border);border-radius:10px;padding:14px 16px}.kpi b{display:block;font-size:26px;font-variant-numeric:tabular-nums}.kpi span{color:var(--ink2)}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(460px,1fr));gap:14px}
.card{background:var(--surface);border:1px solid var(--border);border-radius:10px;padding:16px 18px;margin-bottom:14px}
.card h2{font-size:15px;margin:0}.sub{color:var(--ink2);margin:2px 0 10px;font-size:13px}.empty{color:var(--muted)}
svg{width:100%;height:auto;display:block}.lab,.val{fill:var(--ink2);font-size:12px}.val{font-variant-numeric:tabular-nums}
.axis{fill:var(--muted);font-size:11px}.grid{stroke:var(--grid);stroke-width:1}.base{stroke:var(--base);stroke-width:1}
.bar{fill:var(--s1)}.line{fill:none;stroke:var(--s1);stroke-width:2}.dot{fill:var(--s1);stroke:var(--surface);stroke-width:2}
.hit:hover .bar{opacity:.85}.hit:hover .dot{r:6}
.rec li{margin:4px 0}.tw{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:12.5px;font-variant-numeric:tabular-nums}
th,td{padding:6px 8px;border-bottom:1px solid var(--border);text-align:left;white-space:nowrap}th{color:var(--ink2);font-weight:600}
#tip{position:fixed;pointer-events:none;background:var(--ink);color:var(--surface);padding:6px 9px;border-radius:6px;font-size:12px;max-width:320px;display:none;z-index:9;white-space:pre-line}
"""

JS = """
const tip=document.getElementById('tip');
document.querySelectorAll('.hit').forEach(g=>{
 g.addEventListener('mousemove',e=>{tip.textContent=g.dataset.tip;tip.style.display='block';
  const x=Math.min(e.clientX+14,innerWidth-tip.offsetWidth-8);tip.style.left=x+'px';tip.style.top=(e.clientY+14)+'px'});
 g.addEventListener('mouseleave',()=>tip.style.display='none');});
"""


def cmd_html(a):
    T = L[a.lang]
    passes, bugs, escaped = read(a, "passes.jsonl"), read(a, "bugs.jsonl"), read(a, "escaped.jsonl")
    an = analyse(passes, bugs, escaped)
    st = [s for s in an["stats"] if s["role"] in BUG_ROLES]
    lab = lambda s: f"{s['role']} · {s['config']}"
    kpi = lambda v, t: f'<div class="kpi"><b>{esc(v)}</b><span>{esc(t)}</span></div>'
    body = [f"<h1>{esc(T['title'])}</h1><p class='meta'>{esc(T['generated'])} {esc(now())}</p>",
            '<div class="kpis">' + kpi(len(an["tasks"]), T["tasks"]) + kpi(len(passes), T["passes"])
            + kpi(len(an["confirmed"]), T["confirmed"]) + kpi(an["fp_total"], T["fp"]) + kpi(len(escaped), T["escaped"])
            + kpi(fmt_k(sum(tokens(p) for p in passes)), T["tokens"]) + "</div>",
            '<section class="card rec"><h2>' + esc(T["rec"]) + "</h2><ul>"
            + "".join(f"<li>{esc(r)}</li>" for r in recommendations(an, T)) + "</ul></section>",
            '<div class="grid2">',
            bar_chart([(lab(s), s["weighted_per_pass"], f"{lab(s)}\n{s['passes']} {T['passes'].lower()}, {s['found']} {T['h_bugs'].lower()}\n{s['weighted_per_pass']:.2f} {T['per_pass']}") for s in st],
                      lambda v: f"{v:.2f}", T["c_bugs"], T["c_bugs_sub"], T),
            bar_chart([(lab(s), s["unique_per_pass"], f"{lab(s)}\n{s['unique_per_pass']:.2f} {T['per_pass']}") for s in st],
                      lambda v: f"{v:.2f}", T["c_unique"], T["c_unique_sub"], T),
            bar_chart([(lab(s), s["tokens_per_bug"], f"{lab(s)}\n{fmt_k(s['tokens'])} / {s['found']}") for s in st],
                      fmt_k, T["c_cost"], T["c_cost_sub"], T),
            bar_chart([(lab(s), s["fp_rate"], f"{lab(s)}\n{s['fp_rate']:.0%}" if s["fp_rate"] is not None else "") for s in st],
                      lambda v: f"{v:.0%}", T["c_fp"], T["c_fp_sub"], T),
            bar_chart([("explorer", an["heavy_with_unique"] / len(an["heavy"]), f"{an['heavy_with_unique']} / {len(an['heavy'])}")] if an["heavy"] else [],
                      lambda v: f"{v:.0%}", T["c_second"], T["c_second_sub"], T),
            bar_chart([(k, v, f"{k}: {v:.2f}") for k, v in sorted(an["escaped_per_task"].items())] if escaped else [],
                      lambda v: f"{v:.2f}", T["c_escaped"], T["c_escaped_sub"], T),
            line_chart([(t["task"], t["bugs"], f"{t['task']} ({t['level']}, {t['preset']})\n{t['bugs']}") for t in an["tasks"]],
                       lambda v: f"{v:.0f}", T["c_trend_bugs"], T["trend_sub"], T),
            line_chart([(t["task"], t["tokens"], f"{t['task']} ({t['level']}, {t['preset']})\n{fmt_k(t['tokens'])}") for t in an["tasks"]],
                       fmt_k, T["c_trend_tokens"], T["trend_sub"], T),
            "</div>",
            f'<section class="card"><h2>{esc(T["t_passes"])}</h2>' + table(
                [T["h_task"], T["h_level"], T["h_preset"], T["h_role"], T["h_pass"], T["h_model"], T["h_effort"], T["h_time"],
                 T["h_tin"], T["h_tout"], T["h_req"], T["h_tools"], T["h_bugs"]],
                [[p["task"], p.get("level") or "-", p.get("preset") or "-", p["role"], p["pass"], p.get("model") or "-",
                  p.get("effort") or "-", fmt_time(p.get("seconds")), fmt_k(p.get("tokens_in")), fmt_k(p.get("tokens_out")),
                  p.get("requests") or "-", p.get("tool_calls") or "-",
                  ", ".join(b["id"] for b in an["by_pass"][p["id"]]) or "-"] for p in passes]) + "</section>",
            f'<section class="card"><h2>{esc(T["t_bugs"])}</h2>' + table(
                [T["h_task"], T["h_id"], T["h_sev"], T["h_title"], T["h_found"], T["h_status"]],
                [[b["task"], b["id"], b.get("severity"), b.get("title"), ", ".join(x.split("#", 1)[1] for x in b["found_by"]),
                  b.get("status", "confirmed")] for b in bugs]) + "</section>",
            f'<section class="card"><h2>{esc(T["t_escaped"])}</h2>' + table(
                [T["h_task"], T["h_sev"], T["h_title"], T["h_where"], T["h_missed"]],
                [[e["task"], e.get("severity"), e.get("title"), e.get("where"), e.get("missed_by") or "-"] for e in escaped]) + "</section>"]
    page = (f'<!doctype html><html lang="{a.lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{esc(T["title"])}</title><style>{CSS}</style></head><body><main>{"".join(body)}</main><div id="tip"></div>'
            f"<script>{JS}</script></body></html>")
    os.makedirs(a.dir, exist_ok=True)
    out = path(a, "index.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(page)
    print(f"wrote {out}: {len(an['tasks'])} tasks, {len(passes)} passes, {len(bugs)} bugs, {len(escaped)} escaped")


def main():
    ap = argparse.ArgumentParser(description="qa-flow statistics")
    ap.add_argument("--dir", default=os.path.join("qa", "stats"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pass")
    for f in ("task", "role", "model", "effort"):
        p.add_argument(f"--{f}", required=True)
    p.add_argument("--level", choices=["light", "medium", "heavy"], required=True)
    p.add_argument("--preset", default="balanced")
    p.add_argument("--pass", dest="pass_no", type=int, default=1)
    p.add_argument("--start")
    p.add_argument("--end")
    for f in ("tokens-in", "tokens-out", "requests", "tool-calls"):
        p.add_argument(f"--{f}", type=int)
    p.add_argument("--reason", default="first pass")
    b = sub.add_parser("bug")
    for f in ("task", "id", "title", "found-by"):
        b.add_argument(f"--{f}", required=True)
    b.add_argument("--severity", choices=list(SEVERITY_WEIGHT), required=True)
    b.add_argument("--status", choices=["confirmed", "false_positive", "duplicate"], default="confirmed")
    e = sub.add_parser("escaped")
    for f in ("task", "title", "where"):
        e.add_argument(f"--{f}", required=True)
    e.add_argument("--severity", choices=list(SEVERITY_WEIGHT), required=True)
    e.add_argument("--missed-by")
    i = sub.add_parser("import-claude")
    i.add_argument("--task", required=True)
    t = sub.add_parser("table")
    t.add_argument("--task", required=True)
    t.add_argument("--lang", choices=sorted(L), default="en")
    h = sub.add_parser("html")
    h.add_argument("--lang", choices=sorted(L), default="en")
    a = ap.parse_args()
    {"pass": cmd_pass, "bug": cmd_bug, "escaped": cmd_escaped, "import-claude": cmd_import_claude,
     "table": cmd_table, "html": cmd_html}[a.cmd](a)


if __name__ == "__main__":
    main()
