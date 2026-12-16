"""Test loader for importing const/models/api without requiring homeassistant."""

import importlib.util
import os
import sys
import types

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
COMP_DIR = os.path.join(REPO_ROOT, "custom_components", "baby_feed_timer")
PKG_NAME = "_bft_test_pkg"


def load_bft_modules():
    """Import const, models, and api into an isolated namespace."""
    if PKG_NAME not in sys.modules:
        pkg = types.ModuleType(PKG_NAME)
        pkg.__path__ = [COMP_DIR]
        sys.modules[PKG_NAME] = pkg

    mods = {}
    for name in ("const", "models", "api"):
        full = "{}.{}".format(PKG_NAME, name)
        if full in sys.modules:
            mods[name] = sys.modules[full]
            continue
        spec = importlib.util.spec_from_file_location(
            full, os.path.join(COMP_DIR, "{}.py".format(name))
        )
        mod = importlib.util.module_from_spec(spec)
        sys.modules[full] = mod
        spec.loader.exec_module(mod)
        mods[name] = mod
    return mods["const"], mods["models"], mods["api"]
