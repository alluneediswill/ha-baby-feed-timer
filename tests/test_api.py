"""Unit tests for BabyFeedTimerApiClient lock lifecycle, retries, and ETag caching."""

import asyncio
import unittest

from tests._loader import load_bft_modules

CONST, MODELS, API = load_bft_modules()


class FakeResponse:
    """Minimal async context-manager mocking aiohttp.ClientResponse."""

    def __init__(self, status=200, json_data=None, headers=None):
        self.status = status
        self._json_data = json_data if json_data is not None else {}
        self.headers = headers or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def json(self, content_type=None):
        return self._json_data

    async def read(self):
        return b""


class FakeSession:
    """Scriptable mock aiohttp.ClientSession recording all HTTP calls."""

    def __init__(self, handler):
        self._handler = handler
        self.calls = []

    def get(self, url, headers=None):
        self.calls.append(("GET", url, headers or {}, None))
        return self._handler("GET", url, headers or {}, None)

    def post(self, url, headers=None, json=None, data=None):
        self.calls.append(("POST", url, headers or {}, json if json is not None else data))
        return self._handler("POST", url, headers or {}, json if json is not None else data)


def _run(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


class TestApiClient(unittest.TestCase):
    """Test syncserver1 locking, error cleanup, retry backoff, and portal ETag caching."""

    def test_push_logs_full_lifecycle(self):
        def handler(method, url, headers, body):
            if "/account?password=" in url:
                return FakeResponse(200, {"_id": "acct123"})
            if "/account/acct123/lock?" in url:
                return FakeResponse(200, {"secret": "sec-xyz"})
            if method == "GET" and "/sync?accountID=acct123" in url:
                return FakeResponse(200, [])
            if method == "POST" and url.endswith("/sync"):
                return FakeResponse(200, {"syncDate": "2026-12-13T03:00:00.000Z"})
            raise AssertionError("Unexpected request: {} {}".format(method, url))

        session = FakeSession(handler)
        client = API.BabyFeedTimerApiClient(
            session, "parent@example.com", "my-pass!", lock_retry_base_delay=0.001
        )
        record = MODELS.build_diaper_log("child-1", "wet")
        result = _run(client.async_push_logs([record]))

        self.assertEqual(client.account_id, "acct123")
        self.assertEqual(result["syncDate"], "2026-12-13T03:00:00.000Z")
        self.assertEqual(len(session.calls), 4)
        post_call = session.calls[-1]
        self.assertEqual(post_call[0], "POST")
        self.assertEqual(post_call[3]["accountID"], "acct123")
        self.assertEqual(post_call[3]["secret"], "sec-xyz")
        self.assertEqual(len(post_call[3]["syncLogs"]), 1)
        self.assertNotIn("initial", post_call[3])

    def test_lock_released_on_mid_sync_failure(self):
        def handler(method, url, headers, body):
            if "/account/acct123/lock?" in url:
                return FakeResponse(200, {"secret": "sec-cleanup"})
            if method == "GET" and "/sync?accountID=acct123" in url:
                return FakeResponse(500, {"error": "boom"})
            if method == "POST" and url.endswith("/sync"):
                return FakeResponse(200, {"syncDate": "2026-12-13T03:00:01.000Z"})
            raise AssertionError("Unexpected request: {} {}".format(method, url))

        session = FakeSession(handler)
        client = API.BabyFeedTimerApiClient(
            session, "parent@example.com", "pw", account_id="acct123"
        )
        record = MODELS.build_diaper_log("child-1", "dirty")

        with self.assertRaises(API.BabyFeedTimerError):
            _run(client.async_push_logs([record]))

        # Verify cleanup POST /sync with empty syncLogs was issued to release the lock
        post_calls = [c for c in session.calls if c[0] == "POST" and c[1].endswith("/sync")]
        self.assertEqual(len(post_calls), 1)
        self.assertEqual(post_calls[0][3]["secret"], "sec-cleanup")
        self.assertEqual(post_calls[0][3]["syncLogs"], [])

    def test_lock_retries_when_busy(self):
        attempts = {"count": 0}

        def handler(method, url, headers, body):
            if "/account/acct123/lock?" in url:
                attempts["count"] += 1
                if attempts["count"] < 3:
                    return FakeResponse(409, {"error": "locked"})
                return FakeResponse(200, {"secret": "sec-ok"})
            if method == "GET" and "/sync?accountID=acct123" in url:
                return FakeResponse(200, [])
            if method == "POST" and url.endswith("/sync"):
                return FakeResponse(200, {"syncDate": "2026-12-13T03:00:02.000Z"})
            raise AssertionError("Unexpected request: {} {}".format(method, url))

        session = FakeSession(handler)
        client = API.BabyFeedTimerApiClient(
            session,
            "parent@example.com",
            "pw",
            account_id="acct123",
            lock_max_retries=4,
            lock_retry_base_delay=0.001,
        )
        res = _run(client.async_push_logs([MODELS.build_diaper_log("child-1", "wet")]))
        self.assertEqual(attempts["count"], 3)
        self.assertEqual(res["syncDate"], "2026-12-13T03:00:02.000Z")

    def test_portal_etag_304_caching_and_reauth(self):
        state = {"log_calls": 0}

        def handler(method, url, headers, body):
            if url.endswith("/open/login"):
                return FakeResponse(200, {})
            if "/auth/sync?child=" in url:
                state["log_calls"] += 1
                if state["log_calls"] == 1:
                    return FakeResponse(
                        200,
                        [{"syncId": "log-1", "logType": 8, "diaper": 1}],
                        headers={"ETag": 'W/"abc123"'},
                    )
                if headers.get("If-None-Match") == 'W/"abc123"':
                    return FakeResponse(304)
                return FakeResponse(
                    200,
                    [
                        {"syncId": "log-1", "logType": 8, "diaper": 1},
                        {"syncId": "log-2", "logType": 2, "amount": 120},
                    ],
                    headers={"ETag": 'W/"def456"'},
                )
            raise AssertionError("Unexpected request: {} {}".format(method, url))

        session = FakeSession(handler)
        client = API.BabyFeedTimerApiClient(session, "parent@example.com", "pw")

        first = _run(client.async_get_child_logs("child-1"))
        self.assertEqual(len(first), 1)

        # Second call sends If-None-Match and returns cached list on 304
        second = _run(client.async_get_child_logs("child-1"))
        self.assertEqual(second, first)

        # Force refresh bypasses ETag and fetches updated list
        third = _run(client.async_get_child_logs("child-1", force_refresh=True))
        self.assertEqual(len(third), 2)

    def test_push_batch_delete_and_create_in_single_sync(self):
        def handler(method, url, headers, body):
            if "/account/acct123/lock?" in url:
                return FakeResponse(200, {"secret": "sec-batch"})
            if method == "GET" and "/sync?accountID=acct123" in url:
                return FakeResponse(200, [])
            if method == "POST" and url.endswith("/sync"):
                return FakeResponse(200, {"syncDate": "2026-12-13T03:10:00.000Z"})
            raise AssertionError("Unexpected request: {} {}".format(method, url))

        session = FakeSession(handler)
        client = API.BabyFeedTimerApiClient(
            session, "parent@example.com", "pw", account_id="acct123"
        )
        existing = {
            "syncId": "old-id",
            "logType": CONST.LOG_TYPE_BOTTLE,
            "amount": 120.0,
            "milkType": CONST.MILK_TYPE_FORMULA,
            "startDate": "2026-12-13T02:00:00.000Z",
        }
        del_rec, new_rec = MODELS.build_update_bottle_records(
            "child-1", existing, amount_ml=150
        )
        res = _run(client.async_push_logs([del_rec, new_rec]))
        self.assertEqual(res["syncDate"], "2026-12-13T03:10:00.000Z")

        post_calls = [c for c in session.calls if c[0] == "POST" and c[1].endswith("/sync")]
        self.assertEqual(len(post_calls), 1)
        sent = post_calls[0][3]["syncLogs"]
        self.assertEqual(len(sent), 2)
        self.assertEqual(sent[0]["syncType"], CONST.SYNC_TYPE_DELETE)
        self.assertEqual(sent[0]["syncId"], "old-id")
        self.assertEqual(sent[1]["syncType"], CONST.SYNC_TYPE_CREATE)
        self.assertEqual(sent[1]["amount"], 150.0)


if __name__ == "__main__":
    unittest.main()
