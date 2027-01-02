# -*- coding: utf-8 -*-
"""记忆归并与定时任务测试。全程用临时数据根，不碰真实记忆。"""
import datetime
import json
import os
import sys
import tempfile
import unittest

_TMP = tempfile.mkdtemp(prefix="nyh-ms-")
os.environ["NYH_HOME"] = _TMP
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from nyh import config, merge, sched  # noqa: E402

config.ensure_dirs()
if not (config.SOUL_DIR / "SOUL.md").exists():
    (config.SOUL_DIR / "SOUL.md").write_text("# 测试人格\n", encoding="utf-8")


def reset_home():
    for p in list(config.MEMORY_DIR.rglob("*")):
        if p.is_file():
            p.unlink()


class TestParse(unittest.TestCase):
    def test_with_source(self):
        got = merge.parse_line("- 10:00 [项目] 灿宝要接 QQ  (cli)")
        self.assertEqual(got, ("10:00", "项目", "灿宝要接 QQ", "cli"))

    def test_without_source(self):
        got = merge.parse_line("- 10:00 [杂记] 随手记一句")
        self.assertEqual(got[2], "随手记一句")
        self.assertEqual(got[3], "")

    def test_malformed(self):
        self.assertIsNone(merge.parse_line("随便一行不是条目"))
        self.assertIsNone(merge.parse_line("- [项目] 没时间"))


class TestMerge(unittest.TestCase):
    def setUp(self):
        reset_home()
        (config.MEMORY_DIR / "MEMORY.md").write_text(
            "# MEMORY.md\n\n## 人物\n\n- 灿宝\n", encoding="utf-8")
        config.INBOX_DIR.mkdir(parents=True, exist_ok=True)
        (config.INBOX_DIR / "2026-11-28.md").write_text(
            "# 2026-11-28 收件箱\n\n"
            "- 10:00 [项目] 灿宝要接 QQ  (cli)\n"
            "- 11:00 [项目] 灿宝要接 QQ  (qq)\n"
            "- 12:00 [健康] 父亲复查  (qq)\n"
            "- 这行不是条目\n", encoding="utf-8")

    def test_first_merge(self):
        st = merge.merge(log=lambda s: None)
        self.assertEqual(st["added"], 2)
        self.assertEqual(st["dup"], 1)
        proj = config.MEMORY_DIR / "refs" / "topics" / "项目.md"
        self.assertTrue(proj.exists())
        body = proj.read_text(encoding="utf-8")
        self.assertEqual(body.count("灿宝要接 QQ"), 1)
        self.assertIn("2026-11-28 10:00", body)
        health = config.MEMORY_DIR / "refs" / "topics" / "健康.md"
        self.assertTrue(health.exists())

    def test_inbox_marked(self):
        merge.merge(log=lambda s: None)
        text = (config.INBOX_DIR / "2026-11-28.md").read_text(encoding="utf-8")
        self.assertEqual(text.count("[✓]"), 3)
        self.assertNotIn("这行不是条目 [✓]", text)

    def test_second_merge_no_dup(self):
        merge.merge(log=lambda s: None)
        st = merge.merge(log=lambda s: None)
        self.assertEqual(st["lines"], 0)
        self.assertEqual(st["added"], 0)

    def test_index_pointer_added(self):
        merge.merge(log=lambda s: None)
        mem = (config.MEMORY_DIR / "MEMORY.md").read_text(encoding="utf-8")
        self.assertIn("## 自动归并主题", mem)
        self.assertIn("refs/topics/项目.md", mem)
        self.assertNotIn("refs/topics/健康.md", mem) if False else None
        self.assertIn("refs/topics/健康.md", mem)
        # 二次归并不重复加指针
        merge.merge(log=lambda s: None)
        self.assertEqual(mem.count("refs/topics/项目.md"),
                         (config.MEMORY_DIR / "MEMORY.md").read_text(encoding="utf-8").count("refs/topics/项目.md"))


class TestCron(unittest.TestCase):
    def test_exact_minute(self):
        self.assertTrue(sched.match("0 12 * * *", datetime.datetime(2026, 11, 28, 12, 0)))
        self.assertFalse(sched.match("0 12 * * *", datetime.datetime(2026, 11, 28, 12, 1)))

    def test_step(self):
        self.assertTrue(sched.match("*/5 * * * *", datetime.datetime(2026, 11, 28, 12, 0)))
        self.assertTrue(sched.match("*/5 * * * *", datetime.datetime(2026, 11, 28, 12, 10)))
        self.assertFalse(sched.match("*/5 * * * *", datetime.datetime(2026, 11, 28, 12, 7)))

    def test_list(self):
        self.assertTrue(sched.match("0 12,20 * * *", datetime.datetime(2026, 11, 28, 20, 0)))
        self.assertFalse(sched.match("0 12,20 * * *", datetime.datetime(2026, 11, 28, 13, 0)))

    def test_sunday(self):
        # 2026-11-29 是周日；cron 里 0 和 7 都表示周日
        d = datetime.datetime(2026, 11, 29, 9, 0)
        self.assertTrue(sched.match("0 9 * * 0", d))
        self.assertTrue(sched.match("0 9 * * 7", d))
        self.assertFalse(sched.match("0 9 * * 1", d))

    def test_weekday(self):
        d = datetime.datetime(2026, 11, 28, 9, 0)  # 周六
        self.assertTrue(sched.match("0 9 * * 6", d))
        self.assertFalse(sched.match("0 9 * * 0", d))

    def test_bad_expr(self):
        self.assertFalse(sched.match("not a cron", datetime.datetime.now()))


class TestDueDedup(unittest.TestCase):
    def setUp(self):
        reset_home()
        (config.HOME / "jobs.json").write_text(json.dumps([
            {"id": "m", "cron": "0 12 * * *", "type": "builtin", "task": "merge", "enabled": True},
            {"id": "off", "cron": "0 12 * * *", "type": "builtin", "task": "index", "enabled": False},
        ]), encoding="utf-8")
        (config.HOME / "jobs_state.json").unlink(missing_ok=True)

    def test_interrupted_task_is_not_automatically_replayed(self):
        state = {"m": {"last_fired": "2026-11-28 12:00", "last_status": "running"}}
        (config.HOME / "jobs_state.json").write_text(json.dumps(state), encoding="utf-8")
        s = sched.Scheduler(log=lambda x: None)
        self.assertEqual(s.state["m"]["last_status"], "interrupted")
        self.assertIn("未自动重跑", s.state["m"]["last_error"])
        self.assertEqual(s.due(datetime.datetime(2026, 11, 28, 12, 0)), [])

    def test_claim_is_atomic_per_minute(self):
        s = sched.Scheduler(log=lambda x: None)
        now = datetime.datetime(2026, 11, 28, 12, 0)
        self.assertTrue(s._claim("m", now))
        self.assertFalse(s._claim("m", now))
        self.assertEqual(s.state["m"]["last_status"], "running")

    def test_same_minute_once(self):
        s = sched.Scheduler(log=lambda x: None)
        now = datetime.datetime(2026, 11, 28, 12, 0)
        self.assertEqual([j["id"] for j in s.due(now)], ["m"])
        self.assertEqual([j["id"] for j in s.tick(now)], ["m"])
        self.assertEqual(s.due(now), [])

    def test_disabled_skipped(self):
        s = sched.Scheduler(log=lambda x: None)
        ids = [j["id"] for j in s.due(datetime.datetime(2026, 11, 28, 12, 0))]
        self.assertNotIn("off", ids)


class TestBuiltinRun(unittest.TestCase):
    def setUp(self):
        reset_home()
        config.INBOX_DIR.mkdir(parents=True, exist_ok=True)
        (config.INBOX_DIR / "2026-11-28.md").write_text(
            "# inbox\n\n- 09:00 [测试] 一条要归并的记录\n", encoding="utf-8")

    def test_merge_builtin(self):
        s = sched.Scheduler(log=lambda x: None)
        s.run_job({"id": "m", "type": "builtin", "task": "merge"})
        st = s.state["m"]
        self.assertEqual(st["last_status"], "ok")
        proj = config.MEMORY_DIR / "refs" / "topics" / "测试.md"
        self.assertTrue(proj.exists())
        self.assertIn("一条要归并的记录", proj.read_text(encoding="utf-8"))

    def test_unknown_builtin(self):
        s = sched.Scheduler(log=lambda x: None)
        s.run_job({"id": "x", "type": "builtin", "task": "nope"})
        self.assertEqual(s.state["x"]["last_status"], "error")
        self.assertIn("未知内置任务", s.state["x"]["last_error"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
