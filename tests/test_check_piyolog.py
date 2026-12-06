import importlib.util
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "check_piyolog.py"
SPEC = importlib.util.spec_from_file_location("check_piyolog", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


UTC = timezone.utc
NOW = datetime(2026, 12, 6, 15, 0, tzinfo=UTC)


class PiyoLogCheckTests(unittest.TestCase):
    def test_threshold_exact_is_notified(self):
        items = {
            "Pee": {
                "name": "Pee",
                "threshold": timedelta(hours=6),
            }
        }
        state = {
            "last_seen": {"Pee": "2026-12-06T09:00:00Z"},
            "notified": {},
        }
        notifications = MODULE.evaluate(
            items,
            [],
            NOW,
            timedelta(hours=24),
            state,
        )
        self.assertEqual(len(notifications), 1)

    def test_legacy_state_defaults_feed_error_notification_flag(self):
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            MODULE.save_state(state_path, {"last_seen": {}, "notified": {}})

            state = MODULE.load_state(state_path)

            self.assertFalse(state["feed_error_notified"])

    def test_record_resets_notification_state(self):
        items = {
            "Pee": {
                "name": "Pee",
                "threshold": timedelta(hours=6),
            }
        }
        state = {
            "last_seen": {"Pee": "2026-12-06T08:00:00Z"},
            "notified": {"Pee": "2026-12-06T08:00:00Z"},
        }
        records = [
            {
                "event_id": "pee-1",
                "datetime": "2026-12-06T14:00:00Z",
                "type": "Pee",
            }
        ]
        notifications = MODULE.evaluate(
            items,
            records,
            NOW,
            timedelta(hours=24),
            state,
        )
        self.assertEqual(notifications, [])
        self.assertEqual(state["last_seen"]["Pee"], "2026-12-06T14:00:00Z")
        self.assertNotIn("Pee", state["notified"])

    def test_unknown_old_threshold_does_not_notify_on_first_run(self):
        items = {
            "Poop": {
                "name": "Poop",
                "threshold": timedelta(hours=48),
            }
        }
        notifications = MODULE.evaluate(
            items,
            [],
            NOW,
            timedelta(hours=24),
            {"last_seen": {}, "notified": {}},
        )
        self.assertEqual(notifications, [])

    def test_feed_snapshot_covers_threshold_on_first_run(self):
        items = {
            "Pee": {
                "name": "Pee",
                "threshold": timedelta(hours=6),
            }
        }
        notifications = MODULE.evaluate(
            items,
            [],
            NOW,
            timedelta(hours=24),
            {"last_seen": {}, "notified": {}},
        )
        self.assertEqual(len(notifications), 1)

    def test_duplicate_types_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "items.yml"
            path.write_text(
                "items:\n"
                "  - name: One\n"
                "    type: Pee\n"
                "    threshold: 6h\n"
                "  - name: Two\n"
                "    type: Pee\n"
                "    threshold: 12h\n",
                encoding="utf-8",
            )
            with self.assertRaises(MODULE.CheckError):
                MODULE.load_config(path)

    def test_invalid_duration_is_rejected(self):
        with self.assertRaises(MODULE.CheckError):
            MODULE.parse_duration("soon")

    def test_timezone_is_normalized(self):
        timestamp = MODULE.parse_timestamp("2026-12-06T15:00:00+09:00")
        self.assertEqual(timestamp, datetime(2026, 12, 6, 6, 0, tzinfo=UTC))

    def test_last_record_is_formatted_in_japanese_jst(self):
        timestamp = MODULE.parse_timestamp("2026-12-06T02:05:00Z")
        self.assertEqual(
            MODULE.format_jst_timestamp(timestamp),
            "2026年12月6日 11:05（JST）",
        )

    def test_last_record_notification_uses_japanese_jst(self):
        items = {
            "Pee": {
                "name": "Pee",
                "threshold": timedelta(hours=6),
            }
        }
        notifications = MODULE.evaluate(
            items,
            [],
            NOW,
            timedelta(hours=24),
            {"last_seen": {"Pee": "2026-12-06T09:00:00Z"}, "notified": {}},
        )
        self.assertIn("2026年12月6日 18:00（JST）", notifications[0][1])
        last_record_text = notifications[0][1].split("最終記録:", 1)[1]
        self.assertNotIn("Z", last_record_text)
        self.assertNotIn("2026-12-06T", last_record_text)
        self.assertIn("Peeの記録が6時間ありません", notifications[0][1])

    def test_duration_is_formatted_in_japanese(self):
        self.assertEqual(MODULE.format_duration(timedelta(minutes=30)), "30分")
        self.assertEqual(MODULE.format_duration(timedelta(hours=6)), "6時間")
        self.assertEqual(MODULE.format_duration(timedelta(hours=26)), "1日2時間")

    def test_initial_feed_notification_is_in_japanese(self):
        items = {
            "Pee": {
                "name": "おしっこ",
                "threshold": timedelta(hours=6),
            }
        }
        notifications = MODULE.evaluate(
            items,
            [],
            NOW,
            timedelta(hours=24),
            {"last_seen": {}, "notified": {}},
        )
        self.assertIn("取得した1日のフィード内におしっこの記録が見つかりません", notifications[0][1])

    def test_ntfy_title_is_ascii_safe(self):
        MODULE.NTFY_TITLE.encode("latin-1")
        self.assertEqual(MODULE.NTFY_TITLE, "PiyoLog: record missing")

    def test_poop_notify_after_two_days_from_cached_record(self):
        items = {
            "Poop": {
                "name": "うんち",
                "threshold": timedelta(days=2),
            }
        }
        notifications = MODULE.evaluate(
            items,
            [],
            NOW,
            timedelta(hours=24),
            {
                "last_seen": {"Poop": "2026-12-04T15:00:00Z"},
                "notified": {},
            },
        )
        self.assertEqual(len(notifications), 1)
        self.assertIn("うんちの記録が2日ありません", notifications[0][1])

    def test_feed_error_notifies_once_and_persists_state(self):
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "items.yml"
            state_path = Path(directory) / "state.json"
            config_path.write_text(
                "items:\n"
                "  - name: おしっこ\n"
                "    type: Pee\n"
                "    threshold: 6h\n",
                encoding="utf-8",
            )
            environment = {
                "PIYOLOG_FEED_URL": "https://example.invalid/feed",
                "NTFY_URL": "https://ntfy.sh/topic",
                "CONFIG_PATH": str(config_path),
                "STATE_PATH": str(state_path),
            }
            with mock.patch.dict(os.environ, environment), mock.patch.object(
                MODULE, "load_feed", side_effect=MODULE.CheckError("PiyoLog returned HTTP 410")
            ), mock.patch.object(MODULE, "send_notification") as send_notification:
                with self.assertRaisesRegex(MODULE.CheckError, "HTTP 410"):
                    MODULE.main()

            send_notification.assert_called_once()
            title = send_notification.call_args.args[1]
            message = send_notification.call_args.args[2]
            self.assertEqual(title, MODULE.FEED_ERROR_TITLE)
            self.assertIn("90日", message)
            self.assertNotIn("https://example.invalid/feed", message)
            self.assertTrue(MODULE.load_state(state_path)["feed_error_notified"])

    def test_repeated_feed_error_does_not_notify_again(self):
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "items.yml"
            state_path = Path(directory) / "state.json"
            config_path.write_text(
                "items:\n  - name: おしっこ\n    type: Pee\n    threshold: 6h\n",
                encoding="utf-8",
            )
            MODULE.save_state(
                state_path,
                {"last_seen": {}, "notified": {}, "feed_error_notified": True},
            )
            environment = {
                "PIYOLOG_FEED_URL": "https://example.invalid/feed",
                "NTFY_URL": "https://ntfy.sh/topic",
                "CONFIG_PATH": str(config_path),
                "STATE_PATH": str(state_path),
            }
            with mock.patch.dict(os.environ, environment), mock.patch.object(
                MODULE, "load_feed", side_effect=MODULE.CheckError("PiyoLog returned HTTP 410")
            ), mock.patch.object(MODULE, "send_notification") as send_notification:
                with self.assertRaisesRegex(MODULE.CheckError, "HTTP 410"):
                    MODULE.main()

            send_notification.assert_not_called()

    def test_successful_feed_fetch_resets_error_notification_state(self):
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "items.yml"
            state_path = Path(directory) / "state.json"
            config_path.write_text(
                "items:\n  - name: おしっこ\n    type: Pee\n    threshold: 6h\n",
                encoding="utf-8",
            )
            MODULE.save_state(
                state_path,
                {"last_seen": {}, "notified": {}, "feed_error_notified": True},
            )
            environment = {
                "PIYOLOG_FEED_URL": "https://example.invalid/feed",
                "NTFY_URL": "https://ntfy.sh/topic",
                "CONFIG_PATH": str(config_path),
                "STATE_PATH": str(state_path),
            }
            record = {"datetime": NOW.isoformat(), "type": "Pee"}
            with mock.patch.dict(os.environ, environment), mock.patch.object(
                MODULE, "load_feed", return_value=([record], NOW, timedelta(days=1))
            ), mock.patch.object(MODULE, "send_notification") as send_notification:
                MODULE.main()

            self.assertFalse(MODULE.load_state(state_path)["feed_error_notified"])
            send_notification.assert_not_called()

    def test_failed_feed_error_notification_is_not_saved(self):
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "items.yml"
            state_path = Path(directory) / "state.json"
            config_path.write_text(
                "items:\n  - name: おしっこ\n    type: Pee\n    threshold: 6h\n",
                encoding="utf-8",
            )
            environment = {
                "PIYOLOG_FEED_URL": "https://example.invalid/feed",
                "NTFY_URL": "https://ntfy.sh/topic",
                "CONFIG_PATH": str(config_path),
                "STATE_PATH": str(state_path),
            }
            with mock.patch.dict(os.environ, environment), mock.patch.object(
                MODULE, "load_feed", side_effect=MODULE.CheckError("PiyoLog returned HTTP 410")
            ), mock.patch.object(
                MODULE,
                "send_notification",
                side_effect=MODULE.CheckError("Could not reach ntfy"),
            ):
                with self.assertRaisesRegex(MODULE.CheckError, "Could not reach ntfy"):
                    MODULE.main()

            self.assertFalse(state_path.exists())


if __name__ == "__main__":
    unittest.main()
