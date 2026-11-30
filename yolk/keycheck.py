#!/usr/bin/env python3
"""YOLK warns you about her Anthropic API key, by text (to "text_to" in data/daily.json).

  python3 yolk/keycheck.py          how old the key is, when it runs out, and whether it works

The user's keys stop working about 30 days after they're made (the Oct 24 one died Nov 22),
so the day the key was saved (data/anthropic_key's date, set by ai.py --key) is day 0.
Two texts, each at most once per key, between 9am and 10pm:
  soon    WARN_DAYS before it's expected to run out
  broken  Anthropic refuses the key (checked once an hour with a free call that lists models)
Both are written here, not by Claude, since a dead key means Claude can't write them.
Saving a new key starts it all over. State: data/keycheck.json. Logged in nudges.txt as "key".
"""
import datetime as dt
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import server  # noqa: E402

KEY = server.DATA / "anthropic_key"
STATE = server.DATA / "keycheck.json"
LIFE_DAYS = 29          # the last key lasted 29 days
WARN_DAYS = 3           # text this many days before
TEST_EVERY = 3600       # check the key works at most once an hour
FROM_HOUR, TO_HOUR = 9, 22
HOW = "make a new one at console.anthropic.com, then on the mac run: python3 yolk/ai.py --key"


def saved_at():
    return KEY.stat().st_mtime if KEY.exists() else None


def runs_out(t=None):
    t = t or saved_at()
    return t + LIFE_DAYS * 86400 if t else None


def works():
    """True / False, or None if Anthropic couldn't be reached (no internet, outage)."""
    import os
    import anthropic
    key = os.environ.get("ANTHROPIC_API_KEY") or (KEY.read_text().strip() if KEY.exists() else None)
    if not key:
        return False
    try:
        anthropic.Anthropic(api_key=key, timeout=20.0).models.list(limit=1)
        return True
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError):
        return False
    except Exception:
        return None


def load():
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {}


def check(now=None, send=None):
    """Called by the server every 10 minutes. Sends at most one text; returns it, or None."""
    t = saved_at()
    if not t:
        return None
    now = now or time.time()
    st = load()
    if st.get("key_t") != t:                        # a new key: forget the old warnings
        st = {"key_t": t}
    text = None
    hour = dt.datetime.fromtimestamp(now).hour
    awake = FROM_HOUR <= hour < TO_HOUR

    if now - st.get("tested", 0) >= TEST_EVERY:
        ok = works()
        if ok is not None:
            st["tested"] = now
            st["ok"] = ok
    if st.get("ok") is False and not st.get("broken_sent") and awake:
        text = ("🥚 my key to think stopped working, so i can't answer anyone right now. " + HOW)
        st["broken_sent"] = now
    elif st.get("ok") is not False and not st.get("soon_sent") and awake:
        left = (runs_out(t) - now) / 86400
        if left <= WARN_DAYS:
            day = dt.datetime.fromtimestamp(runs_out(t)).strftime("%a %b %-d").lower()
            when = "today" if left < 1 else f"in about {round(left)} day{'s' if round(left) != 1 else ''}"
            text = f"🥚 heads up: my key to think runs out {when} ({day}). " + HOW
            st["soon_sent"] = now

    if text:
        import daily
        import nudge
        who = daily.config().get("text_to")
        if not who:
            return None
        (send or nudge.send)(who, text)
        nudge.record("key", time.strftime("%Y-%m-%d"), text)
    STATE.write_text(json.dumps(st))
    return text


if __name__ == "__main__":
    t = saved_at()
    if not t:
        print("No key saved. Run: python3 yolk/ai.py --key")
        sys.exit(1)
    fmt = "%a %b %-d"
    left = (runs_out(t) - time.time()) / 86400
    print(f"saved     {time.strftime(fmt, time.localtime(t))}")
    print(f"runs out  about {time.strftime(fmt, time.localtime(runs_out(t)))} ({left:.0f} days left)")
    print(f"warning   {time.strftime(fmt, time.localtime(runs_out(t) - WARN_DAYS * 86400))}")
    ok = works()
    print("works     " + {True: "yes", False: "NO, Anthropic refuses it", None: "couldn't reach Anthropic"}[ok])
