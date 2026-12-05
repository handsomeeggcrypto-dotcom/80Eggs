"""SHELL's QUEST LOG, on the Mac and the phone.

The same game as shell/root/YOLK/quests.lua, with the same files and rules: lists in
`list.txt`, progress in `state.txt`. The Mac keeps its own copy in data/quests/, and
every time SHELL plugs in the two are merged (`on_sync`), so a quest checked off on the
phone shows up on the iPod and the other way round, and loot, ranks and stats from both
add up. The merge is three-way against `synced_*.txt` (what both had after the last
sync), like her memory.

    python3 yolk/quests.py          shows the log
"""
import json
import os
import random
import re
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("YOLK_DATA", HERE / "data"))
DIR = DATA / "quests"
LIST, STATE = DIR / "list.txt", DIR / "state.txt"
BASE_LIST, BASE_STATE = DIR / "synced_list.txt", DIR / "synced_state.txt"
STARTER = HERE.parent / "shell" / "root" / "YOLK" / "quests" / "starter.txt"
BACKUPS = HERE.parent / "shell" / "backup" / "auto"

_lock = threading.RLock()

# ---------------------------------------------------------------- loot tables (as in quests.lua)
RARITY = [  # name, weight, power
    ("COMMON", 50, 3), ("UNCOMMON", 28, 5), ("RARE", 14, 8), ("LEGENDARY", 7, 13), ("EXOTIC", 1, 30)]
GEAR = ["Spatula", "Whisk", "Frying Pan", "Carton Shield", "Shell Plate", "Yolk Blaster", "Hoodie",
        "Visor", "Sneakers", "Cape", "Gloves", "Toolbelt", "Hard Hat", "Wrench", "Lunchbox", "Piggy Bank",
        "Moe Plush", "Scarf", "Ladder", "Hammer", "Mug", "Backpack", "Goggles", "Boots"]
PREFIX = [
    ["Plain", "Store Brand", "Dented", "Slightly Used", "Beige", "Basic"],
    ["Free-Range", "Polished", "Sturdy", "Handy", "Brand New", "Trusty"],
    ["Hatched", "Glowing", "Double Yolk", "Sunny", "Overclocked", "Lucky"],
    ["Golden", "Hard-Boiled", "Midnight", "Sovereign", "Moemoe", "Ancient"],
]
EXOTICS = [
    ("The Golden Yolk", "it hums when nobody looks."),
    ("Eggcalibur", "pulled from a carton of stone."),
    ("Omelette of Ages", "still warm. somehow."),
    ("YOLK's Spare Eye", "she would like it back."),
    ("Debt Slayer", "forged from minimum payments."),
    ("The Last Gutter", "rain fears it."),
    ("Crown of Moe", "heavy is the head."),
    ("Infinite Toast", "never burns. never ends."),
    ("Shell of the Ancients", "older than the iPod."),
    ("The Kitchen Sink", "everything, and also this."),
    ("Piggy Bank Prime", "it oinks in dollars."),
    ("Night Shift Thermos", "coffee that remembers you."),
    ("Sunny Side Visor", "the future looks bright."),
    ("Hidden Package", "you found it. it found you."),
    ("Cosmic Carton", "holds a dozen small stars."),
]
FLAVOR = dict(EXOTICS)
RANKS = ["Raw Egg", "Fresh Egg", "Soft Boiled", "Over Easy", "Sunny Side Up", "Hard Boiled",
         "Deviled", "Scrambler", "Eggs Benedict", "Golden Yolk", "Egg Legend", "YOLK's Favorite"]
STATS = ["WEALTH", "MIND", "BODY", "CREATIVITY", "KNOWLEDGE", "BONDS"]
ALIAS = {"money": 1, "debt": 1, "save": 1, "work": 1, "meditate": 2, "calm": 2, "health": 3, "fit": 3,
         "sleep": 3, "house": 3, "home": 3, "create": 4, "art": 4, "code": 4, "music": 4, "guitar": 4,
         "game": 4, "build": 4, "learn": 5, "read": 5, "study": 5, "love": 6, "family": 6, "friends": 6,
         "people": 6, "relationships": 6, "cats": 6}
NO_HURRY = ["no hurry. one thing is enough.", "small steps still count.", "resting is allowed. i checked.",
            "you don't have to do it all today.", "finish one. that's the trick."]


def rank_name(pk):
    r = pk // 10
    return RANKS[r] if r < len(RANKS) else f"{RANKS[-1]} +{r - len(RANKS) + 1}"


def today():
    """SHELL's day number: its clock runs on local time, so this is the local day."""
    t = time.time()
    return int(t + time.localtime(t).tm_gmtoff) // 86400


# ---------------------------------------------------------------- the list
def clean(s):
    s = s.replace("\r", "").replace("‘", "'").replace("’", "'").replace("“", '"')
    s = s.replace("”", '"').replace("–", "-").replace("—", "-")
    s = "".join(c for c in s if ord(c) < 128)      # SHELL's font only has plain characters
    return s.strip()


def find_stat(word):
    word = word.lower()
    for i, s in enumerate(STATS):
        if s.lower()[:3] == word[:3]:
            return i + 1
    return ALIAS.get(word)


def take_stat(line):
    m = re.search(r"@([A-Za-z]+)\s*$", line)
    if not m:
        return line, None
    return clean(line[:m.start()]), find_stat(m[1])


def parse(text):
    lists, cur = [], None
    for raw in text.split("\n"):
        line = clean(raw)
        if not line or line.startswith("#"):
            continue
        if line.startswith("=="):
            name, stat = take_stat(clean(line[2:]))
            cur = {"name": name.upper() or "QUESTS", "items": [], "stat": stat}
            lists.append(cur)
            continue
        if cur is None:
            cur = {"name": "QUESTS", "items": [], "stat": None}
            lists.append(cur)
        daily = line.startswith("~")
        if daily:
            line = clean(line[1:])
        line, stat = take_stat(line)
        m = re.match(r"^(.*?)\s*\|\s*(.*)$", line)
        q = {"text": m[1] if m else line, "kind": "task", "daily": daily, "stat": stat or cur["stat"]}
        if m:
            goal = m[2].lower()
            if goal.startswith("debt"):
                q["kind"], q["debt"] = "debt", clean(re.sub(r"^:", "", goal[4:]))
            else:
                n = re.sub(r"[^\d]", "", goal)
                if n and int(n) > 0:
                    q["kind"], q["target"] = "money", int(n)
        if daily:
            q["kind"] = "task"
            q.pop("target", None)
            q.pop("debt", None)
        if q["text"] == "":
            q["text"] = "?"
        q["key"] = (cur["name"] + "/" + q["text"]).lower().replace("|", "/")
        cur["items"].append(q)
    return lists


def read(path):
    return path.read_bytes().decode("latin-1") if path.exists() else None


def write(path, text):
    import shellio
    shellio.text(path, text)


# ---------------------------------------------------------------- saved progress
def empty_state():
    return {"done": set(), "got": {}, "amt": {}, "start": {}, "clear": set(), "loot": [], "pk": 0,
            "day": {}, "dg": {}, "xp": [0] * 6}


def parse_state(text):
    S = empty_state()
    for line in (text or "").split("\n"):
        p = line.split("|")
        k = p[0]
        num = lambda i: int(p[i]) if len(p) > i and re.match(r"^-?\d+$", p[i]) else 0
        if k == "done" and len(p) > 1:
            S["done"].add(p[1])
        elif k in ("got", "amt", "start", "day", "dg") and len(p) > 2:
            S[k][p[1]] = num(2)
        elif k == "clear" and len(p) > 1:
            S["clear"].add(p[1])
        elif k == "loot" and len(p) > 1:
            S["loot"].append({"r": num(1) or 1, "power": num(2) or 1, "name": p[3] if len(p) > 3 else "?"})
        elif k == "xp" and 1 <= num(1) <= 6:
            S["xp"][num(1) - 1] = num(2)
        elif k == "pk":
            S["pk"] = num(1)
    return S


def dump_state(S):
    t = [f"pk|{S['pk']}"]
    t += [f"done|{k}" for k in sorted(S["done"])]
    for k in ("got", "amt", "start"):
        t += [f"{k}|{key}|{v}" for key, v in sorted(S[k].items())]
    t += [f"clear|{k}" for k in sorted(S["clear"])]
    for k in ("day", "dg"):
        t += [f"{k}|{key}|{v}" for key, v in sorted(S[k].items())]
    t += [f"xp|{i + 1}|{v}" for i, v in enumerate(S["xp"])]
    t += [f"loot|{l['r']}|{l['power']}|{l['name']}" for l in S["loot"]]
    return "\n".join(t) + "\n"


def ensure():
    """The Mac's copy, made the first time from SHELL (if plugged in), else her newest
    plug-in backup, else the starter list. A copy from SHELL or a backup also becomes the
    merge base, so whatever SHELL does after it merges in cleanly."""
    if LIST.exists():
        return
    DIR.mkdir(parents=True, exist_ok=True)
    shell = Path(os.environ.get("YOLK_SHELL", "/Volumes/SHELL/YOLK")) / "quests"
    found = None
    if (shell / "list.txt").exists():
        found = shell
    elif BACKUPS.is_dir() and not os.environ.get("YOLK_DATA"):
        for b in sorted(BACKUPS.iterdir(), reverse=True):
            if (b / "quests" / "list.txt").exists():
                found = b / "quests"
                break
    if found:
        lst, st = read(found / "list.txt"), read(found / "state.txt") or ""
        for path, text in ((LIST, lst), (BASE_LIST, lst), (STATE, st), (BASE_STATE, st)):
            write(path, text)
    else:
        write(LIST, read(STARTER) or "== QUESTS\n")
        write(STATE, "")


# ---------------------------------------------------------------- debts (from FINANCE, like SHELL)
def debts():
    f = DATA / "finance.json"
    if not f.exists():
        return None
    try:
        import finance
        text = finance.summary(json.loads(f.read_text()), "")
    except Exception:
        return None
    out = {"total": None, "each": []}
    for line in text.split("\n"):
        m = re.match(r"^debt=(-?\d+)", line)
        if m:
            out["total"] = int(m[1])
        m = re.match(r"^D\|(.*?)\|(-?\d+)", line)
        if m:
            out["each"].append((m[1].lower(), int(m[2])))
    return out


def debt_now(q, D):
    if not D or D["total"] is None:
        return None
    if q["debt"] == "":
        return D["total"]
    for name, bal in D["each"]:
        if q["debt"] in name:
            return bal
    return 0                      # FINANCE has numbers but not this debt: it's gone


def money(n):
    return ("-$" if n < 0 else "$") + f"{abs(n):,}"


def progress(q, S, D, day):
    """(tenths 0..10, a line about it, dollars hidden version of that line)"""
    if q["daily"]:
        return (10 if S["day"].get(q["key"]) == day else 0), None, None
    if q["kind"] == "task":
        return (10 if q["key"] in S["done"] else 0), None, None
    if q["kind"] == "money":
        amt = S["amt"].get(q["key"], 0)
        line = f"{money(amt)} of {money(q['target'])}"
        return min(10, amt * 10 // q["target"]), line, line
    now = debt_now(q, D)
    if now is None:
        return 0, "waiting for FINANCE numbers", "waiting for FINANCE numbers"
    start = S["start"].get(q["key"], 0)
    if now > start:
        start = S["start"][q["key"]] = now
    if now <= 0:
        return 10, "paid off!", "paid off!"
    gone = (start - now) * 100 // start
    return (start - now) * 10 // start, f"{money(now)} left . {gone}% gone", f"{gone}% gone"


# ---------------------------------------------------------------- loot
def roll(S, min_r):
    pool = RARITY[min_r - 1:]
    x, r = random.randint(1, sum(w for _, w, _ in pool)), min_r
    while x > RARITY[r - 1][1]:
        x -= RARITY[r - 1][1]
        r += 1
    name = random.choice(EXOTICS)[0] if r == 5 else random.choice(PREFIX[r - 1]) + " " + random.choice(GEAR)
    item = {"r": r, "name": name, "power": RARITY[r - 1][2] + random.randint(0, 2)}
    S["loot"].append(item)
    return item


def item_json(item):
    return {"r": item["r"], "rarity": RARITY[item["r"] - 1][0], "name": item["name"], "power": item["power"],
            "flavor": FLAVOR.get(item["name"]) if item["r"] == 5 else None}


def collect(lists, S, D, day):
    """Gives out everything earned since last time; returns the events to show."""
    events = []

    def package(why, stat):
        S["pk"] += 1
        events.append({"kind": "drop", "item": item_json(roll(S, 1)), "why": why})
        if stat:
            S["xp"][stat - 1] += 1
            if S["xp"][stat - 1] % 5 == 0:
                events.append({"kind": "level", "stat": STATS[stat - 1], "level": S["xp"][stat - 1] // 5 + 1})
        if S["pk"] % 10 == 0:
            events.append({"kind": "rank", "pk": S["pk"], "rank": rank_name(S["pk"])})
            events.append({"kind": "drop", "item": item_json(roll(S, 5)), "why": "rank up: " + rank_name(S["pk"])})

    for lst in lists:
        every, some = True, False
        for q in lst["items"]:
            t = progress(q, S, D, day)[0]
            if q["daily"]:
                if t >= 10 and S["dg"].get(q["key"]) != day:
                    S["dg"][q["key"]] = day
                    package(q["text"], q["stat"])
                continue
            some = True
            every = every and t >= 10
            got = S["got"].get(q["key"], 0)
            earn = (1 if t >= 10 else 0) if q["kind"] == "task" else t
            while got < earn:
                package(q["text"] if q["kind"] == "task" else f"{q['text']} {(got + 1) * 10}%", q["stat"])
                got += 1
            S["got"][q["key"]] = got
        ck = lst["name"].lower()
        if every and some and ck not in S["clear"]:
            S["clear"].add(ck)
            events.append({"kind": "clear", "list": lst["name"]})
            events.append({"kind": "drop", "item": item_json(roll(S, 4)), "why": lst["name"] + " cleared"})
    return events


# ---------------------------------------------------------------- what the page sees and does
def load():
    ensure()
    return parse(read(LIST) or ""), parse_state(read(STATE))


def view(on_mac=True, events=None):
    """Everything the quest page draws. Off the Mac, debt quests show only how much is gone."""
    with _lock:
        lists, S = load()
        D, day = debts(), today()
        if events is None:
            events = collect(lists, S, D, day)       # anything earned while away (debt going down)
        out = []
        for lst in lists:
            items, done = [], 0
            for q in lst["items"]:
                t, line, hidden = progress(q, S, D, day)
                done += t >= 10
                items.append({"key": q["key"], "text": q["text"], "kind": q["kind"], "daily": q["daily"],
                              "tenths": t, "sub": line if on_mac else hidden, "target": q.get("target"),
                              "amount": S["amt"].get(q["key"], 0) if q["kind"] == "money" else None,
                              "stat": STATS[q["stat"] - 1] if q["stat"] else None})
            out.append({"name": lst["name"], "items": items, "done": done,
                        "cleared": lst["name"].lower() in S["clear"]})
        write(STATE, dump_state(S))
        counts = [0] * 5
        for l in S["loot"]:
            counts[l["r"] - 1] += 1
        return {"lists": out, "pk": S["pk"], "rank": rank_name(S["pk"]),
                "power": 100 + sum(l["power"] for l in S["loot"]),
                "stats": [{"name": n, "level": x // 5 + 1, "fifths": x % 5} for n, x in zip(STATS, S["xp"])],
                "vault": [item_json(l) for l in reversed(S["loot"])], "counts": counts,
                "events": events, "rarities": [r[0] for r in RARITY]}


def act(data, on_mac=True):
    """One change from the page: check / uncheck / amount / add / remove / whatnow."""
    with _lock:
        lists, S = load()
        D, day = debts(), today()
        what, key = data.get("do"), str(data.get("key", ""))
        q = next((q for l in lists for q in l["items"] if q["key"] == key), None)
        if what == "whatnow":
            open_ = [(q, l["name"]) for l in lists for q in l["items"]
                     if q["kind"] == "task" and progress(q, S, D, day)[0] < 10]
            if not open_:
                return {"pick": None}
            q, name = random.choice(open_)
            return {"pick": {"key": q["key"], "text": q["text"], "list": name,
                             "stat": STATS[q["stat"] - 1] if q["stat"] else None}, "line": random.choice(NO_HURRY)}
        if what in ("add", "remove"):
            edit_list(what, data, lists)
            return view(on_mac)
        if not q:
            return {"error": "no such quest. did the list change on SHELL?"}
        if what == "check":
            if q["daily"]:
                S["day"][key] = day
            elif q["kind"] == "task":
                S["done"].add(key)
        elif what == "uncheck":
            if q["daily"]:
                S["day"].pop(key, None)
            else:
                S["done"].discard(key)
        elif what == "amount" and q["kind"] == "money":
            S["amt"][key] = max(0, min(10 ** 9, int(data.get("amount") or 0)))
        events = collect(lists, S, D, day)
        write(STATE, dump_state(S))
        return view(on_mac, events)


def edit_list(what, data, lists):
    """Adds a quest under a list, or takes one out, in list.txt itself (SHELL gets it on sync)."""
    text = read(LIST) or ""
    lines = text.split("\n")
    name = str(data.get("list", "")).upper()
    start = None                                     # the list's "==" line
    for i, line in enumerate(lines):
        c = clean(line)
        if c.startswith("==") and take_stat(clean(c[2:]))[0].upper() == name:
            start = i
            break
    if start is None:
        return
    end = len(lines)                                 # the next list's "==" line
    for i in range(start + 1, len(lines)):
        if clean(lines[i]).startswith("=="):
            end = i
            break
    if what == "add":
        words = re.sub(r"[|@~#=]", "", clean(str(data.get("text", ""))))[:60].strip()
        if not words:
            return
        last = start
        for i in range(start + 1, end):
            c = clean(lines[i])
            if c and not c.startswith("#"):
                last = i
        lines.insert(last + 1, ("~ " if data.get("daily") else "") + words)
    else:
        key = str(data.get("key", ""))
        for i in range(start + 1, end):
            found = parse("== " + name + "\n" + lines[i])
            if found and found[0]["items"] and found[0]["items"][0]["key"] == key:
                del lines[i]
                break
        else:
            return
    write(LIST, "\n".join(lines))


# ---------------------------------------------------------------- merging with SHELL
def merge_state(mac, shell, base):
    out = empty_state()
    add = lambda m, s, b: b + (m - b) + (s - b)
    out["pk"] = max(add(mac["pk"], shell["pk"], base["pk"]), mac["pk"], shell["pk"])
    out["xp"] = [max(add(m, s, b), m, s) for m, s, b in zip(mac["xp"], shell["xp"], base["xp"])]
    for k in ("done",):                              # changed on one side: that side wins
        for key in mac[k] | shell[k] | base[k]:
            m, s, b = key in mac[k], key in shell[k], key in base[k]
            if (m if m != b else s):
                out[k].add(key)
    out["clear"] = mac["clear"] | shell["clear"]     # once cleared, always cleared
    for k in ("got", "dg", "start"):                 # only ever go up
        for key in set(mac[k]) | set(shell[k]):
            out[k][key] = max(mac[k].get(key, 0), shell[k].get(key, 0))
    for k in ("amt", "day"):
        for key in set(mac[k]) | set(shell[k]) | set(base[k]):
            m, s, b = mac[k].get(key), shell[k].get(key), base[k].get(key)
            both = [x for x in (m, s) if x is not None]
            v = m if s == b else s if m == b else (max(both) if both else None)
            if v is not None:
                out[k][key] = v
    # loot: what both had, plus what each side found since
    def new(side):
        n = len(base["loot"])
        if side["loot"][:n] == base["loot"]:
            return side["loot"][n:]
        left = list(base["loot"])
        extra = []
        for l in side["loot"]:
            if l in left:
                left.remove(l)
            else:
                extra.append(l)
        return extra
    out["loot"] = list(base["loot"]) + new(mac) + new(shell)
    if len(out["loot"]) < max(len(mac["loot"]), len(shell["loot"])):
        out["loot"] = list(max(mac["loot"], shell["loot"], key=len))
    # a rank-up only reached by adding both sides together: neither handed out its exotic yet
    for _ in range((out["pk"] // 10) - (max(mac["pk"], shell["pk"]) // 10)):
        roll(out, 5)
    return out


def on_sync(shell_yolk):
    """Merges SHELL's quest log with the Mac's, then gives both the result. Returns how
    many quest steps came from SHELL (for the "what she took" count)."""
    shell = Path(shell_yolk) / "quests"
    with _lock:
        s_list, s_state = read(shell / "list.txt"), read(shell / "state.txt")
        if not LIST.exists():                         # first time: SHELL's is the real one
            if s_list is None:
                ensure()
            else:
                DIR.mkdir(parents=True, exist_ok=True)
                for path, text in ((LIST, s_list), (STATE, s_state or "")):
                    write(path, text)
                for path, text in ((BASE_LIST, s_list), (BASE_STATE, s_state or "")):
                    write(path, text)
                return 0
        m_list, b_list = read(LIST), read(BASE_LIST)
        if s_list is None or s_list == b_list or s_list == m_list:
            lst = m_list
        elif m_list == b_list:
            lst = s_list
        else:                                          # edited on both: the newer edit wins
            lst = s_list if (shell / "list.txt").stat().st_mtime > LIST.stat().st_mtime else m_list
        mac, base = parse_state(read(STATE)), parse_state(read(BASE_STATE))
        sh = parse_state(s_state)
        merged = dump_state(merge_state(mac, sh, base))
        took = max(0, sh["pk"] - base["pk"])
        if s_list != lst:
            write(shell / "list.txt", lst)
        if s_state != merged:
            write(shell / "state.txt", merged)
        for path, text in ((LIST, lst), (STATE, merged), (BASE_LIST, lst), (BASE_STATE, merged)):
            if read(path) != text:
                write(path, text)
        return took


if __name__ == "__main__":
    v = view()
    print(f"{v['rank']}  power {v['power']}  {v['pk']} quests done")
    for l in v["lists"]:
        print(f"\n== {l['name']}  {l['done']}/{len(l['items'])}" + ("  CLEARED" if l["cleared"] else ""))
        for q in l["items"]:
            mark = "[x]" if q["tenths"] >= 10 else "[ ]"
            print(f"  {mark} {'~ ' if q['daily'] else ''}{q['text']}" + (f"  ({q['sub']})" if q["sub"] else ""))
