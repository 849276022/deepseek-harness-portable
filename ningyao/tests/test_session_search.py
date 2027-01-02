# -*- coding: utf-8 -*-
"""Cross-session search tests; all fixtures live in a temporary NYH_HOME."""
import json
import os
import pathlib
import sys
import tempfile
import unittest

os.environ["NYH_HOME"] = tempfile.mkdtemp(prefix="nyh-session-search-")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from nyh import config, tools  # noqa: E402

config.ensure_dirs()


class SessionSearchTests(unittest.TestCase):
    def setUp(self):
        for p in config.SESSION_DIR.glob("*.jsonl"):
            p.unlink()

    def write_session(self, sid, records):
        p = config.SESSION_DIR / f"{sid}.jsonl"
        p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", encoding="utf-8")
        return p

    def test_searches_body_not_only_title(self):
        self.write_session("20270101-010101", [
            {"role": "user", "content": "普通标题", "ts": "2027-01-01T01:00:00"},
            {"role": "assistant", "content": "我们决定把跨会话全文检索接入 harness", "ts": "2027-01-01T01:01:00"},
        ])
        out = tools.execute("session_search", {"query": "全文检索"})
        self.assertIn("20270101-010101", out)
        self.assertIn("跨会话全文检索", out)

    def test_ranks_phrase_and_limits(self):
        self.write_session("20270101-010101", [
            {"role": "user", "content": "alpha beta 一起出现", "ts": "2027-01-01T01:00:00"},
        ])
        self.write_session("20270101-020202", [
            {"role": "user", "content": "alpha 单独出现", "ts": "2027-01-01T02:00:00"},
        ])
        out = tools.execute("session_search", {"query": "alpha beta", "limit": 1})
        self.assertIn("命中 1 条", out)
        self.assertIn("20270101-010101", out)

    def test_ignores_tool_records_and_malformed_json(self):
        p = config.SESSION_DIR / "20270101-030303.jsonl"
        p.write_text("not-json\n" + json.dumps({"role": "tool", "content": "needle"}) + "\n" +
                      json.dumps({"role": "user", "content": "ordinary"}) + "\n", encoding="utf-8")
        out = tools.execute("session_search", {"query": "needle"})
        self.assertIn("没有命中", out)

    def test_empty_query_and_tool_registration(self):
        self.assertIn("不能为空", tools.execute("session_search", {"query": "   "}))
        self.assertIn("session_search", tools.DISPATCH)
        self.assertIn("session_search", [x["function"]["name"] for x in tools.SCHEMAS])

    def test_limit_is_bounded_and_bad_file_is_skipped(self):
        self.write_session("20270101-010101", [{"role": "user", "content": "needle", "ts": "2027-01-01"}])
        (config.SESSION_DIR / "broken.jsonl").write_text("{broken\n", encoding="utf-8")
        out = tools.execute("session_search", {"query": "needle", "limit": 1000})
        self.assertIn("命中 1 条", out)
        self.assertIn("20270101-010101", out)


if __name__ == "__main__":
    unittest.main()
