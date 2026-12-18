#!/usr/bin/python3
"""Desk Moe art: pulls every Moe Fights fighter's poses out of the game file into assets/<fighter>/.

Source is ~/Desktop/MoeFights_beta.html (the Moe Fights master copy). Re-run after new fighters land,
then ./build.sh to put them in the app.
"""
import base64, io, json, os, re
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.expanduser("~/Desktop/MoeFights_beta.html")
OUT = os.path.join(HERE, "assets")
NEED = ["idle_01", "walk_01", "walk_02", "walk_03", "hit_01", "koed_01", "win_01"]
EXTRA = ["idle_02", "jump_01", "jump_02", "crouch_01", "punch_02", "block_01"]
WALK_H = 240   # pixels; drawn at half that on a Retina screen

html = open(SRC, encoding="utf-8").read()

def decode(b64):
    return Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGBA")

# same reading as moecastle/build_assets.py: the CHAR_SPRITES table, then CHAR_SPRITES.x.y = "..." lines
start = html.index("const CHAR_SPRITES = {")
end = html.index("const ARENAS", start)
table = html[start:end]
sprites = {}
cur = None
for m in re.finditer(r'''(\w+):\s*\{\s*(?=")|"(\w+)":\s*"data:image/\w+;base64,([^"]+)"''', table):
    if m.group(1):
        cur = m.group(1)
        sprites.setdefault(cur, {})
    elif cur:
        sprites[cur][m.group(2)] = m.group(3)
for m in re.finditer(r'''CHAR_SPRITES\.(\w+)\.(\w+)\s*=\s*"data:image/\w+;base64,([^"]+)"''', html):
    sprites.setdefault(m.group(1), {})[m.group(2)] = m.group(3)

# names and relative sizes from CHAR_META, e.g.  egg: { name: 'EGG', arena: 'arena14', scale: 0.62, ...
meta = {}
mstart = html.index("CHAR_META = {")
for m in re.finditer(r"(\w+): \{ name: '([^']+)'[^\n]*?scale: ([\d.]+)", html[mstart:html.index("};", mstart)]):
    meta[m.group(1)] = (m.group(2), float(m.group(3)))

manifest = {}
for char, frames in sorted(sprites.items()):
    if any(n not in frames for n in NEED):
        print("skip", char, "(missing", [n for n in NEED if n not in frames], ")")
        continue
    os.makedirs(os.path.join(OUT, char), exist_ok=True)
    walk = decode(frames["walk_01"])
    k = WALK_H / float(walk.crop(walk.getbbox()).height)   # one scale per fighter, set by the walk pose
    name, scale = meta.get(char, (char.upper(), 0.62))
    manifest[char] = {"name": name, "size": round(scale / 0.62, 2), "frames": []}
    for frame in NEED + EXTRA:
        if frame not in frames:
            continue
        im = decode(frames[frame])
        box = im.getbbox()
        if box:
            im = im.crop(box)
        im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
        im.save(os.path.join(OUT, char, frame + ".webp"), "WEBP", quality=85, method=4)
        manifest[char]["frames"].append(frame)

with open(os.path.join(OUT, "manifest.json"), "w") as f:
    json.dump(manifest, f, indent=0)
print(len(manifest), "fighters:", " ".join(manifest))
