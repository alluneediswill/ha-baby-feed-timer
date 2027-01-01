"""Constants for the Baby Feed Timer integration."""

DOMAIN = "baby_feed_timer"

# Endpoints
SYNC_SERVER_BASE_URL = "https://syncserver1.fehnerssoftware.com"
WEB_PORTAL_BASE_URL = "https://my.babyfeedtimer.app"

# Client metadata matching Android app 7.6.0
CLIENT_LEVEL = 710
APP_VERSION = "7.6.0"
DEFAULT_USER_STRING = "HomeAssistant-Bridge"
DEFAULT_ANDROID_VERSION = "17"

# Config entry keys
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_ACCOUNT_ID = "account_id"
CONF_CHILD_SYNC_ID = "child_sync_id"
CONF_CHILD_NAME = "child_name"
CONF_SCAN_INTERVAL = "scan_interval"

DEFAULT_SCAN_INTERVAL_SECONDS = 3600  # 1 hour (lock-free ETag polling)
MIN_SCAN_INTERVAL_SECONDS = 60
MAX_SCAN_INTERVAL_SECONDS = 86400

# Sync operation types (from SyncManager)
SYNC_TYPE_CREATE = 0
SYNC_TYPE_DELETE = 1
SYNC_TYPE_CHILD_CREATE = 5

# Log type bitmask (from webApp.js & SyncManager)
LOG_TYPE_CHILD = 0
LOG_TYPE_BREAST = 1
LOG_TYPE_BOTTLE = 2
LOG_TYPE_EXPRESS = 4
LOG_TYPE_DIAPER = 8
LOG_TYPE_SOLID = 16
LOG_TYPE_REMINDER = 32
LOG_TYPE_SLEEP = 64
LOG_TYPE_GROWTH = 128

LOG_TYPE_NAMES = {
    LOG_TYPE_BREAST: "breast",
    LOG_TYPE_BOTTLE: "bottle",
    LOG_TYPE_EXPRESS: "express",
    LOG_TYPE_DIAPER: "diaper",
    LOG_TYPE_SOLID: "solid",
    LOG_TYPE_REMINDER: "reminder",
    LOG_TYPE_SLEEP: "sleep",
    LOG_TYPE_GROWTH: "growth",
}

# Breast side enum
BREAST_LEFT = 0
BREAST_RIGHT = 1
BREAST_BOTH = 2

BREAST_SIDE_MAP = {
    "left": BREAST_LEFT,
    "right": BREAST_RIGHT,
    "both": BREAST_BOTH,
}
BREAST_SIDE_NAMES = {v: k for k, v in BREAST_SIDE_MAP.items()}

# Bottle milk type enum
MILK_TYPE_BREAST_MILK = 1
MILK_TYPE_FORMULA = 2

MILK_TYPE_MAP = {
    "breast_milk": MILK_TYPE_BREAST_MILK,
    "breastmilk": MILK_TYPE_BREAST_MILK,
    "formula": MILK_TYPE_FORMULA,
}
MILK_TYPE_NAMES = {
    MILK_TYPE_BREAST_MILK: "breast_milk",
    MILK_TYPE_FORMULA: "formula",
}

# Diaper condition enum
DIAPER_WET = 1
DIAPER_DIRTY = 2
DIAPER_WET_AND_DIRTY = 3

DIAPER_CONDITION_MAP = {
    "wet": DIAPER_WET,
    "dirty": DIAPER_DIRTY,
    "wet_and_dirty": DIAPER_WET_AND_DIRTY,
    "mixed": DIAPER_WET_AND_DIRTY,
    "both": DIAPER_WET_AND_DIRTY,
}
DIAPER_CONDITION_NAMES = {
    DIAPER_WET: "wet",
    DIAPER_DIRTY: "dirty",
    DIAPER_WET_AND_DIRTY: "wet_and_dirty",
}

# Solid food reaction enum
SOLID_LIKED = 0
SOLID_NEUTRAL = 1
SOLID_DISLIKED = 2

SOLID_REACTION_MAP = {
    "liked": SOLID_LIKED,
    "neutral": SOLID_NEUTRAL,
    "disliked": SOLID_DISLIKED,
}

# Oz to mL conversion factor (US fluid oz)
ML_PER_FL_OZ = 29.5735

# Storage version for persisted HA timers
STORAGE_VERSION = 1
STORAGE_KEY_PREFIX = f"{DOMAIN}_timers"

# Service names
SERVICE_LOG_DIAPER = "log_diaper"
SERVICE_LOG_BOTTLE = "log_bottle"
SERVICE_UPDATE_LAST_BOTTLE_AMOUNT = "update_last_bottle_amount"
SERVICE_LOG_BREAST_FEED = "log_breast_feed"
SERVICE_LOG_EXPRESS = "log_express"
SERVICE_LOG_SLEEP = "log_sleep"
SERVICE_LOG_SOLID = "log_solid"
SERVICE_LOG_GROWTH = "log_growth"
SERVICE_START_TIMER = "start_timer"
SERVICE_STOP_TIMER = "stop_timer"
SERVICE_CANCEL_TIMER = "cancel_timer"
SERVICE_DELETE_LOG = "delete_log"
SERVICE_REFRESH = "refresh"
