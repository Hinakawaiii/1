import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "sqlite_lens_mcp.py")


class SqliteLensTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = os.path.join(self.tmp, "demo.db")
        conn = sqlite3.connect(self.db)
        conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT, role TEXT)")
        for i in range(10):
            conn.execute("INSERT INTO users (name, role) VALUES (?, ?)", (f"u{i}", "admin" if i == 0 else "user"))
        conn.commit()
        conn.close()

        self.jsonl = os.path.join(self.tmp, "events.jsonl")
        with open(self.jsonl, "w", encoding="utf-8") as f:
            f.write(json.dumps({"ts": 1, "event": "start", "ok": True}) + "\n")
            f.write(json.dumps({"ts": 2, "event": "done", "count": 5}) + "\n")
            f.write("not-json\n")

    def mcp_call(self, name, arguments):
        env = dict(os.environ, PLUGIN_ROOT=ROOT)
        msgs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": name, "arguments": arguments}},
        ]
        p = subprocess.run([sys.executable, "-B", SCRIPT],
                           input="\n".join(json.dumps(m) for m in msgs) + "\n",
                           capture_output=True, text=True, env=env, cwd=self.tmp)
        self.assertEqual(p.returncode, 0, p.stderr)
        resps = [json.loads(l) for l in p.stdout.splitlines() if l.strip()]
        return resps[1]["result"]

    def test_inspect_schema_and_readonly_query(self):
        r1 = self.mcp_call("inspect_schema", {"path": self.db})
        self.assertFalse(r1["isError"])
        self.assertIn("users (rows=10)", r1["content"][0]["text"])

        r2 = self.mcp_call("query_readonly", {"path": self.db, "sql": "SELECT name, role FROM users ORDER BY id", "limit": 3})
        self.assertFalse(r2["isError"])
        txt = r2["content"][0]["text"]
        self.assertIn("3 row(s) (truncated at limit)", txt)
        self.assertIn("u0 | admin", txt)

    def test_mutating_sql_rejected(self):
        for bad_sql in [
            "DELETE FROM users",
            "DROP TABLE users",
            "SELECT * FROM users; DROP TABLE users",
            "PRAGMA journal_mode = WAL",
        ]:
            res = self.mcp_call("query_readonly", {"path": self.db, "sql": bad_sql})
            self.assertTrue(res["isError"], bad_sql)

    def test_summarize_jsonl(self):
        res = self.mcp_call("summarize_jsonl", {"path": self.jsonl})
        self.assertFalse(res["isError"])
        txt = res["content"][0]["text"]
        self.assertIn("valid=2, invalid=1", txt)
        self.assertIn("event (str): 2/2", txt)


if __name__ == "__main__":
    unittest.main()
