"""Data models, payload builders, and log summary helpers for Baby Feed Timer.

This module has zero external dependencies so it can be shared between the
Home Assistant custom component and the standalone CLI verification script.
"""

from datetime import datetime, timedelta, timezone
import uuid
from typing import Any, Dict, List, Optional, Tuple

from .const import (
    APP_VERSION,
    BREAST_BOTH,
    BREAST_LEFT,
    BREAST_RIGHT,
    BREAST_SIDE_MAP,
    BREAST_SIDE_NAMES,
    DEFAULT_ANDROID_VERSION,
    DEFAULT_USER_STRING,
    DIAPER_CONDITION_MAP,
    DIAPER_CONDITION_NAMES,
    DIAPER_DIRTY,
    DIAPER_WET,
    DIAPER_WET_AND_DIRTY,
    LOG_TYPE_BOTTLE,
    LOG_TYPE_BREAST,
    LOG_TYPE_DIAPER,
    LOG_TYPE_EXPRESS,
    LOG_TYPE_GROWTH,
    LOG_TYPE_NAMES,
    LOG_TYPE_SLEEP,
    LOG_TYPE_SOLID,
    MILK_TYPE_BREAST_MILK,
    MILK_TYPE_FORMULA,
    MILK_TYPE_MAP,
    MILK_TYPE_NAMES,
    ML_PER_FL_OZ,
    SOLID_LIKED,
    SOLID_REACTION_MAP,
    SYNC_TYPE_CREATE,
    SYNC_TYPE_DELETE,
)


def utc_now() -> datetime:
    """Return current timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def format_sync_timestamp(dt: Optional[datetime]) -> Optional[str]:
    """Format a datetime as ISO-8601 UTC with millisecond precision (`...SSS'Z'`)."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    ms = dt.microsecond // 1000
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + "{:03d}Z".format(ms)


def parse_sync_timestamp(value: Optional[str]) -> Optional[datetime]:
    """Parse an ISO-8601 UTC timestamp string returned by Baby Feed Timer."""
    if not value or not isinstance(value, str):
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1]
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def new_sync_id() -> str:
    """Generate a lowercase UUID v4 string matching Android SyncManager."""
    return str(uuid.uuid4())


def _base_record(
    child_sync_id: str,
    log_type: int,
    start_time: Optional[datetime] = None,
    end_time: Optional[datetime] = None,
    sync_id: Optional[str] = None,
    sync_type: int = SYNC_TYPE_CREATE,
    edit_time: Optional[datetime] = None,
    amount: float = 0.0,
    breast: int = 0,
    diaper: int = 0,
    duration: int = 0,
    milk_type: int = 0,
    notes: Optional[str] = None,
    data_overrides: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build a SyncRecord JSON payload matching Android `SyncManager.o()`."""
    now = edit_time or utc_now()
    start = start_time or now

    data_obj = {
        "liked": 0,
        "height": 0.0,
        "weight": 0.0,
        "durationRight": 0,
        "lastBreast": 0,
        "useEstimate": 0,
        "timeBetween": 0,
        "temperature": 0.0,
        "userString": DEFAULT_USER_STRING,
        "appVersion": APP_VERSION,
        "androidVersion": DEFAULT_ANDROID_VERSION,
    }
    if data_overrides:
        for key, val in data_overrides.items():
            if val is not None:
                data_obj[key] = val

    record: Dict[str, Any] = {
        "amount": float(amount),
        "breast": int(breast),
        "diaper": int(diaper),
        "duration": int(duration),
        "startDate": format_sync_timestamp(start),
        "exported": False,
        "logType": int(log_type),
        "milkType": int(milk_type),
        "syncEditDate": format_sync_timestamp(now),
        "syncId": sync_id or new_sync_id(),
        "syncType": int(sync_type),
        "childSyncId": child_sync_id,
        "gender": 0,
        "data": data_obj,
    }

    if end_time is not None:
        record["endDate"] = format_sync_timestamp(end_time)
    if notes:
        record["notes"] = str(notes)

    return record


def build_diaper_log(
    child_sync_id: str,
    condition: str = "wet",
    start_time: Optional[datetime] = None,
    notes: Optional[str] = None,
    sync_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a diaper log record (`logType = 8`)."""
    cond_key = condition.strip().lower()
    if cond_key not in DIAPER_CONDITION_MAP:
        raise ValueError(
            "Invalid diaper condition '{}'. Expected one of: {}".format(
                condition, ", ".join(sorted(DIAPER_CONDITION_MAP.keys()))
            )
        )
    return _base_record(
        child_sync_id=child_sync_id,
        log_type=LOG_TYPE_DIAPER,
        start_time=start_time,
        sync_id=sync_id,
        diaper=DIAPER_CONDITION_MAP[cond_key],
        notes=notes,
    )


def build_bottle_log(
    child_sync_id: str,
    amount_ml: Optional[float] = None,
    amount_oz: Optional[float] = None,
    milk_type: str = "formula",
    start_time: Optional[datetime] = None,
    notes: Optional[str] = None,
    sync_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a bottle feed log record (`logType = 2`)."""
    if amount_ml is None and amount_oz is None:
        raise ValueError("Either amount_ml or amount_oz must be provided")
    if amount_ml is None:
        amount_ml = round(float(amount_oz) * ML_PER_FL_OZ, 1)  # type: ignore[arg-type]
    else:
        amount_ml = round(float(amount_ml), 1)
    if amount_ml < 0:
        raise ValueError("Bottle amount must be non-negative")

    milk_key = milk_type.strip().lower()
    if milk_key not in MILK_TYPE_MAP:
        raise ValueError(
            "Invalid milk_type '{}'. Expected 'breast_milk' or 'formula'".format(
                milk_type
            )
        )
    return _base_record(
        child_sync_id=child_sync_id,
        log_type=LOG_TYPE_BOTTLE,
        start_time=start_time,
        sync_id=sync_id,
        amount=amount_ml,
        milk_type=MILK_TYPE_MAP[milk_key],
        notes=notes,
    )


def build_breast_feed_log(
    child_sync_id: str,
    side: str = "left",
    duration_seconds: int = 0,
    duration_right_seconds: int = 0,
    last_breast: Optional[str] = None,
    start_time: Optional[datetime] = None,
    end_time: Optional[datetime] = None,
    notes: Optional[str] = None,
    sync_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a breastfeeding log record (`logType = 1`)."""
    side_key = side.strip().lower()
    if side_key not in BREAST_SIDE_MAP:
        raise ValueError(
            "Invalid side '{}'. Expected 'left', 'right', or 'both'".format(side)
        )
    breast_code = BREAST_SIDE_MAP[side_key]

    now = utc_now()
    if start_time is None and end_time is None:
        end = now
        total_sec = max(0, int(duration_seconds)) + (
            max(0, int(duration_right_seconds)) if breast_code == BREAST_BOTH else 0
        )
        start = end - timedelta(seconds=total_sec)
    elif start_time is not None and end_time is None:
        start = start_time
        total_sec = max(0, int(duration_seconds)) + (
            max(0, int(duration_right_seconds)) if breast_code == BREAST_BOTH else 0
        )
        end = start + timedelta(seconds=total_sec)
    elif start_time is None and end_time is not None:
        end = end_time
        total_sec = max(0, int(duration_seconds)) + (
            max(0, int(duration_right_seconds)) if breast_code == BREAST_BOTH else 0
        )
        start = end - timedelta(seconds=total_sec)
    else:
        start = start_time  # type: ignore[assignment]
        end = end_time  # type: ignore[assignment]
        if duration_seconds <= 0:
            duration_seconds = max(0, int((end - start).total_seconds()))

    last_breast_code = BREAST_LEFT
    if last_breast is not None:
        lb_key = last_breast.strip().lower()
        last_breast_code = BREAST_RIGHT if lb_key == "right" else BREAST_LEFT
    elif breast_code == BREAST_RIGHT:
        last_breast_code = BREAST_RIGHT
    elif breast_code == BREAST_BOTH:
        last_breast_code = BREAST_RIGHT

    return _base_record(
        child_sync_id=child_sync_id,
        log_type=LOG_TYPE_BREAST,
        start_time=start,
        end_time=end,
        sync_id=sync_id,
        breast=breast_code,
        duration=max(0, int(duration_seconds)),
        milk_type=MILK_TYPE_BREAST_MILK,
        notes=notes,
        data_overrides={
            "durationRight": max(0, int(duration_right_seconds))
            if breast_code == BREAST_BOTH
            else 0,
            "lastBreast": last_breast_code,
        },
    )


def build_express_log(
    child_sync_id: str,
    amount_ml: Optional[float] = None,
    amount_oz: Optional[float] = None,
    side: str = "both",
    duration_seconds: int = 0,
    start_time: Optional[datetime] = None,
    notes: Optional[str] = None,
    sync_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Build an express/pumping log record (`logType = 4`)."""
    if amount_ml is None and amount_oz is None:
        raise ValueError("Either amount_ml or amount_oz must be provided")
    if amount_ml is None:
        amount_ml = round(float(amount_oz) * ML_PER_FL_OZ, 1)  # type: ignore[arg-type]
    else:
        amount_ml = round(float(amount_ml), 1)

    side_key = side.strip().lower()
    if side_key not in BREAST_SIDE_MAP:
        raise ValueError(
            "Invalid side '{}'. Expected 'left', 'right', or 'both'".format(side)
        )
    return _base_record(
        child_sync_id=child_sync_id,
        log_type=LOG_TYPE_EXPRESS,
        start_time=start_time,
        sync_id=sync_id,
        amount=amount_ml,
        breast=BREAST_SIDE_MAP[side_key],
        duration=max(0, int(duration_seconds)),
        notes=notes,
    )


def build_sleep_log(
    child_sync_id: str,
    duration_seconds: Optional[int] = None,
    start_time: Optional[datetime] = None,
    end_time: Optional[datetime] = None,
    notes: Optional[str] = None,
    sync_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a sleep log record (`logType = 64`)."""
    now = utc_now()
    if start_time is not None and end_time is not None:
        start = start_time
        end = end_time
        dur = max(0, int((end - start).total_seconds()))
    elif start_time is not None and duration_seconds is not None:
        start = start_time
        dur = max(0, int(duration_seconds))
        end = start + timedelta(seconds=dur)
    elif duration_seconds is not None:
        end = end_time or now
        dur = max(0, int(duration_seconds))
        start = end - timedelta(seconds=dur)
    else:
        raise ValueError("Provide either duration_seconds or both start_time and end_time")

    return _base_record(
        child_sync_id=child_sync_id,
        log_type=LOG_TYPE_SLEEP,
        start_time=start,
        end_time=end,
        sync_id=sync_id,
        duration=dur,
        notes=notes,
    )


def build_solid_log(
    child_sync_id: str,
    title: str,
    reaction: str = "liked",
    start_time: Optional[datetime] = None,
    notes: Optional[str] = None,
    sync_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a solid food log record (`logType = 16`)."""
    if not title or not title.strip():
        raise ValueError("Solid food title cannot be empty")
    react_key = reaction.strip().lower()
    if react_key not in SOLID_REACTION_MAP:
        raise ValueError(
            "Invalid reaction '{}'. Expected 'liked', 'neutral', or 'disliked'".format(
                reaction
            )
        )
    return _base_record(
        child_sync_id=child_sync_id,
        log_type=LOG_TYPE_SOLID,
        start_time=start_time,
        sync_id=sync_id,
        notes=notes,
        data_overrides={
            "title": title.strip(),
            "liked": SOLID_REACTION_MAP.get(react_key, SOLID_LIKED),
        },
    )


def build_growth_log(
    child_sync_id: str,
    weight_kg: float = 0.0,
    height_cm: float = 0.0,
    start_time: Optional[datetime] = None,
    notes: Optional[str] = None,
    sync_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a growth measurement log record (`logType = 128`)."""
    if weight_kg <= 0 and height_cm <= 0:
        raise ValueError("Provide a positive weight_kg and/or height_cm")
    return _base_record(
        child_sync_id=child_sync_id,
        log_type=LOG_TYPE_GROWTH,
        start_time=start_time,
        sync_id=sync_id,
        notes=notes,
        data_overrides={
            "weight": round(float(weight_kg), 3),
            "height": round(float(height_cm), 2),
        },
    )


def build_delete_log(
    child_sync_id: str,
    target_sync_id: str,
    edit_time: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Build a tombstone deletion record (`syncType = 1`) for an existing log."""
    if not target_sync_id or not target_sync_id.strip():
        raise ValueError("target_sync_id is required to delete a log")
    return _base_record(
        child_sync_id=child_sync_id,
        log_type=0,
        sync_id=target_sync_id.strip(),
        sync_type=SYNC_TYPE_DELETE,
        edit_time=edit_time,
    )


def find_last_bottle_feed(
    logs: List[Dict[str, Any]],
    target_sync_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Locate the target bottle feed entry (or verify the latest feed is a bottle).

    When `target_sync_id` is omitted, checks the most recent feed (`logType` 1 or 2)
    and ensures it is a bottle feed (`logType` 2) so we never silently edit an older
    bottle when the latest feed was actually a breast feed.
    """
    if target_sync_id:
        wanted = target_sync_id.strip()
        for item in logs:
            if str(item.get("syncId") or "") == wanted:
                if int(item.get("logType") or 0) != LOG_TYPE_BOTTLE:
                    raise ValueError(
                        "Log entry '{}' is not a bottle feed (logType={})".format(
                            wanted, item.get("logType")
                        )
                    )
                return item
        raise ValueError("No log entry found with sync_id '{}'".format(wanted))

    def _sort_key(item: Dict[str, Any]) -> datetime:
        dt = parse_sync_timestamp(item.get("startDate")) or parse_sync_timestamp(
            item.get("syncEditDate")
        )
        return dt or datetime.min.replace(tzinfo=timezone.utc)

    sorted_logs = sorted(logs, key=_sort_key, reverse=True)
    for item in sorted_logs:
        lt = item.get("logType")
        if lt in (LOG_TYPE_BOTTLE, LOG_TYPE_BREAST):
            if lt != LOG_TYPE_BOTTLE:
                raise ValueError(
                    "The most recent feed is not a bottle feed (logType={})".format(lt)
                )
            return item

    raise ValueError("No feed entries found to update")


def build_update_bottle_records(
    child_sync_id: str,
    existing_log: Dict[str, Any],
    amount_ml: Optional[float] = None,
    amount_oz: Optional[float] = None,
    add_ml: Optional[float] = None,
    milk_type: Optional[str] = None,
    notes: Optional[str] = None,
    edit_time: Optional[datetime] = None,
    new_id: Optional[str] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Build atomic (delete_record, create_record) pair matching Android edit sync.

    Preserves the original `startDate`, `milkType` (unless overridden), and `notes`
    (unless overridden). Assigns `syncEditDate` 1ms later on the replacement record
    so remote clients replaying `syncEditDate ASC` always process delete before add.
    """
    if int(existing_log.get("logType") or 0) != LOG_TYPE_BOTTLE:
        raise ValueError("Existing log entry is not a bottle feed")

    old_sync_id = existing_log.get("syncId")
    if not old_sync_id:
        raise ValueError("Existing bottle feed is missing syncId")

    provided = [v is not None for v in (amount_ml, amount_oz, add_ml)]
    if not any(provided):
        raise ValueError("Provide one of amount_ml, amount_oz, or add_ml")
    if sum(1 for p in provided if p) > 1:
        raise ValueError("Provide only one of amount_ml, amount_oz, or add_ml")

    old_amount_ml = float(existing_log.get("amount") or 0.0)
    if add_ml is not None:
        new_amount_ml = round(old_amount_ml + float(add_ml), 1)
    elif amount_ml is not None:
        new_amount_ml = round(float(amount_ml), 1)
    else:
        new_amount_ml = round(float(amount_oz) * ML_PER_FL_OZ, 1)  # type: ignore[arg-type]

    if new_amount_ml < 0:
        raise ValueError(
            "Resulting bottle amount ({} mL) must be non-negative".format(new_amount_ml)
        )

    if milk_type is not None:
        resolved_milk_type = milk_type
    else:
        old_milk_code = int(existing_log.get("milkType") or MILK_TYPE_FORMULA)
        resolved_milk_type = MILK_TYPE_NAMES.get(old_milk_code, "formula")

    resolved_notes = notes if notes is not None else existing_log.get("notes")
    orig_start = parse_sync_timestamp(existing_log.get("startDate"))

    now = edit_time or utc_now()
    delete_rec = build_delete_log(
        child_sync_id=child_sync_id,
        target_sync_id=str(old_sync_id),
        edit_time=now,
    )
    create_rec = build_bottle_log(
        child_sync_id=child_sync_id,
        amount_ml=new_amount_ml,
        milk_type=resolved_milk_type,
        start_time=orig_start,
        notes=resolved_notes,
        sync_id=new_id,
    )
    create_rec["syncEditDate"] = format_sync_timestamp(now + timedelta(milliseconds=1))
    return delete_rec, create_rec


def summarize_logs(
    logs: List[Dict[str, Any]],
    now_local: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Compute Home Assistant sensor summary statistics from synced log entries."""
    ref_now = now_local or utc_now()
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)
    local_tz = ref_now.tzinfo
    today_date = ref_now.date()

    # Sort descending by startDate (fallback to syncEditDate)
    def _sort_key(item: Dict[str, Any]) -> datetime:
        dt = parse_sync_timestamp(item.get("startDate")) or parse_sync_timestamp(
            item.get("syncEditDate")
        )
        return dt or datetime.min.replace(tzinfo=timezone.utc)

    sorted_logs = sorted(logs, key=_sort_key, reverse=True)

    last_feed: Optional[Dict[str, Any]] = None
    recent_feeds: List[Dict[str, Any]] = []
    last_diaper: Optional[Dict[str, Any]] = None
    last_sleep: Optional[Dict[str, Any]] = None
    last_express: Optional[Dict[str, Any]] = None
    last_log: Optional[Dict[str, Any]] = sorted_logs[0] if sorted_logs else None

    bottle_ml_today = 0.0
    bottle_count_today = 0
    breast_count_today = 0
    breast_seconds_today = 0
    express_ml_today = 0.0
    diaper_wet_today = 0
    diaper_dirty_today = 0
    diaper_mixed_today = 0
    sleep_seconds_today = 0

    for entry in sorted_logs:
        log_type = entry.get("logType")
        start_dt = parse_sync_timestamp(entry.get("startDate"))
        is_today = (
            start_dt is not None and start_dt.astimezone(local_tz).date() == today_date
        )

        if log_type in (LOG_TYPE_BREAST, LOG_TYPE_BOTTLE):
            if last_feed is None:
                last_feed = entry
            if len(recent_feeds) < 2:
                recent_feeds.append(entry)
        if log_type == LOG_TYPE_DIAPER and last_diaper is None:
            last_diaper = entry
        if log_type == LOG_TYPE_SLEEP and last_sleep is None:
            last_sleep = entry
        if log_type == LOG_TYPE_EXPRESS and last_express is None:
            last_express = entry

        if not is_today:
            continue

        if log_type == LOG_TYPE_BOTTLE:
            bottle_count_today += 1
            bottle_ml_today += float(entry.get("amount") or 0.0)
        elif log_type == LOG_TYPE_BREAST:
            breast_count_today += 1
            breast_seconds_today += int(entry.get("duration") or 0)
            data = entry.get("data") or {}
            if entry.get("breast") == BREAST_BOTH:
                breast_seconds_today += int(data.get("durationRight") or 0)
        elif log_type == LOG_TYPE_EXPRESS:
            express_ml_today += float(entry.get("amount") or 0.0)
        elif log_type == LOG_TYPE_DIAPER:
            diaper_code = int(entry.get("diaper") or 0)
            if diaper_code == DIAPER_WET:
                diaper_wet_today += 1
            elif diaper_code == DIAPER_DIRTY:
                diaper_dirty_today += 1
            elif diaper_code == DIAPER_WET_AND_DIRTY:
                diaper_mixed_today += 1
        elif log_type == LOG_TYPE_SLEEP:
            sleep_seconds_today += int(entry.get("duration") or 0)

    def _entry_summary(entry: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if not entry:
            return None
        lt = entry.get("logType")
        data = entry.get("data") or {}
        info: Dict[str, Any] = {
            "sync_id": entry.get("syncId"),
            "log_type": LOG_TYPE_NAMES.get(lt, str(lt)),
            "start_time": parse_sync_timestamp(entry.get("startDate")),
            "end_time": parse_sync_timestamp(entry.get("endDate")),
            "notes": entry.get("notes") or "",
        }
        if lt == LOG_TYPE_BOTTLE:
            info["amount_ml"] = round(float(entry.get("amount") or 0.0), 1)
            info["amount_oz"] = round(info["amount_ml"] / ML_PER_FL_OZ, 2)
            info["milk_type"] = MILK_TYPE_NAMES.get(
                int(entry.get("milkType") or MILK_TYPE_BREAST_MILK), "breast_milk"
            )
        elif lt == LOG_TYPE_BREAST:
            info["side"] = BREAST_SIDE_NAMES.get(int(entry.get("breast") or 0), "left")
            info["duration_seconds"] = int(entry.get("duration") or 0)
            if int(entry.get("breast") or 0) == BREAST_BOTH:
                info["duration_right_seconds"] = int(data.get("durationRight") or 0)
        elif lt == LOG_TYPE_DIAPER:
            info["condition"] = DIAPER_CONDITION_NAMES.get(
                int(entry.get("diaper") or DIAPER_WET), "wet"
            )
        elif lt == LOG_TYPE_SLEEP:
            info["duration_seconds"] = int(entry.get("duration") or 0)
            info["duration_minutes"] = round(info["duration_seconds"] / 60.0, 1)
        elif lt == LOG_TYPE_EXPRESS:
            info["amount_ml"] = round(float(entry.get("amount") or 0.0), 1)
            info["side"] = BREAST_SIDE_NAMES.get(int(entry.get("breast") or 0), "both")
        return info

    def _fmt_num(val: float, decimals: int = 1) -> str:
        rounded = round(float(val), decimals)
        if rounded == int(rounded):
            return str(int(rounded))
        return "{:.{}f}".format(rounded, decimals).rstrip("0").rstrip(".")

    def _fmt_ago(dt: Optional[datetime]) -> str:
        if dt is None:
            return "unknown time ago"
        diff_sec = max(0, int((ref_now - dt.astimezone(local_tz)).total_seconds()))
        total_mins = diff_sec // 60
        if total_mins == 0:
            return "just now"
        hrs = total_mins // 60
        mins = total_mins % 60
        if hrs == 0:
            return "{} min ago".format(mins)
        hr_word = "hour" if hrs == 1 else "hours"
        if mins == 0:
            return "{} {} ago".format(hrs, hr_word)
        return "{} {} {} min ago".format(hrs, hr_word, mins)

    def _fmt_feed_line(summary: Dict[str, Any]) -> str:
        ago = _fmt_ago(summary.get("start_time"))
        ltype = summary.get("log_type")
        if ltype == "bottle":
            ml = _fmt_num(summary.get("amount_ml", 0.0), 1)
            return "{} mL {}".format(ml, ago)
        if ltype == "breast":
            total_sec = int(summary.get("duration_seconds") or 0) + int(
                summary.get("duration_right_seconds") or 0
            )
            mins = int(round(total_sec / 60.0))
            return "{} min feed {}".format(mins, ago)
        return "feed {}".format(ago)

    today_total_str = "today: {} mL".format(_fmt_num(bottle_ml_today, 1))

    recent_feed_summaries: List[Dict[str, Any]] = []
    for f_entry in recent_feeds:
        f_sum = _entry_summary(f_entry)
        if f_sum:
            recent_feed_summaries.append(f_sum)

    if not recent_feed_summaries:
        last_feed_summary_text = "No feeds logged"
    else:
        parts = [_fmt_feed_line(recent_feed_summaries[0])]
        if len(recent_feed_summaries) >= 2:
            t0 = recent_feed_summaries[0].get("start_time")
            t1 = recent_feed_summaries[1].get("start_time")
            if t0 is not None and t1 is not None and (t0 - t1) <= timedelta(hours=2):
                parts.append("previous: {}".format(_fmt_feed_line(recent_feed_summaries[1])))
        parts.append(today_total_str)
        last_feed_summary_text = "; ".join(parts)

    # Respect Home Assistant's 255-character entity state limit
    if len(last_feed_summary_text) > 255:
        last_feed_summary_text = last_feed_summary_text[:252] + "..."

    return {
        "total_logs_fetched": len(sorted_logs),
        "last_log": _entry_summary(last_log),
        "last_feed": _entry_summary(last_feed),
        "recent_feeds": recent_feed_summaries,
        "last_feed_summary": last_feed_summary_text,
        "last_diaper": _entry_summary(last_diaper),
        "last_sleep": _entry_summary(last_sleep),
        "last_express": _entry_summary(last_express),
        "bottle_ml_today": round(bottle_ml_today, 1),
        "bottle_oz_today": round(bottle_ml_today / ML_PER_FL_OZ, 2),
        "bottle_count_today": bottle_count_today,
        "breast_count_today": breast_count_today,
        "breast_minutes_today": round(breast_seconds_today / 60.0, 1),
        "feeds_today": bottle_count_today + breast_count_today,
        "express_ml_today": round(express_ml_today, 1),
        "diapers_today": diaper_wet_today + diaper_dirty_today + diaper_mixed_today,
        "diaper_wet_today": diaper_wet_today,
        "diaper_dirty_today": diaper_dirty_today,
        "diaper_mixed_today": diaper_mixed_today,
        "sleep_minutes_today": round(sleep_seconds_today / 60.0, 1),
    }


def extract_children_list(child_logs: List[Dict[str, Any]]) -> List[Tuple[str, str]]:
    """Return list of `(sync_id, display_name)` tuples from `/auth/sync/childLogs`."""
    result: List[Tuple[str, str]] = []
    for item in child_logs:
        sync_id = item.get("syncId")
        name = item.get("name") or "Baby"
        if sync_id:
            result.append((str(sync_id), str(name)))
    return result
