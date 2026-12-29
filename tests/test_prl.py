"""Exercise the distributed CLI from a clean directory with an empty home."""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from test_initialize import answers, ROOT


def save(p, value):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def load(p):
    return json.loads(p.read_text(encoding="utf-8"))


def action(name="sample"):
    return dict(name=name, action="make a draft", expected="three examples")


def patterns():
    return dict(confirmed=True, patterns=[dict(confirmed=True, trigger="选课",
                principle="能上手", prediction="先举例", exception="安全优先", evidence="用户举例确认")])


class FreshInstall(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.repo = self.home / "项目 root"
        shutil.copytree(ROOT, self.repo, ignore=shutil.ignore_patterns(
            ".git", ".pgh", "runtime", ".workbuddy", "tests", "__pycache__"))
        self.private = self.repo / ".pgh"
        self.db = self.home / ".workbuddy" / "workbuddy.db"
        self.db.parent.mkdir()
        self.ws = self.repo / "runtime/workspace"
        self.mem = self.ws / "MEMORY"
        self.board = self.ws / "00 Focus Zone/PRL"
        self.env = dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home), TZ="UTC")
        self.call("scripts/initialize.py", "--answers-file", self.file(answers()))
        self.today = date.fromisoformat(self.prl("status")["today"])
        self.d = self.today-timedelta(days=1)

    def file(self, data):
        p = self.private/"test.json"
        save(p, data)
        return str(p)

    def call(self, *args, fail=False):
        out = subprocess.run([sys.executable, *args], cwd=self.repo, env=self.env,
                             capture_output=True, text=True, encoding="utf-8")
        if fail:
            self.assertNotEqual(out.returncode, 0, out.stdout)
            self.assertNotIn("Traceback", out.stderr)
            return out.stderr
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def prl(self, *args, **kw):
        return self.call("scripts/prl.py", *args, **kw)

    def start(self, *tasks):
        self.prl("start", self.file(dict(confirmed=True, goal="teach", month="test",
                                       tasks=list(tasks) or [action()])))

    def test_cognition_is_confirmed_context_with_exception(self):
        original = (self.ws/"USER/USER.md").read_bytes()
        data = patterns()
        data["patterns"][0]["confirmed"] = False
        self.prl("profile", self.file(data), fail=True)
        self.assertEqual(original, (self.ws/"USER/USER.md").read_bytes())
        self.prl("profile", self.file(patterns()))
        self.prl("profile", self.file(patterns()), fail=True)
        hook = subprocess.run([sys.executable, ".codebuddy/hooks/runtime_context.py",
                               "--event", "SessionStart"], cwd=self.repo,
                              input="{}", env=dict(self.env, CODEBUDDY_PROJECT_DIR=str(self.repo)),
                              capture_output=True, text=True, check=True)
        for phrase in ("选课", "能上手", "先举例", "安全优先", "用户举例确认"):
            self.assertIn(phrase, hook.stdout)
        self.assertEqual((ROOT/"workspace/USER/USER.md").read_bytes(),
                         (self.repo/"workspace/USER/USER.md").read_bytes())

    def test_empty_day_requires_confirmation(self):
        raw = dict(confirmed=True, tasks=[], goal="learn", month="practice")
        self.prl("start", self.file(raw), fail=True)
        self.prl("start", self.file(dict(raw, empty_confirmed=True)))
        self.assertEqual(load(self.board/"today.json")["actions"], [])
        self.assertTrue(self.prl("status")["board_ready"])
        self.assertIsNone(self.prl("status")["target"])
        self.prl("begin", "--date", str(self.today), fail=True)

    def test_real_actions_approval_and_regeneration(self):
        x = dict(action(), expected="</script><script>alert(1)</script>")
        self.start(x, dict(action("team"), owner="partner"), action("pause"),
                   dict(action("later"), date=str(self.today+timedelta(days=1))))
        self.assertNotIn(x["expected"], (self.board/"today.html").read_text())
        self.assertEqual(len(load(self.board/"today.json")["actions"]), 3)
        batch = dict(confirmed=True, revision=1, changes=[
            dict(op="update", id="1", status="完成", evidence="reviewer accepted"),
            dict(op="update", id="3", status="搁置", evidence="user requested")])
        self.prl("change", self.file(dict(batch, confirmed=False, source="review")), fail=True)
        self.assertEqual(self.prl("status")["revision"], 1)
        self.prl("change", self.file(batch))
        self.prl("change", self.file(batch), fail=True)
        data = load(self.board/"today.json")
        self.assertEqual([t["name"] for t in data["actions"]], ["team"])
        self.assertEqual(len(data["planned"]), 3)
        self.assertEqual(len(data["briefing"]), 5)
        (self.board/"today.md").write_text("stale")
        self.assertFalse(self.prl("status")["board_ready"])
        self.prl("board")
        self.assertTrue(self.prl("status")["board_ready"])

    def test_priority_capacity_and_self_directed_reservation(self):
        self.start(*(dict(action(str(i)), priority="外部时点") for i in range(13)),
                   dict(action("study"), priority="自驱推进"))
        data = load(self.board/"today.json")
        self.assertEqual(len(data["actions"]), 12)
        self.assertIn("study", data["briefing"]["今天你的优先级"][4])
        self.assertIn("超出容量", data["issues"][0])

    def test_rule_needs_execution_and_due_date(self):
        self.start()
        op = dict(op="propose", rule="send preview", prediction="one fewer revision",
                  due=str(self.today+timedelta(days=1)), evidence="two reworks")
        self.prl("change", self.file(dict(revision=1, source="review", changes=[op])))
        adopt = dict(op="adopt", id="R-1", task=action("preview"), evidence="approved")
        self.prl("change", self.file(dict(revision=2, confirmed=True, changes=[adopt])))
        trial = dict(op="evaluate", id="R-1", outcome="命中", evidence="insufficient")
        self.prl("change", self.file(dict(revision=3, source="review", changes=[trial])), fail=True)
        self.assertEqual(len(load(self.board/"today.json")["actions"]), 2)

    def native(self):
        cfg = self.prl("schedule")
        now = datetime.now(timezone.utc)
        due = now.replace(hour=4, minute=30, second=0, microsecond=0)
        if due <= now:
            due += timedelta(days=1)
        with sqlite3.connect(self.db) as db:
            db.executescript("""
            CREATE TABLE automations(id, name, prompt, status, schedule_type, rrule,
                cwds, owner_user_id, owner_status, workspace_scope, deleted_at,
                valid_until, valid_from, next_run_at);
            CREATE TABLE automation_runs(automation_id, metadata_json, runs_json,
                result_success,created_at);
            CREATE TABLE sessions(id,cwd,user_id,is_background_automation,transport,deleted_at);
            """)
            db.execute("INSERT INTO automations VALUES (?,?,?,?,?,?,?,?,?,?,NULL,NULL,NULL,?)",
                       ("task",cfg["name"],cfg["prompt"],"ACTIVE","recurring",cfg["rrule"],
                        json.dumps([str(self.repo)]),"account","confirmed","workspace",int(due.timestamp()*1000)))

    def complete(self, fail=False):
        return self.call("scripts/initialize.py", "--complete", "--automation-id", "task", fail=fail)

    def test_rejects_bogus_schedule_even_after_onboarding(self):
        self.prl("profile", self.file(dict(confirmed=True, defer=True, patterns=[])))
        self.start()
        self.complete(fail=True)
        self.native()
        for field, value in [("status", "PAUSED"), ("rrule","FREQ=WEEKLY"),
                             ("prompt","unrelated"), ("cwds","[]"), ("owner_status","unassigned"),
                             ("next_run_at", 1), ("next_run_at", None), ("workspace_scope","cloud")]:
            with sqlite3.connect(self.db) as db:
                original = db.execute("SELECT "+field+" FROM automations").fetchone()[0]
                db.execute("UPDATE automations SET "+field+"=?", (value,))
            self.complete(fail=True)
            with sqlite3.connect(self.db) as db:
                db.execute("UPDATE automations SET "+field+"=?", (original,))
        before = self.db.read_bytes()
        check = self.complete()
        self.assertEqual(check["schedule_status"], "ACTIVE_VERIFIED")
        self.assertEqual(check["run_status"], "PENDING")
        self.assertEqual(self.db.read_bytes(), before)
        with sqlite3.connect(self.db) as db:
            db.execute("INSERT INTO automations SELECT * FROM automations")
        self.assertIn("2 条", self.complete(fail=True))

    def past(self, d):
        # Model a first-use date without adding a production clock override.
        self.start(action(), action("pending"), dict(action("today"), date=str(self.today)))
        obj = load(self.private/"loop.json")
        obj["start"] = str(d)
        for t in obj["tasks"][:2]:
            t.update(date=str(d), origin=str(d))
        save(self.private/"loop.json", obj)
        self.call("-c", "import sys;sys.path.insert(0,'scripts');import prl;"
                  "prl.render(prl.load_loop(), '"+str(d)+"', prl.RANK,False);print(1)")
        self.assertEqual(self.prl("status")["target"], str(d))
        self.prl("begin","--date",str(d))
        self.prl("begin","--date",str(d),fail=True)
        self.prl("change",self.file(dict(revision=1, source="review", changes=[
            dict(op="update",id="1",status="完成",evidence="approved by reviewer")])),
            "--date",str(d))
        self.prl("review","--date",str(d))
        result = load(self.private/"loop.json")["reviews"][str(d)]["results"]
        self.assertEqual([t["status"] for t in result], ["完成","待核"])

    def prepare_commit(self, d):
        sessions = self.db.parent/"projects"
        sessions.mkdir()
        bundle = self.repo/"runtime/dream-bundles"/str(d)
        self.call(".codebuddy/skills/daily-dream/scripts/extract_daily_transcripts.py",
                  "--date", str(d), "--project-root", ".", "--output-dir", str(bundle))
        save(self.mem/"phase_a_receipt.json", dict(logical_date=str(d),status="COMPLETED",messages=0))
        anchor = "### daily "+str(d)
        (self.mem/"MEMORY_LOG.md").write_text(anchor, encoding="utf-8")
        save(self.mem/"phase_b_receipts"/(str(d)+".json"),dict(logical_date=str(d),
             status="COMPLETED",audit="PASS",log_anchor=anchor,weekly="COMPLETED",monthly="COMPLETED"))

    def test_zero_input_night_to_scheduled_result(self):
        self.prl("profile",self.file(patterns()))
        self.native()
        self.past(self.d)
        self.complete()
        data = load(self.board/"today.json")
        self.assertEqual([a["name"] for a in data["actions"]], ["today"])
        self.assertIn("pending", data["pending"][0])
        self.prl("commit","--date",str(self.d),fail=True)
        self.assertTrue(self.prl("status")["board_ready"])
        self.prepare_commit(self.d)
        before = time.time()*1000 - 200
        self.prl("commit","--date",str(self.d))
        self.prl("commit","--date",str(self.d))
        self.assertIsNone(self.prl("status")["target"])
        meta = dict(runKind="manual",resultState="delivered",conversationId="session")
        run = dict(cwd=str(self.repo)+"/../"+self.repo.name,success=True,conversationId="session",
                   startedAt=before,finishedAt=time.time()*1000+200)
        with sqlite3.connect(self.db) as db:
            db.execute("INSERT INTO sessions VALUES ('session',?,'account',1,'local',NULL)",(str(self.repo),))
            db.execute("INSERT INTO automation_runs VALUES ('task',?,?,1,1)",
                       (json.dumps(meta),json.dumps([run])))
        self.assertEqual(self.prl("status")["run_status"], "PENDING")
        meta["runKind"]="scheduled"
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE automation_runs SET metadata_json=?", (json.dumps(meta),))
        x = self.prl("status")
        self.assertEqual(x["run_status"], "VERIFIED", x)
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE sessions SET user_id='another'")
        self.assertNotEqual(self.prl("status")["run_status"], "VERIFIED")

    def test_sunday_month_rollover_and_missing_branch(self):
        self.native()
        d = date(2025,2,2)
        self.past(d)
        self.assertTrue(self.prl("status")["month_end"])
        self.assertTrue((self.board/"reviews/2025-W05.md").is_file())
        self.assertTrue((self.board/"reviews/2025-01.md").is_file())
        self.prepare_commit(d)
        receipt = self.mem/"phase_b_receipts"/(str(d)+".json")
        b = load(receipt)
        save(receipt, dict(b, monthly="PENDING"))
        self.assertIn("monthly",self.prl("commit","--date",str(d),fail=True))
        save(receipt,b)
        self.prl("commit","--date",str(d))
        self.assertEqual(self.prl("status")["target"],"2025-02-03")
        self.assertEqual(load(self.board/"today.json")["date"],str(self.today))


class Boundary(unittest.TestCase):
    def test_iana_day(self):
        sys.path.insert(0,str(ROOT/"scripts"))
        from initialize import logical_day
        config = dict(timezone="Asia/Shanghai",boundary_hour=4)
        for minute, expected in [(59,date(2026,12,31)), (60,date(2027,1,1))]:
            moment = datetime(2026,12,31,19,tzinfo=timezone.utc)+timedelta(minutes=minute)
            self.assertEqual(logical_day(config,moment),expected)
