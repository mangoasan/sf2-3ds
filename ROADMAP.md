# Roadmap

This document tracks the public development milestones for the native Nintendo 3DS port of *Shadow Fight 2*.

---

## Milestone 1 — Core Engine, Game Shell & Acts I–II (Completed)

- [x] Native C/C++ engine running at ~60 FPS on Old 3DS and New 3DS
- [x] Stereoscopic 3D support (layered arena depth, 3D VS screens, screen-plane HUD/text)
- [x] Full UI flow: intro, world map, armory/weapon shop, profile, quests, dialogs, achievements
- [x] Smooth weapon, armor, and helm try-on animations in the armory
- [x] Audio mixer and original music/SFX playback
- [x] Optional offline Special Edition economy mode (exact SE 3.0.9 ruby/coin tables, no ads/energy)
- [x] LZMA2 asset compression and 3DS GPU texture formats (`ETC1` / `RGB8` / `RGBA8` / `A8`)
- [x] **Act I (Lynx):** complete playthrough including boss defeat and Act II transition
- [x] **Act II (Hermit):** complete playthrough

---

## Milestone 2 — Eclipse Mode, Forge, Ascension & Asset Builder (Completed)

- [x] Eclipse Mode quests, map toggle, boss rematches, and boss weapon drops
- [x] Forge, shadow energy orbs, and weapon/armor enchantments
- [x] Ascension mode (tickets, roulette, Monk set & Tempest Rage)
- [x] Runtime asset loading from SD card (`sdmc:/3ds/sf2/data/`) or embedded `.cia` RomFS
- [x] Standalone PC Asset Builder (Windows / macOS / Linux) with automatic official `.dz` pack download, resume, SHA-256 verification, and auto-cleanup
- [x] Open-source repository (`engine/`, `fighter/`, `extractor/`, `tools/`)

---

## Milestone 3 — Acts III & IV (Completed)

- [x] **Act III (Butcher):** stages, bodyguards, boss mechanics, and equipment
- [x] **Act IV (Wasp):** stages, bodyguards, boss mechanics, and equipment
- [x] Perks, time bomb, ranged weapons, and combat rules across Acts III–IV
- [x] Memory and frame-pacing verification on Old 3DS

---

## Milestone 4 — Acts V & VI + Interlude (Completed)

- [x] **Act V (Widow):** stages, bodyguards, boss mechanics, and equipment
- [x] **Act VI (Shogun):** stages, bodyguards, boss mechanics, and equipment
- [x] Gates of Shadows and Interlude progression

---

## Milestone 5 — Act VII (Titan) & `v1.0` Release (Completed)

- [x] **Act VII (Titan):** full chapter, bodyguards, May, Titan final boss fight, ending & credits
- [x] All 12 original languages (including CJK fonts) and built-in Nintendo 3DS Controls screen
- [x] Native 3D HOME Menu banner, 16-slot SMDH icon, and stereo koto audio (`win.wav`) for `.cia`
- [x] Clean public `v1.0` release (`.cia` & `.3dsx` builders, zero copyrighted assets)
