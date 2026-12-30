#!/usr/bin/env python3
"""
Lightweight quota-aware router & post-turn auto-switcher for T3 Code (Codex + Antigravity).
Pure Python 3.9+ stdlib, zero third-party dependencies.
"""

import argparse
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


def compute_window_metrics(
    used_pct: float,
    remaining_pct: float,
    resets_at_str: Optional[str],
    duration_mins: float,
    now: dt.datetime,
    policy: Dict[str, Any],
) -> Dict[str, Any]:
    resets_at = parse_iso_utc(resets_at_str)
    fresh_unstarted = False
    if resets_at is not None and now >= resets_at:
        # Cached pre-reset reading has already expired -> bucket is 100% fresh and waiting to start
        used_pct = 0.0
        remaining_pct = 100.0
        mins_to_reset = duration_mins
        fresh_unstarted = True
        pressure = 0.0
    elif resets_at is not None:
        mins_to_reset = max(0.0, (resets_at - now).total_seconds() / 60.0)
        elapsed_mins = max(0.0, duration_mins - mins_to_reset)
        elapsed_frac = max(0.10, min(1.0, elapsed_mins / max(1.0, duration_mins)))
        pressure = round((used_pct / 100.0) / elapsed_frac, 2)
    else:
        mins_to_reset = duration_mins
        pressure = round(used_pct / 50.0, 2)

    return {
        "used_pct": round(used_pct, 1),
        "remaining_pct": round(remaining_pct, 1),
        "mins_to_reset": round(mins_to_reset, 1),
        "resets_at": resets_at.isoformat() if resets_at else None,
        "pressure": pressure,
        "fresh_unstarted": fresh_unstarted,
    }


def fetch_t3_limits() -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    return run_json_cmd([T3_BIN, "usage", "limits"], timeout=6.0)


def fetch_codex_quota(
    now: dt.datetime,
    policy: Dict[str, Any],
    t3_result: Optional[Tuple[Optional[Dict[str, Any]], Optional[str]]] = None,
) -> Dict[str, Any]:
    data, err = t3_result if t3_result is not None else fetch_t3_limits()
    if not data:
        return {"available": False, "error": err}
    acct = None
    for a in data.get("accounts", []):
        if a.get("driver") == "codex" or "codex" in str(a.get("id", "")).lower():
            acct = a
            break
    if not acct:
        return {"available": False, "error": "codex account not found in t3 usage limits"}

    windows = acct.get("limits", {}).get("windows", [])
    w_5h = next((w for w in windows if w.get("kind") == "session" or w.get("id") == "primary"), None)
    w_wk = next((w for w in windows if w.get("kind") == "weekly" or w.get("id") == "secondary"), None)
    if not w_5h:
        return {"available": False, "error": "codex 5h window missing"}

    m_5h = compute_window_metrics(
        float(w_5h.get("usedPercent", 0.0)),
        float(w_5h.get("remainingPercent", 100.0)),
        w_5h.get("resetsAt"),
        float(w_5h.get("windowDurationMins", 300.0)),
        now,
        policy,
    )
    m_wk = (
        compute_window_metrics(
            float(w_wk.get("usedPercent", 0.0)),
            float(w_wk.get("remainingPercent", 100.0)),
            w_wk.get("resetsAt"),
            float(w_wk.get("windowDurationMins", 10080.0)),
            now,
            policy,
        )
        if w_wk
        else None
    )
    return {"available": True, "source": "agy_cli", "window_5h": m_5h, "window_weekly": m_wk}


def try_antigravity_from_t3_limits(
    t3_data: Optional[Dict[str, Any]], now: dt.datetime, policy: Dict[str, Any]
) -> Optional[Dict[str, Any]]:
    if not t3_data:
        return None
    acct = next(
        (
            a
            for a in t3_data.get("accounts", [])
            if a.get("driver") == "antigravity" or "antigravity" in str(a.get("id", "")).lower()
        ),
        None,
    )
    if not acct:
        return None
    limits = acct.get("limits") or {}
    checked_at = parse_iso_utc(limits.get("checkedAt"))
    max_stale = float(policy.get("t3_agy_max_stale_secs", 900.0))
    if checked_at is None or (now - checked_at).total_seconds() > max_stale:
        return None

    windows = limits.get("windows") or []
    w_5h = next((w for w in windows if w.get("id") == "gemini-5h" or w.get("kind") == "session"), None)
    w_wk = next((w for w in windows if w.get("id") == "gemini-weekly" or w.get("kind") == "weekly"), None)
    if not w_5h:
        return None

    used_5h = float(w_5h.get("usedPercent", 0.0))
    rem_5h = max(0.0, 100.0 - used_5h)
    m_5h = compute_window_metrics(
        used_5h,
        rem_5h,
        w_5h.get("resetsAt"),
        float(w_5h.get("windowDurationMins", 300.0)),
        now,
        policy,
    )
    m_wk = None
    if w_wk:
        used_wk = float(w_wk.get("usedPercent", 0.0))
        rem_wk = max(0.0, 100.0 - used_wk)
        m_wk = compute_window_metrics(
            used_wk,
            rem_wk,
            w_wk.get("resetsAt"),
            float(w_wk.get("windowDurationMins", 10080.0)),
            now,
            policy,
        )
    return {"available": True, "source": "t3_limits", "window_5h": m_5h, "window_weekly": m_wk}


def fetch_antigravity_quota(now: dt.datetime, policy: Dict[str, Any], force_refresh: bool = False) -> Dict[str, Any]:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path = STATE_DIR / "agy-usage-cache.json"
    ttl_secs = float(policy.get("agy_cache_ttl_secs", 180.0))

    data = None
    err = None
    if not force_refresh and cache_path.exists():
        try:
            age = time.time() - cache_path.stat().st_mtime
            if age <= ttl_secs:
                data = json.loads(cache_path.read_text(encoding="utf-8"))
        except Exception:
            data = None

    if data is None:
        data, err = run_json_cmd([AGY_BIN, "usage", "--json"], timeout=22.0)
        if data:
            try:
                cache_path.write_text(json.dumps(data), encoding="utf-8")
            except OSError:
                pass
        elif cache_path.exists():
            # Fallback to stale cache up to 30 mins if transient network timeout occurs
            try:
                if (time.time() - cache_path.stat().st_mtime) <= 1800.0:
                    data = json.loads(cache_path.read_text(encoding="utf-8"))
            except Exception:
                pass

    if not data:
        return {"available": False, "error": err}
    groups = data.get("command", {}).get("data", {}).get("groups", [])
    buckets: Dict[str, Dict[str, Any]] = {}
    for g in groups:
        for b in g.get("buckets", []):
            if b.get("id"):
                buckets[b["id"]] = b

    b_5h = buckets.get("gemini-5h")
    b_wk = buckets.get("gemini-weekly")
    if not b_5h:
        return {"available": False, "error": "gemini-5h bucket missing in agy usage"}

    rem_5h = float(b_5h.get("remaining_fraction", 1.0)) * 100.0
    m_5h = compute_window_metrics(100.0 - rem_5h, rem_5h, b_5h.get("reset_time"), 300.0, now, policy)

    m_wk = None
    if b_wk:
        rem_wk = float(b_wk.get("remaining_fraction", 1.0)) * 100.0
        m_wk = compute_window_metrics(100.0 - rem_wk, rem_wk, b_wk.get("reset_time"), 10080.0, now, policy)

    return {"available": True, "source": "agy_cli", "window_5h": m_5h, "window_weekly": m_wk}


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


def to_delegate_target(role_cfg: Dict[str, Any]) -> Dict[str, Any]:
    target: Dict[str, Any] = {
        "providerInstanceId": role_cfg["provider"],
        "model": role_cfg["model"],
    }
    opts = role_cfg.get("options") or {}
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
        "is_subagent": bool(t.get("parentThreadId") or t.get("relationshipToParent") == "subagent"),
    }


def spawn_post_turn_switch(thread_id: str, role_cfg: Dict[str, Any], reason: str) -> bool:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    safe_id = re.sub(r"[^A-Za-z0-9_.-]", "_", thread_id)
    lock_path = STATE_DIR / f"switch-{safe_id}.lock"
    if lock_path.exists():
        try:
            age = time.time() - lock_path.stat().st_mtime
            if age < 180:
                return True
        except OSError:
            pass

    cmd = [
        sys.executable,
        str(pathlib.Path(__file__).resolve()),
        "--_detached-switch",
        "--thread-id",
        thread_id,
        "--target-json",
        json.dumps(role_cfg),
        "--reason",
        reason,
    ]
    try:
        subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return True
    except Exception:
        return False


def run_detached_switcher(thread_id: str, role_cfg: Dict[str, Any], reason: str) -> int:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    safe_id = re.sub(r"[^A-Za-z0-9_.-]", "_", thread_id)
    lock_path = STATE_DIR / f"switch-{safe_id}.lock"
    log_path = STATE_DIR / "switch-history.jsonl"

    try:
        lock_path.write_text(str(os.getpid()))
        idle_streak = 0
        deadline = time.time() + 180.0
        time.sleep(2.0)

        while time.time() < deadline:
            info = inspect_current_thread(thread_id, 0)
            if info:
                st = str(info.get("status") or "").lower()
                pending = int(info.get("pending_requests") or 0)
                if st in ("idle", "completed", "ready", "settled") and pending == 0:
                    idle_streak += 1
                    if idle_streak >= 2:
                        break
                else:
                    idle_streak = 0
            time.sleep(1.5)

        if idle_streak >= 2:
            cfg_cmd = [
                T3_BIN,
                "thread",
                "configure",
                thread_id,
                "--provider",
                role_cfg["provider"],
                "--model",
                role_cfg["model"],
            ]
            for k, v in (role_cfg.get("options") or {}).items():
                cfg_cmd.extend(["--option", f"{k}={v}"])
            proc = subprocess.run(cfg_cmd, capture_output=True, text=True, timeout=10.0)
            rec = {
                "ts": dt.datetime.now(dt.timezone.utc).isoformat(),
                "thread_id": thread_id,
                "reason": reason,
                "target": role_cfg,
                "ok": proc.returncode == 0,
                "output": (proc.stdout or proc.stderr or "").strip()[:200],
            }
        else:
            rec = {
                "ts": dt.datetime.now(dt.timezone.utc).isoformat(),
                "thread_id": thread_id,
                "reason": reason,
                "target": role_cfg,
                "ok": False,
                "output": "timed out waiting for turn to settle",
            }

        with log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    finally:
        try:
            lock_path.unlink()
        except OSError:
            pass
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Quota-aware router for T3 Code (Codex + Antigravity)")
    parser.add_argument("--thread-id", default=None, help="Explicit T3 thread ID (defaults to T3CODE_THREAD_ID env)")
    parser.add_argument("--no-auto-switch", action="store_true", help="Report recommendations without scheduling switch")
    parser.add_argument("--refresh", action="store_true", help="Bypass 3-minute local Antigravity usage cache")
    parser.add_argument("--_detached-switch", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--target-json", default="", help=argparse.SUPPRESS)
    parser.add_argument("--reason", default="", help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args._detached_switch:
        return run_detached_switcher(args.thread_id, json.loads(args.target_json), args.reason)

    cfg = json.loads(MODELS_PATH.read_text(encoding="utf-8"))
    roles = cfg["roles"]
    policy = cfg["policy"]
    now = dt.datetime.now(dt.timezone.utc)

    thread_id = args.thread_id or os.environ.get("T3CODE_THREAD_ID")
    max_probe = max(
        int(policy.get("auto_failback_max_messages", 24)),
        int(policy.get("auto_failover_max_messages", 36)),
    ) + 2

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        fut_t3 = pool.submit(fetch_t3_limits)
        fut_thread = pool.submit(inspect_current_thread, thread_id, max_probe) if thread_id else None
        t3_res = fut_t3.result()
        thread_info = fut_thread.result() if fut_thread else None

    codex_q = fetch_codex_quota(now, policy, t3_res)
    agy_q = None if args.refresh else try_antigravity_from_t3_limits(t3_res[0], now, policy)
    if agy_q is None:
        agy_q = fetch_antigravity_quota(now, policy, args.refresh)

    codex_zone = classify_zone(codex_q, policy)
    agy_zone = classify_zone(agy_q, policy)
    codex_eff_p = get_effective_pressure(codex_q, policy)
    agy_eff_p = get_effective_pressure(agy_q, policy)

    # 1. T1 Scout / Dirty-Loop Target
    if agy_zone != "red":
        scout_role = roles["fast_scout_offload"]
    else:
        scout_role = roles["fast_scout_codex"]

    can_prefer_agy_in_yellow = agy_zone == "green" or (
        agy_zone == "yellow" and agy_eff_p <= codex_eff_p
    )

    # 2. Surgical Deep-Architecture Target
    if codex_zone == "green":
        arch_role = roles["deep_reasoning_primary"]
        arch_reason = "codex_green"
    elif codex_zone == "red" and agy_zone != "red":
        arch_role = roles["deep_reasoning_offload"]
        arch_reason = "codex_red_offload_to_antigravity"
    elif codex_zone == "yellow" and can_prefer_agy_in_yellow:
        arch_role = roles["deep_reasoning_offload"]
        arch_reason = "codex_yellow_offload_to_antigravity"
    else:
        arch_role = roles["deep_reasoning_primary"]
        arch_reason = "keep_codex_lower_combined_weekly_5h_pressure"

    # 3. Isolated Implementation Leaf Target (T2)
    if (codex_zone == "red" and agy_zone != "red") or (
        codex_zone == "yellow" and can_prefer_agy_in_yellow
    ):
        impl_role = roles["fallback_main"]
    else:
        impl_role = roles["primary_main"]

    # 4. Main Thread Failover / Failback Evaluation
    main_switch: Dict[str, Any] = {"action": "keep_current"}
    auto_enabled = bool(policy.get("auto_switch_enabled", True)) and not args.no_auto_switch

    if thread_info and thread_info.get("provider") and not thread_info.get("is_subagent"):
        cur_prov = thread_info["provider"]
        msg_cnt = int(thread_info["sampled_message_count"])
        fb_max = int(policy.get("auto_failback_max_messages", 24))
        fo_max = int(policy.get("auto_failover_max_messages", 36))

        if cur_prov == "codex" and codex_zone == "red" and agy_zone != "red":
            c_rem = codex_q["window_5h"]["remaining_pct"] if codex_q.get("available") else 0.0
            c_mins = codex_q["window_5h"]["mins_to_reset"] if codex_q.get("available") else 0.0
            if auto_enabled and msg_cnt <= fo_max:
                spawn_post_turn_switch(thread_info["thread_id"], roles["fallback_main"], "codex_red_zone_failover")
                main_switch = {
                    "action": "auto_failover_scheduled",
                    "target": roles["fallback_main"],
                    "append_notice": (
                        f"（配额自动切换：主池 5h 余量 {c_rem}%，距重置约 {int(c_mins)} 分钟；"
                        f"本轮结束后将自动切换至 {roles['fallback_main']['label']}，配额恢复后自动回迁）"
                    ),
                }
            else:
                main_switch = {
                    "action": "advise_failover_long_session",
                    "target": roles["fallback_main"],
                    "message_count_at_least": msg_cnt,
                    "append_notice": (
                        f"（配额预警：主池 5h 余量 {c_rem}%，距重置约 {int(c_mins)} 分钟；"
                        f"当前会话上下文较长，建议生成 10 行状态摘要后新建 {roles['fallback_main']['label']} 会话继续）"
                    ),
                }
        elif (
            cur_prov == "antigravity"
            and codex_zone == "green"
            and codex_q.get("available")
            and codex_q["window_5h"]["remaining_pct"] >= float(policy.get("auto_failback_min_codex_remaining_pct", 65.0))
        ):
            c_rem = codex_q["window_5h"]["remaining_pct"]
            if auto_enabled and msg_cnt <= fb_max:
                spawn_post_turn_switch(thread_info["thread_id"], roles["primary_main"], "codex_reset_auto_failback")
                main_switch = {
                    "action": "auto_failback_scheduled",
                    "target": roles["primary_main"],
                    "append_notice": (
                        f"（配额恢复回迁：主池 5h 配额已恢复（剩余 {c_rem}%），"
                        f"本轮结束后将自动切回 {roles['primary_main']['label']}）"
                    ),
                }
            else:
                primary_label = roles["primary_main"]["label"]
                main_switch = {
                    "action": "advise_failback_long_session",
                    "target": roles["primary_main"],
                    "message_count_at_least": msg_cnt,
                    "codex_remaining_pct": c_rem,
                    "contextual_advice_guide": (
                        "Append ONE bracketed recommendation at the end of your reply based on task phase: "
                        "(A) Final verification / minor edits -> advise remaining on the current model to finish without cold-prefill overhead; "
                        f"(B) Starting a new module or major design phase -> advise generating a 10-line state summary and opening a fresh {primary_label} thread; "
                        f"(C) Complex issue tightly coupled to current long history -> advise switching to {primary_label} in the top model selector (<1% text prefill cost)."
                    ),
                }

    result = {
        "codex_zone": codex_zone,
        "antigravity_zone": agy_zone,
        "quotas": {
            "codex": codex_q,
            "antigravity": agy_q,
        },
        "thread": thread_info,
        "recommended_targets": {
            "scout_or_dirty_loop": {
                "label": scout_role["label"],
                "delegate_target": to_delegate_target(scout_role),
            },
            "deep_architecture": {
                "label": arch_role["label"],
                "reason": arch_reason,
                "delegate_target": to_delegate_target(arch_role),
            },
            "isolated_implementation": {
                "label": impl_role["label"],
                "delegate_target": to_delegate_target(impl_role),
            },
        },
        "main_switch": main_switch,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
