# Desk Moe

A desktop pet. Egg from Moe Fights lives on the Mac screen; now and then another fighter drops by. This Mac only (in `.vercelignore`).

- `main.swift` is the whole app (AppKit, no Xcode project). `HOME` picks who lives here, `BASE_H` the size.
- `build_assets.py` reads `~/Desktop/MoeFights_beta.html` (the Moe Fights master copy) and writes each fighter's poses to `assets/<key>/` plus `manifest.json` (name + relative size from `CHAR_META`). New fighter in Moe Fights? Run it, then `./build.sh`.
- `./build.sh` compiles into `build/Desk Moe.app` (gitignored) and copies it to `~/Desktop/Desk Moe.app`. Quit the running one first (menu bar icon → Quit).
- Poses used: idle_01 (stand), idle_02 (think), walk_01-03, crouch_01 (sit, nap with z's, landing), win_01 (wave + hearts), punch_02, jump_01/02 (hop, fall), hit_01 (being carried), koed_01 (dizzy after a hard drop).
- Testing: `open ~/Desktop/"Desk Moe.app" --args --visit` makes a friend arrive after 2 seconds. Screen check: `screencapture -x out.png`.
- Settings live in the app's UserDefaults (`com.80eggs.deskmoe`): `size`, `visits`.
