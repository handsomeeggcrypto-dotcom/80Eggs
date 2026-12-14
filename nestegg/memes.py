#!/usr/bin/env python3
"""Nest Egg memecoin bots: paper trading Solana memecoins with real prices and real slippage.

  python3 nestegg/memes.py    -> one scan + one price check, printed (server.py runs this all day)

Two bots, both running every rug check below:
  Safe Scout   (round 1's rules) buys coins trending up THIS HOUR, holds at most 4 hours
  Slow Scout   buys week-old coins that are up over the day but dipping this hour, holds up to 3 days
Round 1 (Nov 4 - Dec 8 2026) went broke: buying coins that had already pumped, 20-60 trades a day,
and fees eating small trades. So both now trade a flat $50, at most 5 buys a day, never under $50,
and stop buying for the day after a 5% losing day. Every finished trade goes in data/meme_trades.jsonl.

Every buy and sell is priced with a real Jupiter quote for that exact amount, so thin coins
cost what they'd really cost. On top of that each swap pays 1% extra slippage and a $0.20
network fee. Fake money only: nothing here signs or sends a transaction.
"""
import calendar
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "data", "memes.json")

JUP = "https://lite-api.jup.ag"
RUGCHECK = "https://api.rugcheck.xyz/v1/tokens/%s/report"
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
LISTS = ["toptrending/5m", "toptrending/1h", "toporganicscore/1h"]

LISTS_SLOW = ["toptraded/24h", "toporganicscore/24h", "toptrending/24h"]
TRADES_LOG = os.path.join(HERE, "data", "meme_trades.jsonl")

START = 1000.0
SIZE = 50.0          # every trade is a flat $50 (round 1 used 5% of the money, so fees ate the small trades)
MAX_OPEN = 5
MAX_BUYS_DAY = 5     # round 1 made 20-60 trades a day
BAD_DAY = 0.05       # down 5% since midnight (UTC) = no more buys today
RUG_DROP = 0.40      # liquidity down 40% since we bought = someone is pulling it
EXTRA_SLIP = 0.01
TX_FEE = 0.20
SCAN_EVERY = 120
COOLDOWN = 24 * 3600  # never buy the same coin twice in a day

# takeHalf: sell half at this gain, then the rest sells if it falls back to even or `trail` below its best
BOTS = [
    {"id": "scout", "name": "Safe Scout", "icon": "🔍", "style": "fast",
     "takeHalf": 0.25, "trail": 0.15, "stop": -0.20, "maxHours": 4,
     "blurb": "Round 1's rules: buys a coin that's rising this hour, after 11 rug checks. Sells within 4 hours. Now with flat $50 trades and a 5-a-day limit."},
    {"id": "slow", "name": "Slow Scout", "icon": "🐢", "style": "slow",
     "takeHalf": 0.20, "trail": 0.15, "stop": -0.15, "maxHours": 72,
     "blurb": "Buys the dip in an uptrend: a coin at least a week old, up 5-100% today but dipping 2-10% this hour, after the same rug checks. Holds up to 3 days."},
]
BOT = {b["id"]: b for b in BOTS}


# ---------- data ----------

last_call = {}


def get(url, timeout=12):
    """GET JSON, at most about one call a second per site (Jupiter's free limit), retrying once if told to slow down."""
    host = urllib.parse.urlparse(url).netloc
    for attempt in (0, 1):
        wait = last_call.get(host, 0) + 1.1 - time.time()
        if wait > 0:
            time.sleep(wait)
        last_call[host] = time.time()
        req = urllib.request.Request(url, headers={"User-Agent": "nestegg", "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt:
                raise
            time.sleep(5)


def tokens(mints):
    """Jupiter's info for up to 100 coins: price, liquidity, holders, audit, 1h stats."""
    out = {}
    mints = list(mints)
    for i in range(0, len(mints), 100):
        for t in get(JUP + "/tokens/v2/search?query=" + ",".join(mints[i:i + 100])):
            out[t["id"]] = t
    return out


def quote(src, dst, raw):
    """What Jupiter would really give for `raw` units of src. None if there's no way to swap it."""
    q = urllib.parse.urlencode({"inputMint": src, "outputMint": dst, "amount": int(raw), "slippageBps": 500})
    try:
        r = get(JUP + "/swap/v1/quote?" + q)
    except Exception:
        return None
    return int(r["outAmount"]) if r.get("outAmount") else None


def age_hours(t):
    try:
        made = calendar.timegm(time.strptime(t["createdAt"][:19], "%Y-%m-%dT%H:%M:%S"))
    except (KeyError, TypeError, ValueError):
        return 0
    return (time.time() - made) / 3600


# ---------- the checks ----------

def momentum(t):
    """Both bots: it has to be going up now, but not already a rocket."""
    h = t.get("stats1h") or {}
    ch = h.get("priceChange") or 0
    if (t.get("liquidity") or 0) < 10000:
        return "almost no liquidity"
    if ch < 5:
        return "not rising (%+.0f%% this hour)" % ch
    if ch > 100:
        return "already pumped %+.0f%% this hour" % ch
    if (h.get("buyVolume") or 0) <= (h.get("sellVolume") or 0):
        return "more selling than buying"
    return None


def dip(t):
    """Slow Scout: an older coin that's up today but pulling back right now (buy the dip in an uptrend)."""
    day = (t.get("stats24h") or {}).get("priceChange") or 0
    hour = (t.get("stats1h") or {}).get("priceChange") or 0
    if (t.get("liquidity") or 0) < 10000:
        return "almost no liquidity"
    if age_hours(t) < 168:
        return "less than a week old"
    if not 5 <= day <= 100:
        return "not in a steady uptrend (%+.0f%% today)" % day
    if not -10 <= hour <= -2:
        return "not dipping this hour (%+.0f%%)" % hour
    return None


def safety(t, slow=False):
    """The cheap rug checks, all from Jupiter's token info."""
    a = t.get("audit") or {}
    if a.get("mintAuthorityDisabled") is not True:
        return "dev can still print more coins"
    if a.get("freezeAuthorityDisabled") is not True:
        return "dev can freeze your coins"
    if (a.get("topHoldersPercentage") or 100) > 25:
        return "top 10 wallets hold %.0f%%" % (a.get("topHoldersPercentage") or 100)
    if (a.get("devMints") or 0) > 20:
        return "dev has launched %d coins" % a["devMints"]
    if (t.get("liquidity") or 0) < 50000:
        return "liquidity under $50k"
    lo, hi = (1e6, 100e6) if slow else (250000, 50e6)
    if not lo <= (t.get("mcap") or 0) <= hi:
        return "market cap outside $%s-$%dM" % ("1M" if slow else "250k", hi / 1e6)
    if age_hours(t) < 2:
        return "less than 2 hours old"
    if (t.get("holderCount") or 0) < 1000:
        return "under 1,000 holders"
    if (t.get("organicScore") or 0) < 50:
        return "mostly bot trading (organic score %.0f)" % (t.get("organicScore") or 0)
    return None


def rugcheck(mint):
    try:
        r = get(RUGCHECK % mint, timeout=20)
    except Exception:
        return "RugCheck didn't answer"
    if r.get("rugged"):
        return "RugCheck says it already rugged"
    bad = [x["name"] for x in r.get("risks") or [] if x.get("level") == "danger"]
    return "RugCheck: " + ", ".join(bad[:2]).lower() if bad else None


# ---------- wallets ----------

def new_state():
    return {"started": int(time.time()), "lastScan": 0, "checked": [], "reasons": {},
            "bots": {b["id"]: new_wallet() for b in BOTS}}


def new_wallet():
    return {"cash": START, "open": [], "closed": [], "seen": {}, "curve": [], "day": [0, START, 0],
            "trades": 0, "wins": 0, "rugs": 0, "winSum": 0.0, "lossSum": 0.0}


def load():
    try:
        with open(STATE) as f:
            st = json.load(f)
    except (OSError, ValueError):
        return new_state()
    for b in BOTS:                  # a bot added since the race started joins with a fresh $1,000
        st["bots"].setdefault(b["id"], new_wallet())
    return st


def save(st):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE + ".tmp", "w") as f:
        json.dump(st, f, separators=(",", ":"))
    os.replace(STATE + ".tmp", STATE)


def value(w):
    return w["cash"] + sum(p["qty"] * p["price"] for p in w["open"])


def buy(w, t, usd):
    if w["cash"] < usd + TX_FEE:
        return "not enough cash"
    raw = quote(USDC, t["id"], usd * 1e6)
    if not raw:
        return "Jupiter has no way to buy it"
    qty = raw / 10 ** t["decimals"] * (1 - EXTRA_SLIP)
    w["cash"] -= usd + TX_FEE
    w["open"].append({"mint": t["id"], "symbol": t["symbol"], "icon": t.get("icon"), "dec": t["decimals"],
                      "qty": qty, "spent": usd + TX_FEE, "entry": (usd + TX_FEE) / qty, "price": t["usdPrice"],
                      "peak": t["usdPrice"], "liq0": t.get("liquidity") or 0, "liq": t.get("liquidity") or 0,
                      "opened": int(time.time()), "half": False, "back": 0.0, "stuck": 0})
    w["seen"][t["id"]] = int(time.time())
    w["day"][2] += 1
    return None


def sell(w, p, part, why):
    """Sell `part` (0.5 or 1) of a position at a real Jupiter quote. False if it can't be sold right now."""
    qty = p["qty"] * part
    raw = quote(p["mint"], USDC, qty * 10 ** p["dec"])
    if raw is None:
        p["stuck"] += 1
        return False
    got = max(0.0, raw / 1e6 * (1 - EXTRA_SLIP) - TX_FEE)
    w["cash"] += got
    p["back"] += got
    p["qty"] -= qty
    if part == 1:
        close(w, p, why)
    return True


def close(w, p, why):
    w["open"].remove(p)
    c = {"symbol": p["symbol"], "mint": p["mint"], "icon": p.get("icon"), "opened": p["opened"],
         "closedAt": int(time.time()), "spent": round(p["spent"], 2), "back": round(p["back"], 2),
         "profit": round(p["back"] - p["spent"], 2), "why": why}
    w["closed"].append(c)
    w["closed"] = w["closed"][-200:]
    w["trades"] += 1                # running totals, so the page's counts cover the whole race
    if c["profit"] > 0:
        w["wins"] += 1
        w["winSum"] += c["profit"]
    else:
        w["lossSum"] += c["profit"]
    if "rug" in why or "liquidity" in why:
        w["rugs"] += 1
    try:                            # the full history, for working out what went right or wrong later
        with open(TRADES_LOG, "a") as f:
            f.write(json.dumps(dict(c, bot=w.get("id", "?"))) + "\n")
    except OSError:
        pass


# ---------- the loop ----------

def watch(st):
    """Check every open position against the exit rules. Runs every 30 seconds."""
    held = {p["mint"] for w in st["bots"].values() for p in w["open"]}
    info = tokens(held) if held else {}
    now = time.time()
    for bid, w in st["bots"].items():
        if bid not in BOT:          # a retired bot: keep its record, stop trading it
            continue
        b = BOT[bid]
        w["id"] = bid
        for p in list(w["open"]):
            t = info.get(p["mint"])
            if t and t.get("usdPrice"):
                p["price"], p["liq"] = t["usdPrice"], t.get("liquidity") or 0
                p["peak"] = max(p["peak"], p["price"])
            gain = p["price"] / p["entry"] - 1
            hours = (now - p["opened"]) / 3600
            if p["stuck"] > 20 and hours > b["maxHours"] + 1:      # tried for an hour after time ran out
                p["price"] = 0
                close(w, p, "couldn't sell it: no buyers left (rugged)")
            elif p["liq0"] and p["liq"] < p["liq0"] * (1 - RUG_DROP):
                sell(w, p, 1, "liquidity pulled, ran")
            elif gain <= b["stop"]:
                sell(w, p, 1, "stop loss")
            elif not p["half"] and gain >= b["takeHalf"]:
                if sell(w, p, 0.5, ""):
                    p["half"] = True
            elif p["half"] and gain <= 0:
                sell(w, p, 1, "took half, rest fell back to even")
            elif p["half"] and p["price"] <= p["peak"] * (1 - b["trail"]):
                sell(w, p, 1, "took half, then trailing stop")
            elif hours >= b["maxHours"]:
                sell(w, p, 1, "%d hours up" % b["maxHours"] if b["maxHours"] < 48 else "%d days up" % (b["maxHours"] // 24))
        curve = w["curve"]
        if not curve or now - curve[-1][0] >= 600:
            curve.append([int(now), round(value(w), 2)])


def note(st, t, verdict, b):
    st["checked"].append({"t": int(time.time()), "bot": b["id"], "symbol": t.get("symbol", "?"), "mint": t["id"],
                          "icon": t.get("icon"), "ok": verdict is None, "why": verdict or "passed every check"})
    st["checked"] = st["checked"][-60:]
    if verdict:
        key = verdict.split(" (")[0]
        key = "top 10 wallets hold too much" if key.startswith("top 10") else \
              "dev launched too many coins" if key.startswith("dev has launched") else \
              "already pumped" if key.startswith("already pumped") else \
              "RugCheck danger" if key.startswith("RugCheck:") else \
              "test sell loses too much" if key.startswith("test sell loses") else \
              "market cap out of range" if key.startswith("market cap") else key
        st["reasons"][key] = st["reasons"].get(key, 0) + 1


def feed(lists):
    seen, out = set(), []
    for path in lists:
        for t in get(JUP + "/tokens/v2/" + path + "?limit=50"):
            if t["id"] not in seen and t["id"] != USDC and not t["id"].startswith("So111"):
                seen.add(t["id"])
                out.append(t)
    return out


def may_buy(w, now):
    """The leak fixes: a buy limit per day, a pause after a bad day, and no trades under $50."""
    today = int(now // 86400)
    if w["day"][0] != today:
        w["day"] = [today, value(w), 0]
    if w["day"][2] >= MAX_BUYS_DAY:
        return False
    if value(w) < w["day"][1] * (1 - BAD_DAY):
        return False
    return len(w["open"]) < MAX_OPEN and w["cash"] >= SIZE + TX_FEE


def scan(st):
    now = time.time()
    feeds = {}
    for b in BOTS:
        w = st["bots"][b["id"]]
        if not may_buy(w, now):
            continue
        slow = b["style"] == "slow"
        if b["style"] not in feeds:
            feeds[b["style"]] = feed(LISTS_SLOW if slow else LISTS)
        busy = {p["mint"] for p in w["open"]} | {m for m, ts in w["seen"].items() if now - ts < COOLDOWN}
        tries = 0
        for t in feeds[b["style"]]:
            if t["id"] in busy or not t.get("usdPrice") or not t.get("decimals"):
                continue
            if (dip if slow else momentum)(t):   # not the right moment: don't look twice
                continue
            why = safety(t, slow)
            if why is None:
                if tries >= 3:          # RugCheck + test sell are slow; 3 finalists per scan is plenty
                    break
                tries += 1
                why = rugcheck(t["id"]) or test_sell(t, SIZE)
            note(st, t, why, b)
            if why:
                continue
            if buy(w, t, SIZE) is None:
                break
        w["seen"] = {m: ts for m, ts in w["seen"].items() if now - ts < COOLDOWN}
    st["lastScan"] = int(now)


def test_sell(t, usd):
    """Buy and sell straight back, on paper. Catches honeypots, hidden taxes and thin pools."""
    raw = quote(USDC, t["id"], usd * 1e6)
    back = quote(t["id"], USDC, raw) if raw else None
    if not back:
        return "test sell failed: can't sell it"
    loss = 1 - back / (usd * 1e6)
    return "test sell loses %.0f%% (hidden tax or thin pool)" % (loss * 100) if loss > 0.05 else None


def tick(st):
    watch(st)
    if time.time() - st["lastScan"] >= SCAN_EVERY:
        scan(st)
    save(st)


def report(st):
    out = {"started": st["started"], "lastScan": st["lastScan"], "checked": st["checked"][::-1],
           "reasons": sorted(st["reasons"].items(), key=lambda kv: -kv[1]), "rules": {
               "size": SIZE, "maxOpen": MAX_OPEN, "maxBuysDay": MAX_BUYS_DAY, "badDay": BAD_DAY,
               "slip": EXTRA_SLIP, "fee": TX_FEE}, "bots": []}
    now = time.time()
    for b in BOTS:
        w = st["bots"][b["id"]]
        c = w["closed"]
        n, nw = w["trades"], w["wins"]
        today = w["day"][0] == int(now // 86400)
        paused = today and (w["day"][2] >= MAX_BUYS_DAY or value(w) < w["day"][1] * (1 - BAD_DAY))
        out["bots"].append(dict(b, value=value(w), cash=w["cash"], curve=w["curve"][-1000:], trades=n,
                                wins=nw, rugs=w["rugs"], buysToday=w["day"][2] if today else 0, paused=paused,
                                avgWin=w["winSum"] / nw if nw else 0,
                                avgLoss=w["lossSum"] / max(1, n - nw),
                                open=[dict(p, gain=p["price"] / p["entry"] - 1, now=p["qty"] * p["price"] + p["back"])
                                      for p in w["open"]],
                                closed=c[-40:][::-1]))
    return out


if __name__ == "__main__":
    s = load()
    s["lastScan"] = 0
    tick(s)
    r = report(s)
    for b in r["bots"]:
        print("%s %s: $%.2f, %d open %s" % (b["icon"], b["name"], b["value"], len(b["open"]),
                                          [(p["symbol"], round(p["spent"], 2)) for p in b["open"]]))
    for c in r["checked"][:15]:
        print("  %-12s %s" % (c["symbol"][:12], c["why"]))
