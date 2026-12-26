import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "code_outline_mcp.py")


class CodeOutlineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.py_file = os.path.join(self.tmp, "sample.py")
        with open(self.py_file, "w", encoding="utf-8") as f:
            f.write(
                'class AuthService:\n'
                '    """Handles tokens."""\n\n'
                '    async def refresh(self, token: str) -> bool:\n'
                '        return bool(token)\n\n'
                'def helper(x: int) -> int:\n'
                '    return x + 1\n'
            )
        self.ts_file = os.path.join(self.tmp, "util.ts")
        with open(self.ts_file, "w", encoding="utf-8") as f:
            f.write(
                'export interface User {\n  id: string;\n}\n\n'
                'export async function fetchUser(id: string) {\n'
                '  return { id };\n'
                '}\n'
            )

    def mcp_exchange(self, messages):
        with open(os.path.join(ROOT, "mcp_config.json"), encoding="utf-8") as f:
            cfg = json.load(f)["mcpServers"]["code-outline"]
        env = dict(os.environ, PLUGIN_ROOT=ROOT)
        payload = "\n".join(json.dumps(m) for m in messages) + "\n"
        p = subprocess.run(
            [sys.executable] + cfg["args"][1:],
            input=payload,
            capture_output=True,
            text=True,
            env=env,
            cwd=self.tmp,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        return [json.loads(line) for line in p.stdout.splitlines() if line.strip()]

    def test_mcp_config_launch_and_protocol(self):
        resps = self.mcp_exchange([
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "get_outline", "arguments": {"path": self.py_file}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
             "params": {"name": "read_symbol", "arguments": {"path": self.py_file, "symbol": "AuthService.refresh"}}},
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
             "params": {"name": "search_symbols", "arguments": {"directory": self.tmp, "query": "fetchUser"}}},
        ])
        self.assertEqual(len(resps), 5)  # notification produced no reply
        tools = [t["name"] for t in resps[1]["result"]["tools"]]
        self.assertEqual(tools, ["get_outline", "read_symbol", "search_symbols"])

        outline_txt = resps[2]["result"]["content"][0]["text"]
        self.assertIn("AuthService", outline_txt)
        self.assertIn("async def refresh", outline_txt)
        self.assertIn("L1-L5", outline_txt)

        sym_txt = resps[3]["result"]["content"][0]["text"]
        self.assertIn("return bool(token)", sym_txt)
        self.assertNotIn("def helper", sym_txt)

        srch_txt = resps[4]["result"]["content"][0]["text"]
        self.assertIn("util.ts:L5-L7", srch_txt)

    def test_missing_symbol_returns_is_error_not_crash(self):
        resps = self.mcp_exchange([
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
             "params": {"name": "read_symbol", "arguments": {"path": self.py_file, "symbol": "nope"}}},
        ])
        self.assertTrue(resps[0]["result"]["isError"])

    def test_cli_mode(self):
        p = subprocess.run([sys.executable, "-B", SCRIPT, "outline", self.ts_file],
                           capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("fetchUser", p.stdout)


if __name__ == "__main__":
    unittest.main()
