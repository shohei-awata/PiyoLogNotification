import importlib.util
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "check_piyolog.py"
SPEC = importlib.util.spec_from_file_location("check_piyolog", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


UTC = timezone.utc
NOW = datetime(2026, 12, 6, 15, 0, tzinfo=UTC)


@pytest.fixture
def app_paths(tmp_path, monkeypatch):
    config_path = tmp_path / "items.yml"
    state_path = tmp_path / "state.json"
    config_path.write_text(
        "items:\n"
        "  - name: おしっこ\n"
        "    type: Pee\n"
        "    threshold: 6h\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PIYOLOG_FEED_URL", "https://example.invalid/feed")
    monkeypatch.setenv("NTFY_URL", "https://ntfy.sh/topic")
    monkeypatch.setenv("CONFIG_PATH", str(config_path))
    monkeypatch.setenv("STATE_PATH", str(state_path))
    return config_path, state_path


def test_threshold_exact_is_notified():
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

    assert len(notifications) == 1


def test_legacy_state_defaults_feed_error_notification_flag(tmp_path):
    state_path = tmp_path / "state.json"
    MODULE.save_state(state_path, {"last_seen": {}, "notified": {}})

    state = MODULE.load_state(state_path)

    assert state["feed_error_notified"] is False


def test_record_resets_notification_state():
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

    assert notifications == []
    assert state["last_seen"]["Pee"] == "2026-12-06T14:00:00Z"
    assert "Pee" not in state["notified"]


def test_unknown_old_threshold_does_not_notify_on_first_run():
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

    assert notifications == []


def test_feed_snapshot_covers_threshold_on_first_run():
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

    assert len(notifications) == 1


def test_duplicate_types_are_rejected(tmp_path):
    path = tmp_path / "items.yml"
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

    with pytest.raises(MODULE.CheckError):
        MODULE.load_config(path)


def test_invalid_duration_is_rejected():
    with pytest.raises(MODULE.CheckError):
        MODULE.parse_duration("soon")


def test_timezone_is_normalized():
    timestamp = MODULE.parse_timestamp("2026-12-06T15:00:00+09:00")

    assert timestamp == datetime(2026, 12, 6, 6, 0, tzinfo=UTC)


def test_last_record_is_formatted_in_japanese_jst():
    timestamp = MODULE.parse_timestamp("2026-12-06T02:05:00Z")

    assert MODULE.format_jst_timestamp(timestamp) == "2026年12月6日 11:05（JST）"


def test_last_record_notification_uses_japanese_jst():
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

    message = notifications[0][1]
    assert "2026年12月6日 18:00（JST）" in message
    last_record_text = message.split("最終記録:", 1)[1]
    assert "Z" not in last_record_text
    assert "2026-12-06T" not in last_record_text
    assert "Peeの記録が6時間ありません" in message


def test_duration_is_formatted_in_japanese():
    assert MODULE.format_duration(timedelta(minutes=30)) == "30分"
    assert MODULE.format_duration(timedelta(hours=6)) == "6時間"
    assert MODULE.format_duration(timedelta(hours=26)) == "1日2時間"


def test_initial_feed_notification_is_in_japanese():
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

    assert "取得した1日のフィード内におしっこの記録が見つかりません" in notifications[0][1]


def test_ntfy_title_is_ascii_safe():
    MODULE.NTFY_TITLE.encode("latin-1")

    assert MODULE.NTFY_TITLE == "PiyoLog: record missing"


def test_poop_notify_after_two_days_from_cached_record():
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

    assert len(notifications) == 1
    assert "うんちの記録が2日ありません" in notifications[0][1]


def test_feed_error_notifies_once_and_persists_state(app_paths, monkeypatch):
    _, state_path = app_paths
    send_notification = Mock()
    monkeypatch.setattr(
        MODULE,
        "load_feed",
        Mock(side_effect=MODULE.CheckError("PiyoLog returned HTTP 410")),
    )
    monkeypatch.setattr(MODULE, "send_notification", send_notification)

    with pytest.raises(MODULE.CheckError, match="HTTP 410"):
        MODULE.main()

    send_notification.assert_called_once()
    _, title, message = send_notification.call_args.args
    assert title == MODULE.FEED_ERROR_TITLE
    assert "90日" in message
    assert "https://example.invalid/feed" not in message
    assert MODULE.load_state(state_path)["feed_error_notified"] is True


def test_repeated_feed_error_does_not_notify_again(app_paths, monkeypatch):
    _, state_path = app_paths
    MODULE.save_state(
        state_path,
        {"last_seen": {}, "notified": {}, "feed_error_notified": True},
    )
    send_notification = Mock()
    monkeypatch.setattr(
        MODULE,
        "load_feed",
        Mock(side_effect=MODULE.CheckError("PiyoLog returned HTTP 410")),
    )
    monkeypatch.setattr(MODULE, "send_notification", send_notification)

    with pytest.raises(MODULE.CheckError, match="HTTP 410"):
        MODULE.main()

    send_notification.assert_not_called()


def test_successful_feed_fetch_resets_error_notification_state(
    app_paths, monkeypatch
):
    _, state_path = app_paths
    MODULE.save_state(
        state_path,
        {"last_seen": {}, "notified": {}, "feed_error_notified": True},
    )
    record = {"datetime": NOW.isoformat(), "type": "Pee"}
    send_notification = Mock()
    monkeypatch.setattr(
        MODULE,
        "load_feed",
        Mock(return_value=([record], NOW, timedelta(days=1))),
    )
    monkeypatch.setattr(MODULE, "send_notification", send_notification)

    MODULE.main()

    assert MODULE.load_state(state_path)["feed_error_notified"] is False
    send_notification.assert_not_called()


def test_failed_feed_error_notification_is_not_saved(app_paths, monkeypatch):
    _, state_path = app_paths
    monkeypatch.setattr(
        MODULE,
        "load_feed",
        Mock(side_effect=MODULE.CheckError("PiyoLog returned HTTP 410")),
    )
    monkeypatch.setattr(
        MODULE,
        "send_notification",
        Mock(side_effect=MODULE.CheckError("Could not reach ntfy")),
    )

    with pytest.raises(MODULE.CheckError, match="Could not reach ntfy"):
        MODULE.main()

    assert not state_path.exists()


def test_main_logs_success_summary(app_paths, monkeypatch, caplog):
    """正常終了時に確認結果がINFOログへ出力されることを確認する。"""
    record = {"datetime": NOW.isoformat(), "type": "Pee"}
    monkeypatch.setattr(
        MODULE,
        "load_feed",
        Mock(return_value=([record], NOW, timedelta(days=1))),
    )
    monkeypatch.setattr(MODULE, "send_notification", Mock())

    with caplog.at_level("INFO", logger=MODULE.__name__):
        MODULE.main()

    assert "Checked 1 item(s); sent 0 notification(s)." in caplog.text


def test_cli_logs_errors_at_error_level():
    """CLIの設定エラーがERRORログとして標準エラーへ出力されることを確認する。"""
    result = subprocess.run(
        [sys.executable, str(MODULE_PATH)],
        capture_output=True,
        check=False,
        env={},
        text=True,
    )

    assert result.returncode == 1
    assert "ERROR: PIYOLOG_FEED_URL is required" in result.stderr
