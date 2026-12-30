#!/usr/bin/env python3
"""
Lightweight quota-aware router & post-turn auto-switcher for T3 Code (Codex + Antigravity).
Pure Python 3.9+ stdlib, zero third-party dependencies.
"""

import argparse
import fcntl
import sqlite3
import hashlib
from usage_report import context_tokens
import concurrent.futures
import datetime as dt
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

SKILL_DIR = pathlib.Path(__file__).resolve().parent
MODELS_PATH = SKILL_DIR / "models.json"
STATE_DIR = SKILL_DIR / ".state"


def find_bin(name: str, extra_paths: List[str]) -> str:
    found = shutil.which(name)
    if found:
        return found
    for p in extra_paths:
        cand = pathlib.Path(p).expanduser()
        if cand.is_file() and os.access(str(cand), os.X_OK):
            return str(cand)
    return name


T3_BIN = find_bin("t3", ["~/.local/bin/t3", "~/.t3/bin/t3"])
AGY_BIN = find_bin("agy", ["~/.local/bin/agy", "~/.gemini/bin/agy"])


def parse_iso_utc(raw: Optional[str]) -> Optional[dt.datetime]:
    if not raw or not isinstance(raw, str):
        return None
    s = raw.strip()
    if not s:
        return None
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    # Normalize 1..9 fractional digits to 6 digits for Python 3.9 fromisoformat
    s = re.sub(r"\.(\d{1,9})", lambda m: "." + m.group(1)[:6].ljust(6, "0"), s)
    try:
        parsed = dt.datetime.fromisoformat(s)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(dt.timezone.utc)
    except ValueError:
        return None


def run_json_cmd(cmd: List[str], timeout: float = 7.0) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except Exception as exc:
        return None, str(exc)
    if proc.returncode != 0:
        return None, "command failed"
    out = (proc.stdout or "").strip()
    if not out:
        return None, (proc.stderr or f"empty output (code {proc.returncode})").strip()
    start = out.find("{")
    end = out.rfind("}")
    if start == -1 or end == -1 or end < start:
        return None, f"non-json output: {out[:160]}"
    try:
        return json.loads(out[start : end + 1]), None
    except json.JSONDecodeError as exc:
        return None, f"json decode error: {exc}"


def window(used, reset, duration, now):
    used, duration = float(used), float(duration)
    if not 0 <= used <= 100 or not 0 < duration <= 100000:
        raise ValueError("invalid quota")
    at = parse_iso_utc(reset)
    if reset and (not at or at <= now):
        raise ValueError("unconfirmed reset")
    minutes = (at - now).total_seconds() / 60 if at else duration
    elapsed = max(.1, 1 - minutes / duration)
    return dict(used_pct=used, remaining_pct=100-used, mins_to_reset=round(minutes, 2),
                resets_at=reset, pressure=round(used / 100 / elapsed, 3) if at else used / 50)


def from_t3(data, driver, now, policy):
    accounts = [a for a in data["accounts"] if a.get("driver") == driver]
    if len(accounts) != 1:
        raise ValueError("ambiguous account")
    limits = accounts[0]["limits"]
    checked = parse_iso_utc(limits.get("checkedAt"))
    ttl = policy["codex_max_stale_secs" if driver == "codex" else "t3_agy_max_stale_secs"]
    if not checked or not -30 <= (now-checked).total_seconds() <= ttl:
        raise ValueError("stale")
    buckets = {w["id"]: w for w in limits["windows"]}
    keys = ("primary", "secondary") if driver == "codex" else ("gemini-5h", "gemini-weekly")

    def read(key, duration):
        w = buckets[key]
        used = w["usedPercent"] if "usedPercent" in w else 100-float(w["remainingPercent"])
        return window(used, w.get("resetsAt"), w.get("windowDurationMins", duration), now)

    return dict(available=True, source="t3_limits", checked_at=checked.timestamp(),
                window_5h=read(keys[0], 300), window_weekly=read(keys[1], 10080))


def local_codex(now, policy):
    # Single local Plus account only. Inspect recent event tails, never persist messages.
    root = pathlib.Path.home() / ".codex/sessions"
    ttl = policy["codex_max_stale_secs"]
    # Include resumed sessions started on earlier dates.
    candidates = list(root.glob("*/*/*/*.jsonl"))
    best = None
    for path in sorted(set(candidates), key=lambda p: p.stat().st_mtime, reverse=True)[:10]:
        if now.timestamp()-path.stat().st_mtime > ttl:
            break
        with path.open("rb") as f:
            f.seek(max(0, path.stat().st_size-1048576))
            for line in reversed(f.readlines()):
                if b'"rate_limits"' not in line:
                    continue
                try:
                    event = json.loads(line)
                    p = event["payload"]
                    if p.get("type") != "token_count":
                        continue
                    r = p.get("rate_limits") or {}
                    if r.get("limit_id") != "codex" or r.get("plan_type") != "plus":
                        continue
                    stamp = parse_iso_utc(event["timestamp"])
                    if not stamp or not -30 <= (now-stamp).total_seconds() <= ttl:
                        continue
                    if not best or stamp > best[0]:
                        best = stamp, r
                    break
                except (ValueError, KeyError, AttributeError, TypeError):
                    continue
    if not best:
        raise ValueError("no recent quota events")
    stamp, limits = best

    def read(key):
        w = limits[key]
        reset = dt.datetime.fromtimestamp(w["resets_at"], dt.timezone.utc)
        return window(w["used_percent"], reset.isoformat(), w["window_minutes"], now)

    return dict(available=True, source="codex_event", checked_at=stamp.timestamp(),
                window_5h=read("primary"), window_weekly=read("secondary"))


def agy_live(now, refresh):
    cache = STATE_DIR / "agy-usage-cache.json"
    data = None
    if not refresh and cache.exists() and 0 <= time.time()-cache.stat().st_mtime < 180:
        try:
            data = json.loads(cache.read_text())
            stamp = cache.stat().st_mtime
        except (OSError, ValueError):
            pass
    if not data:
        data, _ = run_json_cmd([AGY_BIN, "usage", "--json"], timeout=22)
        stamp = time.time()
    buckets = {b["id"]: b for g in data["command"]["data"]["groups"] for b in g["buckets"]}

    def read(key, duration):
        b = buckets[key]
        return window(100*(1-float(b["remaining_fraction"])), b.get("reset_time"), duration, now)

    q = dict(available=True, source="agy_cli", checked_at=stamp,
             window_5h=read("gemini-5h", 300), window_weekly=read("gemini-weekly", 10080))
    if not cache.exists() or cache.stat().st_mtime != stamp:
        tmp = cache.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(data))
        tmp.replace(cache)
    return q


INVALID = (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError)


def quotas(policy, refresh=False):
    data, _ = run_json_cmd([T3_BIN, "usage", "limits"], timeout=6)
    now = dt.datetime.now(dt.timezone.utc)
    try:
        c = from_t3(data, "codex", now, policy)
    except INVALID:
        try:
            if data and len([a for a in data.get("accounts", []) if a.get("driver") == "codex"]) > 1:
                raise ValueError("ambiguous account")
            c = local_codex(now, policy)
        except INVALID:
            c = {"available": False}
    try:
        g = from_t3(None if refresh else data, "antigravity", now, policy)
    except INVALID:
        try:
            g = agy_live(now, refresh)
        except INVALID:
            g = {"available": False}
    return c, g

def get_effective_pressure(quota: Dict[str, Any], policy: Dict[str, Any]) -> float:
    if not quota.get("available"):
        return 999.0
    w5 = quota["window_5h"]
    ww = quota.get("window_weekly")
    eff = float(w5["pressure"])
    wk_gate = float(policy.get("weekly_yellow_used_pct", 30.0))
    wk_weight = float(policy.get("weekly_pressure_weight", 0.95))
    if ww and float(ww["used_pct"]) >= wk_gate:
        eff = max(eff, round(float(ww["pressure"]) * wk_weight, 2))
    return eff


def classify_zone(quota: Dict[str, Any], policy: Dict[str, Any]) -> str:
    if not quota.get("available"):
        return "unknown"
    w5 = quota["window_5h"]
    ww = quota.get("window_weekly")

    crit_rem = float(policy.get("critical_remaining_pct", 5.0))
    red_rem = float(policy.get("red_remaining_pct", 12.0))
    red_mins = float(policy.get("red_min_mins_to_reset", 25.0))
    wk_crit = float(policy.get("weekly_critical_remaining_pct", 8.0))

    if w5["remaining_pct"] <= crit_rem:
        return "red"
    if w5["remaining_pct"] <= red_rem and w5["mins_to_reset"] > red_mins:
        return "red"
    if ww and ww["remaining_pct"] <= wk_crit:
        return "red"

    eff_pressure = get_effective_pressure(quota, policy)
    if (
        eff_pressure >= float(policy.get("yellow_pressure_threshold", 1.15))
        or w5["used_pct"] >= float(policy.get("yellow_used_pct", 55.0))
    ):
        return "yellow"
    return "green"


def to_delegate_target(model_cfg: Dict[str, Any]) -> Dict[str, Any]:
    target: Dict[str, Any] = {
        "providerInstanceId": model_cfg["provider"],
        "model": model_cfg["model"],
    }
    opts = model_cfg.get("options") or {}
    if opts:
        target["options"] = [{"id": k, "value": v} for k, v in opts.items()]
    return target


def inspect_current_thread(thread_id: str, max_msgs: int) -> Optional[Dict[str, Any]]:
    data, _ = run_json_cmd([T3_BIN, "thread", "show", thread_id, "--messages", str(max_msgs), "--json"], timeout=5.0)
    if not data or "thread" not in data:
        return None
    t = data["thread"]
    msgs = data.get("messages") or []
    return {
        "thread_id": t.get("threadId") or thread_id,
        "status": t.get("status"),
        "provider": t.get("providerInstanceId"),
        "model": t.get("model"),
        "pending_requests": int(t.get("pendingRequestCount") or 0),
        "sampled_message_count": len(msgs),
        "context_tokens": context_tokens(thread_id) if max_msgs else None,
        "run_id": t.get("latestRunId"),
        "message_bytes": len(json.dumps(msgs, ensure_ascii=False).encode()),
        "is_subagent": bool(t.get("parentThreadId") or t.get("relationshipToParent") == "subagent"),
    }


def forecast(db, provider, quota, target):
    if not quota.get("available"):
        return {}
    w = quota["window_5h"]
    ts = quota["checked_at"]
    db.execute("CREATE TABLE IF NOT EXISTS samples(provider,ts,reset,used,PRIMARY KEY(provider,ts))")
    db.execute("DELETE FROM samples WHERE ts < ?", (ts-86400,))
    db.execute("INSERT OR IGNORE INTO samples VALUES(?,?,?,?)", (provider, ts, w["resets_at"], w["used_pct"]))
    out = {"scope": "account", "target_minutes": target}
    if not w["resets_at"]:
        return out
    for minutes in (15, 30):
        row = db.execute("SELECT ts,used FROM samples WHERE provider=? AND reset=? AND ts BETWEEN ? AND ? ORDER BY ts LIMIT 1",
                         (provider, w["resets_at"], ts-60*minutes, ts-300)).fetchone()
        if row and w["used_pct"] > row[1]:
            rate = (w["used_pct"]-row[1])*60/(ts-row[0])
            out[f"rate_{minutes}m_pct_per_min"] = round(rate, 4)
            out["minutes_left_at_current_rate"] = round(w["remaining_pct"]/rate, 1)
            out["at_risk"] = out["minutes_left_at_current_rate"] < min(target, w["mins_to_reset"])
    return out


def route(cfg, c, g, excluded=(), risk=False):
    """Choose one temporary target. The caller may always stay inline."""
    p = cfg["policy"]
    cz, gz = classify_zone(c, p), classify_zone(g, p)
    codex = cz in ("green", "yellow") and "codex" not in excluded
    gemini = gz in ("green", "yellow") and "antigravity" not in excluded
    if not (codex or gemini):
        # Only consult the optional paid helper when both subscriptions are out.
        import kimi
        if kimi.ready():
            return {"execution_target": "kimi", "max_parallel": 1}
        return {"execution_target": None, "max_parallel": 0}

    use_gemini = gemini
    reserve = False
    if codex and gemini:
        reserve = (g["window_5h"]["remaining_pct"] <= p["gemini_reserve_pct"]
                   or g["window_weekly"]["remaining_pct"] <= p["gemini_weekly_reserve_pct"])
        if cz == gz == "yellow":
            use_gemini = get_effective_pressure(g, p) <= get_effective_pressure(c, p)
        else:
            use_gemini = gz == "green" and (cz == "yellow" or not reserve)
    provider = "antigravity" if use_gemini else "codex"
    ample = codex and gemini and cz == gz == "green" and not (reserve or risk)
    return {"execution_target": to_delegate_target(cfg["execution"][provider]),
            "max_parallel": 3 if ample else 2}


def switch_plan(info, c, g, cfg):
    if not info or info.get("is_subagent"):
        return None
    p = cfg["policy"]
    cz, gz = classify_zone(c, p), classify_zone(g, p)
    if info["provider"] == cfg["main"]["primary"]["provider"] and cz == "red" and gz in ("green", "yellow"):
        return "failover", "fallback"
    if info["provider"] == cfg["main"]["fallback"]["provider"] and (
            (cz == "green" and c["window_5h"]["remaining_pct"] >= p["auto_failback_min_codex_remaining_pct"])
            or (gz == "red" and cz in ("green", "yellow"))):
        return "failback", "primary"
    return None


def short(info, cfg, direction):
    return (info["sampled_message_count"] <= cfg["policy"][f"auto_{direction}_max_messages"]
            and (info.get("context_tokens") or 0) <= cfg["policy"]["max_switch_tokens"]
            and info.get("message_bytes", 0) <= 96000)


def schedule(info, plan):
    thread = info["thread_id"]
    lock = STATE_DIR / (hashlib.sha256(thread.encode()).hexdigest()+".lock")
    try:
        with lock.open("a") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            subprocess.Popen([sys.executable, str(SKILL_DIR/"budget.py"), "--thread-id", thread,
                              "--worker", json.dumps([info, plan]), "--lock-fd", str(f.fileno())],
                             pass_fds=(f.fileno(),), start_new_session=True, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return "scheduled"
    except BlockingIOError:
        return "pending"
    except OSError:
        return "failed"


def worker(cfg, original, plan):
    thread = original["thread_id"]
    target = cfg["main"][plan[1]]
    deadline = time.monotonic()+180
    streak = 0
    while time.monotonic() < deadline:
        time.sleep(1.5)
        t = inspect_current_thread(thread, 0)
        if t and any(t[k] != original[k] for k in ("model", "provider", "run_id")):
            return "changed"
        streak = streak+1 if idle(t) else 0
        if streak >= 2:
            c, g = quotas(cfg["policy"])
            t = inspect_current_thread(thread, 40)
            if (not idle(t) or t["run_id"] != original["run_id"] or t["model"] != original["model"] or t["provider"] != original["provider"]
                    or not short(t, cfg, plan[0]) or switch_plan(t, c, g, cfg) != tuple(plan)):
                return "cancelled"
            cmd = [T3_BIN, "thread", "configure", thread, "--provider", target["provider"], "--model", target["model"]]
            for k, v in target.get("options", {}).items():
                cmd.extend(["--option", f"{k}={v}"])
            if subprocess.run(cmd, capture_output=True, timeout=10).returncode:
                return "failed"
            after = inspect_current_thread(thread, 0)
            return "verified" if after and after["provider"] == target["provider"] and after["model"] == target["model"] else "unverified"
    return "timeout"


def idle(t):
    return t and not t["pending_requests"] and str(t["status"]).lower() in ("idle", "completed", "ready", "settled")


def decision(info, cfg, c, g, disabled):
    plan = switch_plan(info, c, g, cfg)
    if not plan:
        return {"action": "keep_current"}
    direction, destination = plan
    target = cfg["main"][destination]
    if disabled or not cfg["policy"]["auto_switch_enabled"]:
        return dict(action="manual_only", target=target)
    if not short(info, cfg, direction):
        return dict(action=f"advise_{direction}_long_session", target=target,
                    append_notice=f"（长会话未自动切换，建议先交接到 {target['label']}。）")
    state = schedule(info, plan)
    if state != "scheduled":
        return dict(action="switch_"+state, target=target, append_notice="（自动切换未启动，请检查路由日志。）" if state == "failed" else None)
    return dict(action=f"auto_{direction}_scheduled", target=target,
                append_notice=f"（已安排回合结束后复核配额，条件仍满足时切换至 {target['label']}。）")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--thread-id", default=os.getenv("T3CODE_THREAD_ID"))
    parser.add_argument("--verbose", action="store_true", help="Include quota, forecast and thread details")
    parser.add_argument("--exclude", action="append", choices=("codex", "antigravity"), default=[],
                        help="Skip a failed temporary provider for this decision only")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--no-auto-switch", action="store_true")
    parser.add_argument("--worker", help=argparse.SUPPRESS)
    parser.add_argument("--lock-fd", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    STATE_DIR.mkdir(mode=0o700, exist_ok=True)
    cfg = json.loads(MODELS_PATH.read_text())
    if args.worker:
        os.fstat(args.lock_fd)
        original, plan = json.loads(args.worker)
        try:
            result = worker(cfg, original, plan)
        except (OSError, subprocess.TimeoutExpired, ValueError):
            result = "failed"
        with (STATE_DIR/"switch-history.jsonl").open("a") as f:
            print(json.dumps(dict(ts=time.time(), thread=args.thread_id, plan=plan, result=result)), file=f)
        return
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        future = pool.submit(inspect_current_thread, args.thread_id, 40) if args.thread_id and not args.exclude else None
        c, g = quotas(cfg["policy"], args.refresh)
        info = future.result() if future else None
    with sqlite3.connect(STATE_DIR/"metrics.db") as db:
        predictions = {name: forecast(db, name, q, cfg["policy"]["target_minutes"])
                       for name, q in (("codex", c), ("antigravity", g))}
    result = route(cfg, c, g, args.exclude, any(v.get("at_risk") for v in predictions.values()))
    switch = decision(info, cfg, c, g, args.no_auto_switch or bool(args.exclude))
    result["main_switch"] = switch["action"]
    if switch.get("append_notice"):
        result["append_notice"] = switch["append_notice"]
    if args.verbose:
        result.update(codex_zone=classify_zone(c, cfg["policy"]),
                      antigravity_zone=classify_zone(g, cfg["policy"]),
                      quotas=dict(codex=c, antigravity=g), thread=info,
                      forecast=predictions, switch_details=switch)
    print(json.dumps(result, ensure_ascii=False, indent=2 if args.verbose else None,
                     separators=None if args.verbose else (",", ":")))


if __name__ == "__main__":
    main()
