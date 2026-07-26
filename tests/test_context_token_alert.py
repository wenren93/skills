import json
import os
from pathlib import Path
import subprocess
import sqlite3
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "context-token-alert.py"


class ContextTokenAlertCliTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)

        self.root = Path(self.temp_dir.name)
        self.codex_home = self.root / "codex-home"
        self.sessions_dir = self.codex_home / "sessions" / "2026" / "07" / "26"
        self.sessions_dir.mkdir(parents=True)
        self.alert_log = self.root / "alerts.jsonl"
        self.fake_osascript = self.root / "osascript"
        self.fake_osascript.write_text(
            "#!/bin/sh\n"
            'printf \'%s\\n\' "$*" >> "$CONTEXT_TOKEN_ALERT_TEST_LOG"\n',
            encoding="utf-8",
        )
        self.fake_osascript.chmod(0o755)

        self.env = os.environ.copy()
        self.env.update(
            {
                "CODEX_HOME": str(self.codex_home),
                "XDG_CACHE_HOME": str(self.root / "cache"),
                "CONTEXT_TOKEN_ALERT_OSASCRIPT": str(self.fake_osascript),
                "CONTEXT_TOKEN_ALERT_TEST_LOG": str(self.alert_log),
            }
        )

    def rollout_path(self, thread_id):
        return self.sessions_dir / f"rollout-2026-07-26T12-00-00-{thread_id}.jsonl"

    def append_usage(
        self,
        thread_id,
        active_tokens,
        *,
        accumulated_tokens=None,
        context_window=258_400,
    ):
        if accumulated_tokens is None:
            accumulated_tokens = active_tokens
        record = {
            "type": "event_msg",
            "payload": {
                "type": "token_count",
                "info": {
                    "total_token_usage": {"total_tokens": accumulated_tokens},
                    "last_token_usage": {"total_tokens": active_tokens},
                    "model_context_window": context_window,
                },
            },
        }
        with self.rollout_path(thread_id).open("a", encoding="utf-8") as file:
            file.write(json.dumps(record) + "\n")

    def invoke(self, thread_id=None, *args):
        payload = {"type": "agent-turn-complete"}
        if thread_id is not None:
            payload["thread-id"] = thread_id
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args, json.dumps(payload)],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )

    def alerts(self):
        if not self.alert_log.exists():
            return []
        return self.alert_log.read_text(encoding="utf-8").splitlines()

    def test_active_context_below_threshold_does_not_notify(self):
        thread_id = "11111111-1111-4111-8111-111111111111"
        self.append_usage(
            thread_id,
            149_999,
            accumulated_tokens=2_000_000,
        )

        result = self.invoke(thread_id)

        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "")
        self.assertEqual(self.alerts(), [])

    def test_first_threshold_crossing_notifies_once(self):
        thread_id = "22222222-2222-4222-8222-222222222222"
        self.append_usage(thread_id, 149_999)
        self.invoke(thread_id)
        self.append_usage(thread_id, 150_000)
        first_crossing = self.invoke(thread_id)
        self.append_usage(thread_id, 175_000)
        repeated_above_threshold = self.invoke(thread_id)

        self.assertEqual(first_crossing.returncode, 0)
        self.assertEqual(repeated_above_threshold.returncode, 0)
        self.assertEqual(len(self.alerts()), 1)
        self.assertIn("150,000 / 258,400 Token", self.alerts()[0])
        self.assertIn("Codex 上下文提醒", self.alerts()[0])
        self.assertIn("当前会话上下文已使用", self.alerts()[0])
        self.assertIn('sound name "Glass"', self.alerts()[0])
        self.assertIn("delay 1", self.alerts()[0])

    def test_notification_includes_thread_title(self):
        thread_id = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
        self.append_usage(thread_id, 155_000)
        with sqlite3.connect(self.codex_home / "state_5.sqlite") as database:
            database.execute(
                "CREATE TABLE threads (id TEXT PRIMARY KEY, title TEXT NOT NULL)"
            )
            database.execute(
                "INSERT INTO threads (id, title) VALUES (?, ?)",
                (thread_id, "实现 Codex 上下文 Token 提醒"),
            )

        self.invoke(thread_id)

        self.assertEqual(len(self.alerts()), 1)
        self.assertIn("实现 Codex 上下文 Token 提醒", self.alerts()[0])

    def test_compaction_resets_alert_for_next_crossing(self):
        thread_id = "33333333-3333-4333-8333-333333333333"
        for active_tokens in (150_000, 80_000, 160_000):
            self.append_usage(thread_id, active_tokens)
            self.invoke(thread_id)

        self.assertEqual(len(self.alerts()), 2)
        self.assertIn("150,000 / 258,400 Token", self.alerts()[0])
        self.assertIn("160,000 / 258,400 Token", self.alerts()[1])

    def test_threads_keep_independent_alert_state(self):
        first_thread = "44444444-4444-4444-8444-444444444444"
        second_thread = "55555555-5555-4555-8555-555555555555"
        self.append_usage(first_thread, 151_000)
        self.append_usage(second_thread, 152_000)

        self.invoke(first_thread)
        self.invoke(second_thread)
        self.invoke(first_thread)

        self.assertEqual(len(self.alerts()), 2)
        self.assertIn("151,000 / 258,400 Token", self.alerts()[0])
        self.assertIn("152,000 / 258,400 Token", self.alerts()[1])

    def test_invalid_input_and_incomplete_rollout_records_exit_silently(self):
        thread_id = "66666666-6666-4666-8666-666666666666"
        rollout = self.rollout_path(thread_id)
        rollout.write_text(
            '{"type":"event_msg","payload":{"type":"token_count","info":{}}}\n'
            "{not-json}\n",
            encoding="utf-8",
        )

        results = [
            self.invoke(),
            self.invoke("77777777-7777-4777-8777-777777777777"),
            self.invoke(thread_id),
            subprocess.run(
                [sys.executable, str(SCRIPT), "not-json"],
                env=self.env,
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            ),
        ]

        self.assertTrue(all(result.returncode == 0 for result in results))
        self.assertTrue(all(result.stdout == "" for result in results))
        self.assertTrue(all(result.stderr == "" for result in results))
        self.assertEqual(self.alerts(), [])

    def test_last_valid_token_record_is_used_after_a_damaged_tail(self):
        thread_id = "88888888-8888-4888-8888-888888888888"
        self.append_usage(thread_id, 156_320)
        with self.rollout_path(thread_id).open("a", encoding="utf-8") as file:
            file.write('{"type":"event_msg","payload":')

        self.invoke(thread_id)

        self.assertEqual(len(self.alerts()), 1)
        self.assertIn("156,320 / 258,400 Token", self.alerts()[0])

    def test_last_valid_token_record_is_used_after_invalid_json_shapes(self):
        thread_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
        self.append_usage(thread_id, 157_000)
        with self.rollout_path(thread_id).open("a", encoding="utf-8") as file:
            file.write('{"payload":{"type":"token_count","info":[]}}\n')
            file.write('{"payload":[]}\n')

        self.invoke(thread_id)

        self.assertEqual(len(self.alerts()), 1)
        self.assertIn("157,000 / 258,400 Token", self.alerts()[0])

    def test_chain_command_receives_original_notify_payload(self):
        chain_log = self.root / "chain.jsonl"
        chain_command = self.root / "existing-notify"
        chain_command.write_text(
            "#!/bin/sh\n"
            'printf \'%s\\n\' "$*" >> "$CONTEXT_TOKEN_ALERT_CHAIN_LOG"\n',
            encoding="utf-8",
        )
        chain_command.chmod(0o755)
        self.env["CONTEXT_TOKEN_ALERT_CHAIN_LOG"] = str(chain_log)
        thread_id = "99999999-9999-4999-8999-999999999999"
        self.append_usage(thread_id, 10)

        result = self.invoke(
            thread_id,
            "--chain",
            str(chain_command),
            "turn-ended",
        )

        self.assertEqual(result.returncode, 0)
        chained_arguments = chain_log.read_text(encoding="utf-8")
        self.assertIn("turn-ended", chained_arguments)
        self.assertIn(thread_id, chained_arguments)


if __name__ == "__main__":
    unittest.main()
