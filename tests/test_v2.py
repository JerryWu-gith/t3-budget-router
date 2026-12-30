import datetime as dt
import json
import pathlib
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import budget as b
import kimi
import usage_report

CFG = json.loads(b.MODELS_PATH.read_text())
P = CFG["policy"]
NOW = dt.datetime.now(dt.timezone.utc)
INFO = dict(provider="codex", model="astra", thread_id="test", sampled_message_count=3,
            run_id="one", pending_requests=0, status="completed")


def q(left, week=90):
    if left is None:
        return {"available": False}
    def make(pct, minutes):
        return b.window(100-pct, (NOW+dt.timedelta(minutes=minutes/2)).isoformat(), minutes, NOW)
    return dict(available=True, checked_at=1000, window_5h=make(left, 300), window_weekly=make(week, 10080))


class Routing(unittest.TestCase):
    def test_matrix(self):
        for c in [None, 0, 5, 12, 40, 90]:
            for g in [None, 0, 5, 12, 40, 90]:
                for ready in (False, True):
                    result = b.route(CFG, q(c), q(g), ready)
                    self.assertNotIn("high", json.dumps(result).lower())
                    for slot, item in result.items():
                        if item["action"] == "delegate":
                            provider = item["delegate_target"]["providerInstanceId"]
                            self.assertGreater((c if provider == "codex" else g) or 0, 12)
                        if item["action"] == "kimi":
                            self.assertTrue(ready and slot in ("light", "scout_or_dirty_loop"))

    def test_helium_first(self):
        for codex in (0, 40, 95):
            for gemini in (40, 95):
                for ready in (False, True):
                    targets = b.route(CFG, q(codex), q(gemini), ready)
                    for slot in ("light", "scout_or_dirty_loop"):
                        self.assertEqual(targets[slot]["delegate_target"]["model"], "gemini-helium-medium")

    def test_helium_reserve(self):
        for gemini in (q(25), q(90, 20), q(None)):
            targets = b.route(CFG, q(90), gemini, True)
            self.assertEqual(targets["light"]["delegate_target"]["model"], "gpt-6-luna")
            self.assertEqual(targets["scout_or_dirty_loop"]["action"], "kimi")
        targets = b.route(CFG, q(90), q(80), True, risk=True)
        self.assertEqual(targets["light"]["delegate_target"]["model"], "gemini-helium-medium")
        self.assertEqual(targets["scout_or_dirty_loop"]["action"], "kimi")

    def test_both_empty(self):
        r = b.route(CFG, q(0), q(0), True)
        self.assertEqual(r["light"]["action"], "kimi")
        self.assertEqual(r["deep_architecture"]["action"], "unavailable")

    def test_reserve(self):
        self.assertEqual(b.route(CFG, q(80), q(99, 11), True)["scout_or_dirty_loop"]["action"], "kimi")
        self.assertEqual(b.route(CFG, q(90), q(95), True)["scout_or_dirty_loop"]["action"], "delegate")

    def test_medium(self):
        self.assertEqual(b.route(CFG, q(0), q(90), True)["deep_architecture"]["delegate_target"]["model"], "gemini-4-carbon-medium")

    def test_expired(self):
        with self.assertRaises(ValueError):
            b.window(99, NOW.isoformat(), 300, NOW)

    def test_buckets(self):
        limits = dict(checkedAt=NOW.isoformat(), windows=[
            dict(id="3p-5h", kind="session", usedPercent=0),
            dict(id="gemini-5h", kind="session", usedPercent=100),
            dict(id="gemini-weekly", usedPercent=25)])
        data = dict(accounts=[dict(driver="antigravity", limits=limits)])
        self.assertEqual(b.from_t3(data, "antigravity", NOW, P)["window_5h"]["remaining_pct"], 0)
        with self.assertRaises(ValueError):
            b.from_t3(data, "antigravity", NOW+dt.timedelta(hours=1), P)

    def test_no_unknown(self):
        self.assertIsNone(b.switch_plan(INFO, q(0), q(None), CFG))

    def test_failback(self):
        self.assertEqual(b.switch_plan(dict(INFO, provider="antigravity"), q(90), q(40), CFG)[0], "failback")

    def test_emergency_return(self):
        self.assertEqual(b.switch_plan(dict(INFO,provider="antigravity"), q(40), q(0), CFG)[0], "failback")

    def test_long(self):
        self.assertTrue(b.decision(dict(INFO, context_tokens=90000), CFG, q(0), q(80), False)["action"].startswith("advise"))

    def test_dry(self):
        self.assertEqual(b.decision(INFO, CFG, q(0), q(90), True)["action"], "manual_only")

    def test_spawn_failed(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(b, "STATE_DIR", pathlib.Path(temp)), patch.object(b.subprocess,"Popen",side_effect=OSError):
            self.assertEqual(b.decision(INFO, CFG, q(0), q(90), False)["action"], "switch_failed")

    def test_switch(self):
        target = CFG["roles"]["fallback_main"]
        after = dict(INFO, provider=target["provider"], model=target["model"])
        for last, expected in [(INFO, "verified"), (dict(INFO, run_id="new"), "cancelled"), (dict(INFO, pending_requests=1), "cancelled")]:
            with patch.object(b, "inspect_current_thread", side_effect=[INFO, INFO, last, after]), patch.object(b, "quotas", return_value=(q(0),q(90))), patch.object(b.time,"sleep"), patch.object(b.subprocess, "run") as run:
                run.return_value.returncode = 0
                self.assertEqual(b.worker(CFG, INFO, ("failover","fallback_main")), expected)
                self.assertEqual(run.called, expected == "verified")

    def test_forecast(self):
        with sqlite3.connect(":memory:") as db:
            b.forecast(db, "c", q(95), 300)
            self.assertTrue(b.forecast(db, "c", dict(q(75), checked_at=1600), 300)["at_risk"])

    def test_report(self):
        row = ("a", "id", "m", [1000,0,0,1,2,0,3])
        self.assertEqual(usage_report.aggregate([row,row], {"a"}, 0,2)["t3/m/a"]["requests"],1)


class Kimi(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name).resolve()
        state = patch.object(kimi, "STATE", self.root/"state")
        state.start()
        self.addCleanup(state.stop)
        self.cfg = dict(CFG["kimi"], enabled=True)

    def test_limits(self):
        self.assertTrue(kimi.capacity(self.cfg, 1.5))
        self.assertFalse(kimi.capacity(self.cfg, .6))
        self.assertFalse(kimi.capacity(dict(self.cfg, monthly_cny=1.6), .2))

    def test_files(self):
        f = self.root/"code.py"
        f.write_text("demo test\ndemo token=abcdef\n")
        (self.root/"outside.py").symlink_to(b.MODELS_PATH)
        (self.root/".env").write_text("demo test")
        with patch.object(pathlib.Path,"cwd",return_value=self.root):
            self.assertEqual(kimi.excerpts([f],"demo",200), ["code.py:1: demo test"])
            for path in (self.root/".env",self.root/"outside.py"):
                with self.assertRaises(ValueError):
                    kimi.excerpts([path],"demo",200)

    def test_disabled(self):
        with patch.object(kimi,"request") as call, self.assertRaises(ValueError):
            kimi.summarize(dict(self.cfg,enabled=False),["a"],"a")
        call.assert_not_called()

    def test_cap(self):
        with patch.object(kimi,"key",return_value="x"), patch.object(kimi,"request",return_value={"choices":[{"message":{"content":"ok\n"*60}}]}):
            self.assertEqual(len(kimi.summarize(self.cfg, ["hi"],"hi")["report"].splitlines()),39)

    def test_no_retry(self):
        with patch.object(kimi,"key",return_value="x"), patch.object(kimi,"request",side_effect=TimeoutError) as call, self.assertRaises(TimeoutError):
            kimi.summarize(self.cfg, ["hi"],"hi")
        call.assert_called_once()
