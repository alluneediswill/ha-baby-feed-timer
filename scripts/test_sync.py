#!/usr/bin/env python3
"""Standalone zero-dependency CLI smoke test for the Baby Feed Timer sync protocol.

Uses the exact payload builders from `custom_components/baby_feed_timer/models.py`
so you can verify live read/write/delete sync against your phone before deploying to HA.

Setup:
  1. Copy `.env.example` to `.env` and fill in BFT_USERNAME and BFT_PASSWORD.
  2. Run:
       python scripts/test_sync.py check
       python scripts/test_sync.py test-roundtrip
       python scripts/test_sync.py log-diaper wet --notes "test"
       python scripts/test_sync.py log-bottle 120 formula --notes "test"
       python scripts/test_sync.py delete <sync_id>
"""

import argparse
from http.cookiejar import CookieJar
import importlib.util
import json
import os
import sys
import types
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import HTTPCookieProcessor, Request, build_opener

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
COMP_DIR = os.path.join(REPO_ROOT, "custom_components", "baby_feed_timer")


def _load_component_modules():
    """Load const.py and models.py without importing homeassistant."""
    pkg_name = "_bft_standalone"
    pkg = types.ModuleType(pkg_name)
    pkg.__path__ = [COMP_DIR]
    sys.modules[pkg_name] = pkg

    loaded = {}
    for mod in ("const", "models"):
        full_name = "{}.{}".format(pkg_name, mod)
        spec = importlib.util.spec_from_file_location(
            full_name, os.path.join(COMP_DIR, "{}.py".format(mod))
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[full_name] = module
        spec.loader.exec_module(module)
        loaded[mod] = module
    return loaded["const"], loaded["models"]


CONST, MODELS = _load_component_modules()


def load_dotenv(path):
    """Minimal .env parser (no external dependencies)."""
    if not os.path.isfile(path):
        return
    with open(path, "r", encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val


class StdlibSyncClient:
    """Synchronous stdlib implementation of the exact Baby Feed Timer protocol."""

    def __init__(self, username, password):
        self.username = username.strip().lower()
        self.password = password.strip()
        self.account_id = None
        self.cj = CookieJar()
        self.opener = build_opener(HTTPCookieProcessor(self.cj))
        self.sync_base = CONST.SYNC_SERVER_BASE_URL.rstrip("/")
        self.portal_base = CONST.WEB_PORTAL_BASE_URL.rstrip("/")

    def _json_request(self, method, url, body=None, extra_headers=None):
        headers = {
            "Accept": "application/json",
            "User-Agent": "BabyFeedTimer-HA-Test/0.1",
        }
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode("utf-8")
        if extra_headers:
            headers.update(extra_headers)
        req = Request(url, data=data, headers=headers, method=method)
        try:
            with self.opener.open(req, timeout=20) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return resp.status, json.loads(raw) if raw.strip() else {}
        except HTTPError as err:
            err_body = err.read().decode("utf-8", errors="replace")
            raise RuntimeError(
                "HTTP {} from {} -> {}".format(
                    err.code, url.split("?")[0], err_body[:200]
                )
            )

    def resolve_account_id(self):
        url = "{}/account?password={}&username={}".format(
            self.sync_base,
            quote(self.password, safe=""),
            quote(self.username, safe=""),
        )
        _, payload = self._json_request("GET", url)
        account_id = payload.get("_id")
        if not account_id:
            raise RuntimeError("Account lookup failed: response missing _id")
        self.account_id = str(account_id)
        return self.account_id

    def portal_login(self):
        url = "{}/open/login".format(self.portal_base)
        encoded = urlencode(
            {"username": self.username, "password": self.password}
        ).encode("utf-8")
        req = Request(
            url,
            data=encoded,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        try:
            with self.opener.open(req, timeout=20) as resp:
                resp.read()
                if resp.status != 200:
                    raise RuntimeError("Portal login failed: HTTP {}".format(resp.status))
        except HTTPError as err:
            raise RuntimeError("Portal login failed: HTTP {}".format(err.code))

    def get_children(self):
        self.portal_login()
        url = "{}/auth/sync/childLogs".format(self.portal_base)
        _, payload = self._json_request("GET", url)
        return payload if isinstance(payload, list) else []

    def get_child_logs(self, child_sync_id):
        self.portal_login()
        url = "{}/auth/sync?child={}".format(
            self.portal_base, quote(child_sync_id, safe="")
        )
        _, payload = self._json_request("GET", url)
        return payload if isinstance(payload, list) else []

    def push_logs(self, sync_logs):
        if not self.account_id:
            self.resolve_account_id()

        lock_url = "{}/account/{}/lock?password={}&clientLevel={}".format(
            self.sync_base,
            self.account_id,
            quote(self.password, safe=""),
            CONST.CLIENT_LEVEL,
        )
        _, lock_resp = self._json_request("GET", lock_url)
        secret = lock_resp.get("secret")
        if not secret:
            raise RuntimeError("Failed to obtain lock secret")

        uploaded = False
        try:
            last_sync = MODELS.format_sync_timestamp(MODELS.utc_now())
            pull_url = "{}/sync?accountID={}&secret={}&lastSync={}".format(
                self.sync_base,
                self.account_id,
                quote(secret, safe=""),
                quote(last_sync, safe=""),
            )
            self._json_request("GET", pull_url)

            post_url = "{}/sync".format(self.sync_base)
            _, res = self._json_request(
                "POST",
                post_url,
                body={
                    "accountID": self.account_id,
                    "secret": secret,
                    "syncLogs": sync_logs,
                },
            )
            uploaded = True
            return res
        finally:
            if not uploaded:
                try:
                    self._json_request(
                        "POST",
                        "{}/sync".format(self.sync_base),
                        body={
                            "accountID": self.account_id,
                            "secret": secret,
                            "syncLogs": [],
                        },
                    )
                except Exception:
                    pass


def resolve_child_id(client, explicit_id=None):
    if explicit_id:
        return explicit_id
    env_child = os.environ.get("BFT_CHILD_SYNC_ID", "").strip()
    if env_child:
        return env_child
    children = MODELS.extract_children_list(client.get_children())
    if not children:
        raise RuntimeError("No child profiles found on account")
    if len(children) > 1:
        names = ", ".join("{} ({})".format(n, cid) for cid, n in children)
        raise RuntimeError(
            "Multiple children found ({}). Set BFT_CHILD_SYNC_ID or pass --child.".format(
                names
            )
        )
    return children[0][0]


def main():
    load_dotenv(os.path.join(REPO_ROOT, ".env"))

    parser = argparse.ArgumentParser(
        description="Test Baby Feed Timer direct sync API locally."
    )
    parser.add_argument("--child", help="Optional childSyncId override")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("check", help="Verify credentials, list children, show latest logs")
    sub.add_parser(
        "test-roundtrip",
        help="Log a tagged test diaper, pause for phone verification, then delete it",
    )

    p_diaper = sub.add_parser("log-diaper", help="Log a diaper change")
    p_diaper.add_argument("condition", choices=["wet", "dirty", "wet_and_dirty"])
    p_diaper.add_argument("--notes", default=None)

    p_bottle = sub.add_parser("log-bottle", help="Log a bottle feed")
    p_bottle.add_argument("amount_ml", type=float)
    p_bottle.add_argument("milk_type", choices=["formula", "breast_milk"])
    p_bottle.add_argument("--notes", default=None)

    p_upd = sub.add_parser(
        "update-last-bottle", help="Update the mL amount of the most recent bottle feed"
    )
    p_upd.add_argument("--amount-ml", type=float, default=None)
    p_upd.add_argument("--add-ml", type=float, default=None)
    p_upd.add_argument("--sync-id", default=None)

    p_del = sub.add_parser("delete", help="Delete a log entry by syncId")
    p_del.add_argument("sync_id")

    args = parser.parse_args()
    if not args.cmd:
        parser.print_help()
        return 1

    username = os.environ.get("BFT_USERNAME", "").strip()
    password = os.environ.get("BFT_PASSWORD", "").strip()
    if not username or not password:
        print("Error: set BFT_USERNAME and BFT_PASSWORD in .env or environment.")
        return 2

    client = StdlibSyncClient(username, password)

    if args.cmd == "check":
        acct = client.resolve_account_id()
        print("syncserver1 login OK! accountID =", acct)
        children = MODELS.extract_children_list(client.get_children())
        print("Portal login OK! Children ({}):".format(len(children)))
        for cid, name in children:
            print("  - {}  (syncId={})".format(name, cid))
        if children:
            target = args.child or children[0][0]
            logs = client.get_child_logs(target)
            summary = MODELS.summarize_logs(logs)
            print("\nFetched {} logs for child {}".format(len(logs), target))
            print("  Feeds today:   {} (Bottle: {} mL / {} oz)".format(
                summary["feeds_today"],
                summary["bottle_ml_today"],
                summary["bottle_oz_today"],
            ))
            print("  Diapers today: {} (wet={}, dirty={}, mixed={})".format(
                summary["diapers_today"],
                summary["diaper_wet_today"],
                summary["diaper_dirty_today"],
                summary["diaper_mixed_today"],
            ))
            if summary["last_log"]:
                print("  Latest log:    {} at {} (syncId={})".format(
                    summary["last_log"]["log_type"],
                    summary["last_log"]["start_time"],
                    summary["last_log"]["sync_id"],
                ))
        return 0

    child_id = resolve_child_id(client, args.child)

    if args.cmd == "log-diaper":
        rec = MODELS.build_diaper_log(child_id, args.condition, notes=args.notes)
        res = client.push_logs([rec])
        print("Logged diaper! syncId={} syncDate={}".format(rec["syncId"], res.get("syncDate")))
        return 0

    if args.cmd == "log-bottle":
        rec = MODELS.build_bottle_log(
            child_id, amount_ml=args.amount_ml, milk_type=args.milk_type, notes=args.notes
        )
        res = client.push_logs([rec])
        print("Logged bottle! syncId={} syncDate={}".format(rec["syncId"], res.get("syncDate")))
        return 0

    if args.cmd == "update-last-bottle":
        logs = client.get_child_logs(child_id)
        existing = MODELS.find_last_bottle_feed(logs, target_sync_id=args.sync_id)
        del_rec, new_rec = MODELS.build_update_bottle_records(
            child_id, existing, amount_ml=args.amount_ml, add_ml=args.add_ml
        )
        res = client.push_logs([del_rec, new_rec])
        print(
            "Updated bottle! {} mL -> {} mL (old={}, new={}, syncDate={})".format(
                existing.get("amount"),
                new_rec["amount"],
                del_rec["syncId"],
                new_rec["syncId"],
                res.get("syncDate"),
            )
        )
        return 0

    if args.cmd == "delete":
        rec = MODELS.build_delete_log(child_id, args.sync_id)
        res = client.push_logs([rec])
        print("Deleted log! syncId={} syncDate={}".format(args.sync_id, res.get("syncDate")))
        return 0

    if args.cmd == "test-roundtrip":
        rec = MODELS.build_diaper_log(child_id, "wet", notes="HA bridge smoke test")
        res = client.push_logs([rec])
        print("1) Created test wet diaper entry!")
        print("   syncId   =", rec["syncId"])
        print("   syncDate =", res.get("syncDate"))
        input("\nOpen Baby Feed Timer on your phone to confirm it synced, then press ENTER to delete it...")
        del_rec = MODELS.build_delete_log(child_id, rec["syncId"])
        del_res = client.push_logs([del_rec])
        print("2) Deleted test entry cleanly! syncDate =", del_res.get("syncDate"))
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
