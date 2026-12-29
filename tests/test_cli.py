import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "legispace"
CLI = PLUGIN / "bin" / "legispace-cli"


def b64(text):
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


TOKEN = f"lspt_{b64('tenant-1')}.{b64('user-1')}.{b64('x' * 32)}"
TOOLS = [
    {"name": "get_client", "annotations": {"readOnlyHint": True}, "inputSchema": {}},
    {"name": "add_work_item", "annotations": {"readOnlyHint": False}, "inputSchema": {}},
    {"name": "unlabelled", "inputSchema": {}},
]


class FakeLegiSpace(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.server.requests.append(("GET", self.path, self.headers.get("Authorization"), None))
        self.send_response(200)
        self.end_headers()

    def do_POST(self):
        message = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append(("POST", self.path, self.headers.get("Authorization"), message))
        method, mode = message["method"], self.server.mode
        if mode == "redirect":
            self.send_response(302)
            self.send_header("Location", "/stolen")
            self.end_headers()
            return
        if mode.isdigit():
            self.send_response(int(mode))
            self.end_headers()
            return
        if "id" not in message:
            self.send_response(202)
            self.end_headers()
            return
        if method == "tools/call" and mode == "drop":
            self.connection.close()
            return
        reply = {"jsonrpc": "2.0", "id": message["id"]}
        if mode == "rpc-error" and method == "tools/call":
            reply["error"] = {"code": -32602, "message": "Unknown tool"}
        elif method == "tools/list":
            second = message["params"].get("cursor")
            reply["result"] = {"tools": TOOLS[2:]} if second else {"tools": TOOLS[:2], "nextCursor": "2"}
        elif method == "tools/call":
            reply["result"] = {"content": [{"type": "text", "text": json.dumps(self.server.payload)}],
                               "isError": False}
        else:
            reply["result"] = {"protocolVersion": "2025-06-18"}
        body = json.dumps(reply, ensure_ascii=False)
        if mode != "json":
            body = f"event: message\r\ndata: {body}\r\n\r\n"
        data = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class CliTestCase(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeLegiSpace)
        self.server.requests, self.server.mode = [], "sse"
        self.server.payload = {"status": "Success", "data": {"name": "Žluťoučký kůň"}}
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        self.url = f"http://127.0.0.1:{self.server.server_port}/t/tenant-1/mcp"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("CODEXIS_")}
        self.env.update(HOME=home.name, USERPROFILE=home.name, NO_PROXY="*", PYTHONDONTWRITEBYTECODE="1")
        self.credentials = {"CODEXIS_PLUGIN_LEGISPACE_URL": self.url, "CODEXIS_PLUGIN_LEGISPACE_TOKEN": TOKEN}

    def run_cli(self, *args, configured=True, stdin="", env=None):
        environment = {**self.env, **(self.credentials if configured else {}), **(env or {})}
        return subprocess.run([sys.executable, str(CLI), *args], input=stdin, env=environment,
                              capture_output=True, encoding="utf-8", timeout=30)

    def sent(self, method="tools/call"):
        return [m["params"] for _, _, _, m in self.server.requests if m and m["method"] == method]

    def assert_fails(self, result, code, text=""):
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn(text, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn(TOKEN, result.stderr)


class CommandTests(CliTestCase):
    def test_commands_send_the_expected_calls(self):
        work = ["work-item", "add", "--case", "7", "--date", "2026-01-15", "--activity", "Revize"]
        work_arguments = {"caseId": 7, "date": "2026-01-15", "activity": "Revize"}
        cases = [
            (["overview"], "get_daily_overview", {}),
            (["overview", "--date", "2026-01-15"], "get_daily_overview", {"today": "2026-01-15"}),
            (["client", "search", "Novák"], "search_clients_by_name", {"clientNameQuery": "Novák", "top": 10}),
            (["client", "find", "00123"], "search_clients_by_business_id", {"businessId": "00123"}),
            (["client", "get", "5"], "get_client", {"clientId": 5}),
            (["client", "profile", "5"], "get_client_profile", {"clientId": 5}),
            (["client", "cases", "5"], "list_client_cases", {"clientId": 5}),
            (["case", "search", "x"], "search_cases_by_name",
             {"nameQuery": "x", "clientIdFilter": None, "caseStatusFilter": None, "limit": 5}),
            (["case", "search", "x", "--client", "5", "--status", "New", "--status", "Processing"],
             "search_cases_by_name",
             {"nameQuery": "x", "clientIdFilter": 5, "caseStatusFilter": ["New", "Processing"], "limit": 5}),
            (["case", "get", "7"], "get_case", {"caseId": 7}),
            (work + ["--minutes", "45"], "add_work_item", {**work_arguments, "durationMinutes": 45}),
            (work + ["--from", "9:00", "--to", "09:45"], "add_work_item",
             {**work_arguments, "from": "09:00", "to": "09:45"}),
        ]
        for args, tool, arguments in cases:
            with self.subTest(args=args):
                self.server.requests.clear()
                result = self.run_cli(*args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout), {"name": "Žluťoučký kůň"})
                self.assertEqual(self.sent(), [{"name": tool, "arguments": arguments}])
                self.assertEqual({(path, auth) for _, path, auth, _ in self.server.requests},
                                 {("/t/tenant-1/mcp", f"Bearer {TOKEN}")})

    def test_plain_json_response(self):
        self.server.mode = "json"
        self.assertEqual(json.loads(self.run_cli("client", "get", "5").stdout), {"name": "Žluťoučký kůň"})

    def test_invalid_arguments_send_nothing(self):
        work = ["work-item", "add", "--case", "7", "--date", "2026-01-15", "--activity", "x"]
        for args in (work, work + ["--from", "09:00"], work + ["--minutes", "5", "--from", "09:00", "--to", "10:00"],
                     work + ["--from", "10:00", "--to", "09:00"], work + ["--minutes", "0"],
                     work + ["--minutes", "5", "--activity", " "], ["overview", "--date", "15.1.2026"],
                     ["client", "get", "abc"], ["case", "search", "x", "--limit", "21"], ["call", "get_client", "[]"]):
            with self.subTest(args=args):
                self.assert_fails(self.run_cli(*args), 2)
        self.assertEqual(self.server.requests, [])

    def test_dry_run_sends_nothing(self):
        result = self.run_cli("work-item", "add", "--case", "7", "--date", "2026-01-15", "--activity", "x",
                              "--minutes", "5", "--dry-run")
        self.assertTrue(json.loads(result.stdout)["dryRun"])
        self.assertEqual(self.server.requests, [])

    def test_generic_call_needs_permission_to_write(self):
        self.assertEqual(self.run_cli("call", "get_client", '{"clientId": 5}').returncode, 0)
        self.assertEqual(self.run_cli("call", "get_client", "-", stdin='{"clientId": 6}').returncode, 0)
        self.assertEqual([x["arguments"]["clientId"] for x in self.sent()], [5, 6])
        self.assert_fails(self.run_cli("call", "add_work_item"), 2, "--allow-write")
        self.assert_fails(self.run_cli("call", "unlabelled"), 2, "--allow-write")
        self.assert_fails(self.run_cli("call", "missing"), 4)
        self.assertEqual(len(self.sent()), 2)
        self.assertEqual(self.run_cli("call", "add_work_item", "--allow-write").returncode, 0)

    def test_tools_reads_every_page(self):
        tools = json.loads(self.run_cli("tools").stdout)
        self.assertEqual([(x["name"], x["readOnly"]) for x in tools],
                         [("get_client", True), ("add_work_item", False), ("unlabelled", False)])


class ErrorTests(CliTestCase):
    def test_result_statuses(self):
        for status, code in (("NotFound", 4), ("Forbidden", 5), ("Unauthorized", 5), ("Failure", 1)):
            with self.subTest(status=status):
                self.server.payload = {"status": status, "data": None, "error": "The reason"}
                self.assert_fails(self.run_cli("client", "get", "5"), code, "The reason")

    def test_http_errors(self):
        for mode, code in (("401", 3), ("403", 5), ("404", 3), ("500", 1), ("rpc-error", 1)):
            with self.subTest(mode=mode):
                self.server.mode = mode
                self.assert_fails(self.run_cli("client", "get", "5"), code)

    def test_redirect_does_not_leak_the_token(self):
        self.server.mode = "redirect"
        self.assert_fails(self.run_cli("client", "get", "5"), 3, "redirects")
        self.assertEqual([path for _, path, _, _ in self.server.requests], ["/t/tenant-1/mcp"])

    def test_lost_connection_during_a_write_is_not_retried(self):
        self.server.mode = "drop"
        result = self.run_cli("work-item", "add", "--case", "7", "--date", "2026-01-15", "--activity", "x",
                              "--minutes", "5")
        self.assert_fails(result, 1, "NOT known")
        self.assertEqual(len(self.sent()), 1)
        self.assertNotIn("NOT known", self.run_cli("client", "get", "5").stderr)

    def test_unreachable_server(self):
        self.assert_fails(self.run_cli("overview", env={"CODEXIS_PLUGIN_LEGISPACE_URL": "http://127.0.0.1:1/t/tenant-1/mcp"}), 1)


class SettingsTests(CliTestCase):
    def write_env(self, text):
        path = self.home / ".cdx" / "apps" / "legispace" / ".env"
        path.parent.mkdir(parents=True)
        path.write_text(text, encoding="utf-8")

    def test_not_configured(self):
        self.assert_fails(self.run_cli("overview", configured=False), 3, "settings set")
        self.assertFalse(json.loads(self.run_cli("settings", "show", configured=False).stdout)["configured"])

    def test_env_file_is_read_and_the_token_masked(self):
        self.write_env(f"# c\nCODEXIS_PLUGIN_LEGISPACE_URL='{self.url}'\nCODEXIS_PLUGIN_LEGISPACE_TOKEN={TOKEN}\n")
        self.assertEqual(self.run_cli("client", "get", "5", configured=False).returncode, 0)
        shown = self.run_cli("settings", "show", configured=False)
        self.assertEqual(json.loads(shown.stdout)["tokenSource"], "settings file")
        self.assertNotIn(TOKEN, shown.stdout)

    def test_bad_address_or_token_is_refused_before_sending(self):
        for url in ("http://example.com/t/x/mcp", "https://example.com", "https://example.com/", "ftp://x/t/x/mcp",
                    "example.com/t/x/mcp", "https://user@example.com/t/x/mcp", "https://[bad/t/x/mcp",
                    "https://example.com/t/a b/mcp", "https://example.com/t/ž/mcp"):
            with self.subTest(url=url):
                self.assert_fails(self.run_cli("settings", "set", "--url", url, "--token", TOKEN), 2)
        for token in ("eyJhbGciOi.a.b", "lspt_", "lspt_!!.b.c", "lspt_a.b\nc"):
            with self.subTest(token=token):
                self.assert_fails(self.run_cli("settings", "set", "--url", self.url, "--token", token), 3)
        self.assertEqual(self.server.requests, [])

    def test_address_is_used_exactly_as_given(self):
        url = self.url.replace("/t/tenant-1/mcp", "/proxy/t/other-tenant/mcp?x=1")
        result = self.run_cli("client", "get", "5", env={"CODEXIS_PLUGIN_LEGISPACE_URL": url})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual({path for _, path, _, _ in self.server.requests}, {"/proxy/t/other-tenant/mcp?x=1"})

    def test_rejected_token_is_not_stored(self):
        self.server.mode = "401"
        self.assert_fails(self.run_cli("settings", "set", "--url", self.url, "--token", TOKEN), 3, "rejected")

    def test_missing_cdxctl(self):
        result = self.run_cli("settings", "set", "--url", self.url, "--token", TOKEN, env={"PATH": ""})
        self.assert_fails(result, 1, "cdxctl was not found")

    @unittest.skipIf(os.name == "nt", "needs an executable script as cdxctl")
    def test_set_and_delete_go_through_cdxctl(self):
        log, tool = self.home / "log", self.home / ".local" / "bin" / "cdxctl"
        tool.parent.mkdir(parents=True)
        tool.write_text(f'#!/bin/sh\necho "$@" >> "{log}"\n')
        tool.chmod(0o755)
        result = self.run_cli("settings", "set", "--url", self.url, "--token", "-",
                              configured=False, stdin=TOKEN + "\n", env={"PATH": "/usr/bin:/bin"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn(TOKEN, result.stdout)
        self.assertEqual(log.read_text().splitlines(), [
            f"appenv legispace set CODEXIS_PLUGIN_LEGISPACE_TOKEN {TOKEN}",
            f"appenv legispace set CODEXIS_PLUGIN_LEGISPACE_URL {self.url}"])
        tool.write_text('#!/bin/sh\necho "bad $5" >&2\nexit 7\n')
        self.assert_fails(self.run_cli("settings", "set", "--url", self.url, "--token", TOKEN,
                                       env={"PATH": "/usr/bin:/bin"}), 1, "bad ***")


class PackageTests(unittest.TestCase):
    def test_manifests_agree(self):
        plugin = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        marketplace = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        entry, = marketplace["plugins"]
        skill = (PLUGIN / "skills" / "legispace" / "SKILL.md").read_text(encoding="utf-8")
        cli = CLI.read_text(encoding="utf-8")
        self.assertEqual({plugin["name"], entry["name"], PLUGIN.name}, {"legispace"})
        self.assertEqual((ROOT / entry["source"]).resolve(), PLUGIN)
        self.assertEqual({plugin["version"], re.search(r"^version: (.+)$", skill, re.M)[1],
                          re.search(r'^VERSION = "(.+)"$', cli, re.M)[1]}, {plugin["version"]})
        uuids = [plugin["uuid"], marketplace["uuid"], entry["uuid"], re.search(r"^uuid: (.+)$", skill, re.M)[1]]
        self.assertEqual(len(set(uuids)), 4)
        for block in (plugin["i18n"], entry["i18n"], marketplace["i18n"]):
            self.assertEqual(set(block), {"cs", "en", "sk"})

    def test_scripts_have_unix_line_endings(self):
        for path in (CLI, *(PLUGIN / "hooks").iterdir()):
            self.assertNotIn(b"\r", path.read_bytes(), path.name)


if __name__ == "__main__":
    unittest.main()
