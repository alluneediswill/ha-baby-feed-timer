"""Unit tests for Baby Feed Timer payload builders and log summary computation."""

from datetime import datetime, timedelta, timezone
import unittest

from tests._loader import load_bft_modules

CONST, MODELS, _ = load_bft_modules()

CHILD_ID = "11111111-2222-4333-8444-555555555555"


class TestPayloadBuilders(unittest.TestCase):
    """Verify SyncRecord JSON payloads match Android SyncManager schema."""

    def test_timestamp_format_and_parse_roundtrip(self):
        dt = datetime(2026, 12, 12, 23, 29, 38, 85123, tzinfo=timezone.utc)
        formatted = MODELS.format_sync_timestamp(dt)
        self.assertEqual(formatted, "2026-12-12T23:29:38.085Z")
        parsed = MODELS.parse_sync_timestamp(formatted)
        self.assertEqual(parsed, datetime(2026, 12, 12, 23, 29, 38, 85000, tzinfo=timezone.utc))

    def test_diaper_payload_wet_dirty_mixed(self):
        t = datetime(2026, 12, 12, 13, 54, 0, tzinfo=timezone.utc)
        for cond, expected_code in (
            ("wet", CONST.DIAPER_WET),
            ("dirty", CONST.DIAPER_DIRTY),
            ("wet_and_dirty", CONST.DIAPER_WET_AND_DIRTY),
            ("mixed", CONST.DIAPER_WET_AND_DIRTY),
        ):
            rec = MODELS.build_diaper_log(CHILD_ID, cond, start_time=t, notes="nursery")
            self.assertEqual(rec["logType"], CONST.LOG_TYPE_DIAPER)
            self.assertEqual(rec["syncType"], CONST.SYNC_TYPE_CREATE)
            self.assertEqual(rec["diaper"], expected_code)
            self.assertEqual(rec["childSyncId"], CHILD_ID)
            self.assertEqual(rec["startDate"], "2026-12-12T13:54:00.000Z")
            self.assertEqual(rec["notes"], "nursery")
            self.assertNotIn("endDate", rec)
            self.assertEqual(rec["data"]["appVersion"], CONST.APP_VERSION)
            self.assertTrue(len(rec["syncId"]) == 36)

    def test_diaper_invalid_condition(self):
        with self.assertRaises(ValueError):
            MODELS.build_diaper_log(CHILD_ID, "invalid")

    def test_bottle_payload_ml_and_oz(self):
        rec_ml = MODELS.build_bottle_log(CHILD_ID, amount_ml=110, milk_type="formula")
        self.assertEqual(rec_ml["logType"], CONST.LOG_TYPE_BOTTLE)
        self.assertEqual(rec_ml["amount"], 110.0)
        self.assertEqual(rec_ml["milkType"], CONST.MILK_TYPE_FORMULA)
        self.assertNotIn("notes", rec_ml)

        rec_oz = MODELS.build_bottle_log(CHILD_ID, amount_oz=4, milk_type="breast_milk")
        self.assertEqual(rec_oz["milkType"], CONST.MILK_TYPE_BREAST_MILK)
        self.assertAlmostEqual(rec_oz["amount"], 118.3, places=1)

    def test_breast_feed_single_and_dual(self):
        end = datetime(2026, 12, 12, 15, 30, 0, tzinfo=timezone.utc)
        rec_left = MODELS.build_breast_feed_log(
            CHILD_ID, side="left", duration_seconds=600, end_time=end
        )
        self.assertEqual(rec_left["logType"], CONST.LOG_TYPE_BREAST)
        self.assertEqual(rec_left["breast"], CONST.BREAST_LEFT)
        self.assertEqual(rec_left["duration"], 600)
        self.assertEqual(rec_left["startDate"], "2026-12-12T15:20:00.000Z")
        self.assertEqual(rec_left["endDate"], "2026-12-12T15:30:00.000Z")

        rec_both = MODELS.build_breast_feed_log(
            CHILD_ID,
            side="both",
            duration_seconds=480,
            duration_right_seconds=420,
            last_breast="right",
            end_time=end,
        )
        self.assertEqual(rec_both["breast"], CONST.BREAST_BOTH)
        self.assertEqual(rec_both["duration"], 480)
        self.assertEqual(rec_both["data"]["durationRight"], 420)
        self.assertEqual(rec_both["data"]["lastBreast"], CONST.BREAST_RIGHT)
        self.assertEqual(rec_both["startDate"], "2026-12-12T15:15:00.000Z")

    def test_sleep_express_solid_growth_and_delete(self):
        end = datetime(2026, 12, 12, 18, 0, 0, tzinfo=timezone.utc)
        sleep = MODELS.build_sleep_log(CHILD_ID, duration_seconds=5400, end_time=end)
        self.assertEqual(sleep["logType"], CONST.LOG_TYPE_SLEEP)
        self.assertEqual(sleep["duration"], 5400)
        self.assertEqual(sleep["startDate"], "2026-12-12T16:30:00.000Z")
        self.assertEqual(sleep["endDate"], "2026-12-12T18:00:00.000Z")

        express = MODELS.build_express_log(CHILD_ID, amount_ml=95, side="both", duration_seconds=900)
        self.assertEqual(express["logType"], CONST.LOG_TYPE_EXPRESS)
        self.assertEqual(express["amount"], 95.0)
        self.assertEqual(express["breast"], CONST.BREAST_BOTH)

        solid = MODELS.build_solid_log(CHILD_ID, title="Avocado", reaction="disliked")
        self.assertEqual(solid["logType"], CONST.LOG_TYPE_SOLID)
        self.assertEqual(solid["data"]["title"], "Avocado")
        self.assertEqual(solid["data"]["liked"], CONST.SOLID_DISLIKED)

        growth = MODELS.build_growth_log(CHILD_ID, weight_kg=6.45, height_cm=62.5)
        self.assertEqual(growth["logType"], CONST.LOG_TYPE_GROWTH)
        self.assertEqual(growth["data"]["weight"], 6.45)
        self.assertEqual(growth["data"]["height"], 62.5)

        tombstone = MODELS.build_delete_log(CHILD_ID, "target-uuid-123")
        self.assertEqual(tombstone["syncType"], CONST.SYNC_TYPE_DELETE)
        self.assertEqual(tombstone["syncId"], "target-uuid-123")
        self.assertEqual(tombstone["childSyncId"], CHILD_ID)


class TestSummarizeLogs(unittest.TestCase):
    """Verify HA sensor summary calculations across timezones and log types."""

    def test_daily_totals_and_latest_entries(self):
        pst = timezone(timedelta(hours=-8))
        now_local = datetime(2026, 12, 12, 19, 0, 0, tzinfo=pst)

        logs = [
            # Yesterday in PST (2026-12-11 22:00 PST = 2026-12-12 06:00 UTC) -> excluded from today totals
            {
                "syncId": "old-bottle",
                "logType": CONST.LOG_TYPE_BOTTLE,
                "amount": 150,
                "milkType": CONST.MILK_TYPE_FORMULA,
                "startDate": "2026-12-12T06:00:00.000Z",
            },
            # Today in PST: bottle 110ml at 15:00 PST (23:00 UTC)
            {
                "syncId": "today-bottle",
                "logType": CONST.LOG_TYPE_BOTTLE,
                "amount": 110,
                "milkType": CONST.MILK_TYPE_FORMULA,
                "startDate": "2026-12-12T23:00:00.000Z",
                "notes": "good feed",
            },
            # Today in PST: wet diaper at 16:00 PST (2026-12-13 00:00 UTC)
            {
                "syncId": "today-diaper-1",
                "logType": CONST.LOG_TYPE_DIAPER,
                "diaper": CONST.DIAPER_WET,
                "startDate": "2026-12-13T00:00:00.000Z",
            },
            # Today in PST: mixed diaper at 17:30 PST (2026-12-13 01:30 UTC)
            {
                "syncId": "today-diaper-2",
                "logType": CONST.LOG_TYPE_DIAPER,
                "diaper": CONST.DIAPER_WET_AND_DIRTY,
                "startDate": "2026-12-13T01:30:00.000Z",
            },
            # Today in PST: 90 min sleep
            {
                "syncId": "today-sleep",
                "logType": CONST.LOG_TYPE_SLEEP,
                "duration": 5400,
                "startDate": "2026-12-12T20:00:00.000Z",
                "endDate": "2026-12-12T21:30:00.000Z",
            },
        ]

        summary = MODELS.summarize_logs(logs, now_local=now_local)
        self.assertEqual(summary["bottle_ml_today"], 110.0)
        self.assertEqual(summary["feeds_today"], 1)
        self.assertEqual(summary["diapers_today"], 2)
        self.assertEqual(summary["diaper_wet_today"], 1)
        self.assertEqual(summary["diaper_mixed_today"], 1)
        self.assertEqual(summary["sleep_minutes_today"], 90.0)
        self.assertEqual(summary["last_feed"]["sync_id"], "today-bottle")
        self.assertEqual(summary["last_feed"]["milk_type"], "formula")
        self.assertEqual(summary["last_diaper"]["sync_id"], "today-diaper-2")
        self.assertEqual(summary["last_diaper"]["condition"], "wet_and_dirty")
        self.assertEqual(summary["last_log"]["sync_id"], "today-diaper-2")
        self.assertEqual(len(summary["recent_feeds"]), 2)
        # Previous feed was yesterday at 10 PM (>2 hours before 3 PM), so omitted
        # now_local is 7:00 PM PST; latest feed was 3:00 PM PST (4 hours ago)
        self.assertEqual(
            summary["last_feed_summary"],
            "110 mL 4 hours ago; today: 110 mL",
        )

    def test_last_feed_summary_variants(self):
        pst = timezone(timedelta(hours=-8))
        now_local = datetime(2026, 12, 12, 19, 0, 0, tzinfo=pst)  # 7:00 PM PST

        # 0 feeds
        empty = MODELS.summarize_logs([], now_local=now_local)
        self.assertEqual(empty["last_feed_summary"], "No feeds logged")
        self.assertEqual(empty["recent_feeds"], [])

        # 1 timed feed (no formula/breast mention; 2:15 PM -> 4 hours 45 min ago)
        one_feed = MODELS.summarize_logs(
            [
                {
                    "syncId": "bf-1",
                    "logType": CONST.LOG_TYPE_BREAST,
                    "breast": CONST.BREAST_LEFT,
                    "duration": 900,
                    "startDate": "2026-12-12T22:15:00.000Z",  # 2:15 PM PST
                }
            ],
            now_local=now_local,
        )
        self.assertEqual(
            one_feed["last_feed_summary"],
            "15 min feed 4 hours 45 min ago; today: 0 mL",
        )

        # 2 feeds within 2 hours (1h 35m apart): both included with relative age + daily total
        within_2h = MODELS.summarize_logs(
            [
                {
                    "syncId": "bf-both",
                    "logType": CONST.LOG_TYPE_BREAST,
                    "breast": CONST.BREAST_BOTH,
                    "duration": 480,
                    "data": {"durationRight": 420, "lastBreast": CONST.BREAST_RIGHT},
                    "startDate": "2026-12-13T01:05:00.000Z",  # 5:05 PM PST (1h 55m ago)
                },
                {
                    "syncId": "bot-1",
                    "logType": CONST.LOG_TYPE_BOTTLE,
                    "amount": 120,
                    "milkType": CONST.MILK_TYPE_BREAST_MILK,
                    "startDate": "2026-12-12T23:30:00.000Z",  # 3:30 PM PST (3h 30m ago)
                },
                # Older 3rd feed today -> contributes to daily total only
                {
                    "syncId": "bot-old",
                    "logType": CONST.LOG_TYPE_BOTTLE,
                    "amount": 90,
                    "milkType": CONST.MILK_TYPE_FORMULA,
                    "startDate": "2026-12-12T17:00:00.000Z",  # 9:00 AM PST
                },
            ],
            now_local=now_local,
        )
        self.assertEqual(len(within_2h["recent_feeds"]), 2)
        self.assertEqual(
            within_2h["last_feed_summary"],
            "15 min feed 1 hour 55 min ago; previous: 120 mL 3 hours 30 min ago; today: 210 mL",
        )
        self.assertLessEqual(len(within_2h["last_feed_summary"]), 255)

        # 2 feeds strictly > 2 hours apart (2h 01m): only latest feed + daily total
        over_2h = MODELS.summarize_logs(
            [
                {
                    "syncId": "bot-latest",
                    "logType": CONST.LOG_TYPE_BOTTLE,
                    "amount": 110,
                    "milkType": CONST.MILK_TYPE_FORMULA,
                    "startDate": "2026-12-13T01:01:00.000Z",  # 5:01 PM PST (1h 59m ago)
                },
                {
                    "syncId": "bot-prev",
                    "logType": CONST.LOG_TYPE_BOTTLE,
                    "amount": 90,
                    "milkType": CONST.MILK_TYPE_FORMULA,
                    "startDate": "2026-12-12T23:00:00.000Z",  # 3:00 PM PST (2h01m earlier)
                },
            ],
            now_local=now_local,
        )
        self.assertEqual(
            over_2h["last_feed_summary"],
            "110 mL 1 hour 59 min ago; today: 200 mL",
        )

        # Exact 2 hours apart (2h 00m): included; also test "just now" and minutes-only
        exact_2h = MODELS.summarize_logs(
            [
                {
                    "syncId": "bot-latest",
                    "logType": CONST.LOG_TYPE_BOTTLE,
                    "amount": 60,
                    "milkType": CONST.MILK_TYPE_FORMULA,
                    "startDate": "2026-12-13T03:00:00.000Z",  # 7:00 PM PST (just now)
                },
                {
                    "syncId": "bot-prev",
                    "logType": CONST.LOG_TYPE_BOTTLE,
                    "amount": 90,
                    "milkType": CONST.MILK_TYPE_FORMULA,
                    "startDate": "2026-12-13T01:00:00.000Z",  # 5:00 PM PST (exact 2h earlier)
                },
            ],
            now_local=now_local,
        )
        self.assertEqual(
            exact_2h["last_feed_summary"],
            "60 mL just now; previous: 90 mL 2 hours ago; today: 150 mL",
        )


class TestUpdateBottleFeed(unittest.TestCase):
    """Verify finding and building atomic edit pairs for the last bottle feed."""

    def test_find_last_bottle_feed_skips_diapers_and_checks_latest_feed(self):
        logs = [
            {
                "syncId": "diaper-newest",
                "logType": CONST.LOG_TYPE_DIAPER,
                "diaper": CONST.DIAPER_WET,
                "startDate": "2026-12-12T23:45:00.000Z",
            },
            {
                "syncId": "bottle-latest",
                "logType": CONST.LOG_TYPE_BOTTLE,
                "amount": 120,
                "milkType": CONST.MILK_TYPE_FORMULA,
                "startDate": "2026-12-12T23:00:00.000Z",
                "notes": "bedtime",
            },
            {
                "syncId": "bottle-older",
                "logType": CONST.LOG_TYPE_BOTTLE,
                "amount": 90,
                "milkType": CONST.MILK_TYPE_FORMULA,
                "startDate": "2026-12-12T20:00:00.000Z",
            },
        ]
        found = MODELS.find_last_bottle_feed(logs)
        self.assertEqual(found["syncId"], "bottle-latest")

        # Explicit target_sync_id finds older bottle
        found_older = MODELS.find_last_bottle_feed(logs, target_sync_id="bottle-older")
        self.assertEqual(found_older["syncId"], "bottle-older")

        # Rejects non-bottle explicit target
        with self.assertRaises(ValueError):
            MODELS.find_last_bottle_feed(logs, target_sync_id="diaper-newest")

    def test_find_last_bottle_feed_rejects_when_latest_feed_is_breast(self):
        logs = [
            {
                "syncId": "breast-latest",
                "logType": CONST.LOG_TYPE_BREAST,
                "breast": CONST.BREAST_LEFT,
                "duration": 600,
                "startDate": "2026-12-12T23:30:00.000Z",
            },
            {
                "syncId": "bottle-older",
                "logType": CONST.LOG_TYPE_BOTTLE,
                "amount": 110,
                "milkType": CONST.MILK_TYPE_FORMULA,
                "startDate": "2026-12-12T20:00:00.000Z",
            },
        ]
        with self.assertRaises(ValueError):
            MODELS.find_last_bottle_feed(logs)

        with self.assertRaises(ValueError):
            MODELS.find_last_bottle_feed([])

    def test_build_update_bottle_records_preserves_metadata_and_orders_edit_dates(self):
        existing = {
            "syncId": "old-bottle-uuid",
            "logType": CONST.LOG_TYPE_BOTTLE,
            "amount": 120.0,
            "milkType": CONST.MILK_TYPE_BREAST_MILK,
            "startDate": "2026-12-12T23:00:00.000Z",
            "notes": "warmed",
        }
        edit_dt = datetime(2026, 12, 12, 23, 15, 0, 100000, tzinfo=timezone.utc)

        del_rec, new_rec = MODELS.build_update_bottle_records(
            CHILD_ID, existing, amount_ml=150, edit_time=edit_dt
        )
        self.assertEqual(del_rec["syncType"], CONST.SYNC_TYPE_DELETE)
        self.assertEqual(del_rec["syncId"], "old-bottle-uuid")
        self.assertEqual(del_rec["syncEditDate"], "2026-12-12T23:15:00.100Z")

        self.assertEqual(new_rec["syncType"], CONST.SYNC_TYPE_CREATE)
        self.assertNotEqual(new_rec["syncId"], "old-bottle-uuid")
        self.assertEqual(new_rec["logType"], CONST.LOG_TYPE_BOTTLE)
        self.assertEqual(new_rec["amount"], 150.0)
        self.assertEqual(new_rec["milkType"], CONST.MILK_TYPE_BREAST_MILK)
        self.assertEqual(new_rec["startDate"], "2026-12-12T23:00:00.000Z")
        self.assertEqual(new_rec["notes"], "warmed")
        self.assertEqual(new_rec["syncEditDate"], "2026-12-12T23:15:00.101Z")

    def test_build_update_bottle_add_ml_oz_and_validation(self):
        existing = {
            "syncId": "old-bottle-uuid",
            "logType": CONST.LOG_TYPE_BOTTLE,
            "amount": 110.0,
            "milkType": CONST.MILK_TYPE_FORMULA,
            "startDate": "2026-12-12T23:00:00.000Z",
        }
        _, added = MODELS.build_update_bottle_records(CHILD_ID, existing, add_ml=30)
        self.assertEqual(added["amount"], 140.0)

        _, subtracted = MODELS.build_update_bottle_records(CHILD_ID, existing, add_ml=-20)
        self.assertEqual(subtracted["amount"], 90.0)

        _, by_oz = MODELS.build_update_bottle_records(
            CHILD_ID, existing, amount_oz=5, milk_type="breast_milk", notes="updated"
        )
        self.assertAlmostEqual(by_oz["amount"], 147.9, places=1)
        self.assertEqual(by_oz["milkType"], CONST.MILK_TYPE_BREAST_MILK)
        self.assertEqual(by_oz["notes"], "updated")

        # Rejects missing amount, multiple amount params, and negative result
        with self.assertRaises(ValueError):
            MODELS.build_update_bottle_records(CHILD_ID, existing)
        with self.assertRaises(ValueError):
            MODELS.build_update_bottle_records(
                CHILD_ID, existing, amount_ml=120, add_ml=10
            )
        with self.assertRaises(ValueError):
            MODELS.build_update_bottle_records(CHILD_ID, existing, add_ml=-200)


if __name__ == "__main__":
    unittest.main()
