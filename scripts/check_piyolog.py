#!/usr/bin/env python3

import http.client
import json
import logging
import os
import random
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import yaml

logger: logging.Logger = logging.getLogger(__name__)

DURATION_RE: re.Pattern[str] = re.compile(r"^([1-9][0-9]*)(m|min|h|d)$")
NTFY_TITLE = "PiyoLog: record missing"
FEED_ERROR_TITLE = "PiyoLog: feed error"


class CheckError(Exception):
    pass


def parse_duration(value: object) -> timedelta:
    match = DURATION_RE.fullmatch(str(value).strip())
    if not match:
        raise CheckError(f"Invalid duration: {value!r}")

    amount = int(match.group(1))
    unit = match.group(2)
    if unit in ("m", "min"):
        return timedelta(minutes=amount)
    if unit == "h":
        return timedelta(hours=amount)
    return timedelta(days=amount)


def parse_timestamp(value: object) -> datetime:
    if not isinstance(value, str):
        raise CheckError("Invalid timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise CheckError(f"Invalid ISO 8601 timestamp: {value}") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def iso_timestamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def format_jst_timestamp(value: datetime) -> str:
    jst = value.astimezone(timezone(timedelta(hours=9)))
    return f"{jst.year}年{jst.month}月{jst.day}日 " f"{jst.hour:02d}:{jst.minute:02d}（JST）"


def format_duration(duration: timedelta) -> str:
    total_minutes = int(duration.total_seconds() // 60)
    if total_minutes < 60:
        return f"{total_minutes}分"
    if total_minutes < 1440:
        hours = total_minutes // 60
        minutes = total_minutes % 60
        return f"{hours}時間" if minutes == 0 else f"{hours}時間{minutes}分"
    days = total_minutes // 1440
    hours = (total_minutes % 1440) // 60
    return f"{days}日" if hours == 0 else f"{days}日{hours}時間"


def load_config(path: Path) -> dict[str, dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        document = yaml.safe_load(handle)

    if not isinstance(document, dict) or not isinstance(document.get("items"), list):
        raise CheckError("Config must contain an items: list")

    items = {}
    for index, raw in enumerate(document["items"]):
        if not isinstance(raw, dict):
            raise CheckError(f"items[{index}] must be a mapping")

        enabled = raw.get("enabled", True)
        if not isinstance(enabled, bool):
            raise CheckError(f"items[{index}].enabled must be true or false")
        if not enabled:
            continue

        name = str(raw.get("name", "")).strip()
        record_type = str(raw.get("type", "")).strip()
        if not name or not record_type:
            raise CheckError(f"items[{index}] requires name and type")
        if record_type in items:
            raise CheckError(f"Duplicate record type: {record_type}")

        items[record_type] = {
            "name": name,
            "threshold": parse_duration(raw["threshold"]),
        }

    if not items:
        raise CheckError("Config has no enabled items")
    return items


def load_feed(url: str) -> tuple[list[object], datetime, timedelta]:
    for attempt in range(3):
        request = urllib.request.Request(
            url,
            headers={
                "Accept": "application/json",
                "Cache-Control": "no-cache",
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/143.0.0.0 Safari/537.36"
                ),
            },
            method="GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                if response.status != 200:
                    raise CheckError(f"PiyoLog returned HTTP {response.status}")
                payload = json.load(response)
            break
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504) or attempt == 2:
                raise CheckError(f"PiyoLog returned HTTP {exc.code}") from exc
        except urllib.error.URLError as exc:
            if attempt == 2:
                raise CheckError(f"Could not reach PiyoLog: {exc.reason}") from exc
        except (http.client.HTTPException, OSError) as exc:
            if attempt == 2:
                raise CheckError(f"Could not read PiyoLog response: {exc}") from exc
        except json.JSONDecodeError as exc:
            raise CheckError("PiyoLog returned invalid JSON") from exc

        delay = (2**attempt) + random.uniform(0, 1)
        time.sleep(delay)

    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise CheckError("Unsupported or invalid PiyoLog feed")
    if not isinstance(payload.get("records"), list):
        raise CheckError("PiyoLog feed is missing records")

    generated_at = parse_timestamp(payload.get("generated_at"))
    range_value = payload.get("range")
    if not isinstance(range_value, dict):
        raise CheckError("PiyoLog feed is missing range")
    range_from = parse_timestamp(range_value.get("from"))
    range_to = parse_timestamp(range_value.get("to"))
    if range_to != generated_at:
        raise CheckError("PiyoLog feed range.to does not match generated_at")

    return payload["records"], generated_at, range_to - range_from


def load_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"last_seen": {}, "notified": {}, "feed_error_notified": False}
    try:
        with path.open("r", encoding="utf-8") as handle:
            state = json.load(handle)
    except (json.JSONDecodeError, OSError) as exc:
        raise CheckError(f"Could not read state: {exc}") from exc

    if not isinstance(state, dict):
        raise CheckError("Invalid state file")
    state.setdefault("last_seen", {})
    state.setdefault("notified", {})
    state.setdefault("feed_error_notified", False)
    if (
        not isinstance(state["last_seen"], dict)
        or not isinstance(state["notified"], dict)
        or not isinstance(state["feed_error_notified"], bool)
    ):
        raise CheckError("Invalid state file")
    return state


def save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(state, handle, ensure_ascii=False, sort_keys=True)
        handle.write("\n")
    temporary.replace(path)


def latest_records(records: list[object]) -> dict[str, datetime]:
    latest = {}
    for record in records:
        if not isinstance(record, dict):
            continue
        record_type = record.get("type")
        if not isinstance(record_type, str):
            continue
        try:
            timestamp = parse_timestamp(record.get("datetime"))
        except CheckError:
            continue
        if record_type not in latest or timestamp > latest[record_type]:
            latest[record_type] = timestamp
    return latest


def send_notification(ntfy_url: str, title: str, message: str) -> None:
    request = urllib.request.Request(
        ntfy_url,
        data=message.encode("utf-8"),
        headers={
            "Title": title,
            "Priority": "high",
            "Tags": "baby_bottle,bell",
            "Content-Type": "text/plain; charset=utf-8",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            if response.status not in (200, 201, 202):
                raise CheckError(f"ntfy returned HTTP {response.status}")
    except urllib.error.HTTPError as exc:
        raise CheckError(f"ntfy returned HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise CheckError(f"Could not reach ntfy: {exc.reason}") from exc


def evaluate(
    items: dict[str, dict[str, Any]],
    records: list[object],
    generated_at: datetime,
    range_duration: timedelta,
    state: dict[str, Any],
) -> list[tuple[str, str, str, str]]:
    latest = latest_records(records)
    notifications = []

    for record_type, item in items.items():
        observed = latest.get(record_type)
        known_timestamp = state["last_seen"].get(record_type)

        if observed is not None:
            state["last_seen"][record_type] = iso_timestamp(observed)
            known_timestamp = iso_timestamp(observed)
            state["notified"].pop(record_type, None)

        if known_timestamp is not None:
            try:
                last_seen = parse_timestamp(known_timestamp)
            except CheckError:
                state["notified"].pop(record_type, None)
                continue
            elapsed = generated_at - last_seen
            if elapsed >= item["threshold"]:
                notification_key = iso_timestamp(last_seen)
                if state["notified"].get(record_type) != notification_key:
                    notifications.append(
                        (
                            item["name"],
                            f"{item['name']}の記録が{format_duration(elapsed)}ありません。\n"
                            f"最終記録: {format_jst_timestamp(last_seen)}",
                            record_type,
                            notification_key,
                        )
                    )
        elif observed is None and range_duration >= item["threshold"]:
            # With no previous cache entry, the snapshot must cover the threshold
            # before absence alone can prove that the item is overdue.
            elapsed = range_duration
            notification_key = iso_timestamp(generated_at - elapsed)
            if state["notified"].get(record_type) != notification_key:
                notifications.append(
                    (
                        item["name"],
                        f"取得した{format_duration(range_duration)}のフィード内に"
                        f"{item['name']}の記録が見つかりません。",
                        record_type,
                        notification_key,
                    )
                )

    return notifications


def main() -> None:
    """PiyoLogの記録を確認し、必要な通知を送信する。"""
    feed_url = os.environ.get("PIYOLOG_FEED_URL", "").strip()
    ntfy_url = os.environ.get("NTFY_URL", "").strip()
    if not feed_url:
        raise CheckError("PIYOLOG_FEED_URL is required")
    if not ntfy_url:
        raise CheckError("NTFY_URL is required")

    config_path = Path(os.environ.get("CONFIG_PATH", "config/items.yml"))
    state_path = Path(os.environ.get("STATE_PATH", ".cache/piyolog-state.json"))

    items = load_config(config_path)
    state = load_state(state_path)
    try:
        records, generated_at, range_duration = load_feed(feed_url)
    except CheckError as exc:
        if not state["feed_error_notified"]:
            message = (
                "PiyoLogのデータフィードを取得できませんでした。\n"
                "作成から90日経過した期限切れ、通信障害、またはフィード形式の問題が考えられます。"
                "フィードを確認し、必要なら再作成してPIYOLOG_FEED_URLを更新してください。\n"
                f"詳細: {exc}"
            )
            send_notification(ntfy_url, FEED_ERROR_TITLE, message)
            state["feed_error_notified"] = True
            save_state(state_path, state)
        raise

    state["feed_error_notified"] = False
    notifications = evaluate(items, records, generated_at, range_duration, state)

    for name, message, record_type, notification_key in notifications:
        send_notification(ntfy_url, NTFY_TITLE, message)
        state["notified"][record_type] = notification_key

    save_state(state_path, state)
    logger.info(
        "Checked %s item(s); sent %s notification(s).",
        len(items),
        len(notifications),
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        main()
    except CheckError as exc:
        logger.error("%s", exc)
        raise SystemExit(1)
