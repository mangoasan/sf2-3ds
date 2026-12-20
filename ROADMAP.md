# Roadmap

This document tracks the public development milestones for the native Nintendo 3DS port of *Shadow Fight 2*.

---

## Milestone 1 — Core Engine, Game Shell & Acts I–II (Completed)

- [x] Native C/C++ engine running at locked 60 FPS on Old 3DS and New 3DS
- [x] Stereoscopic 3D support (layered arena depth + screen-plane UI/text)
- [x] Full UI flow: intro, world map, armory/weapon shop, profile, quests, dialogs, achievements
- [x] Smooth weapon, armor, and helm try-on animations in the armory
- [x] Audio mixer and original music/SFX playback
- [x] Optional offline Special Edition economy mode (exact ruby/coin tables, no ads/energy)
- [x] LZMA2 asset compression (~104 MB total data size)
- [x] **Act I (Lynx):** complete playthrough including boss defeat and Act II transition
- [x] **Act II (Hermit):** complete playthrough

---

## Milestone 2 — Eclipse Mode & First Public Beta (`v0.1-beta`) (In Progress)

- [x] Eclipse Mode quest actions, map button/mask handling, and reward logic in engine
- [ ] Eclipse Mode battle packs and boss weapon drops (e.g. Lynx's Claws)
- [ ] Switch runtime asset loading from embedded `romfs:/` to SD card (`sdmc:/3ds/sf2/`)
- [ ] Build one-click PC Asset Packer (Windows / macOS / Linux) from user-supplied `v1.9.38` APK
- [ ] Publish clean `.3dsx` and `.cia` binaries (~1–3 MB, zero assets) on GitHub Releases
- [ ] Publish clean open-source repository (`engine/`, `fighter/`, `packer/`)

---

## Milestone 3 — Acts III & IV (Planned)

- [ ] **Act III (Butcher):** stages, bodyguards, boss mechanics, and equipment
- [ ] **Act IV (Wasp):** stages, bodyguards, boss mechanics, and equipment
- [ ] Remaining perks and combat rules introduced in Acts III–IV
- [ ] Memory and frame-pacing verification on Old 3DS

---

## Milestone 4 — Acts V & VI + Interlude (Planned)

- [ ] **Act V (Widow):** stages, bodyguards, boss mechanics, and equipment
- [ ] **Act VI (Shogun):** stages, bodyguards, boss mechanics, and equipment
- [ ] Gates of Shadows and Interlude progression

---

## Milestone 5 — Act VII (Titan) & `v1.0` Release (Planned)

- [ ] **Act VII (Titan):** full chapter, May, and final boss fight
- [ ] Polish pass across all Old 3DS / New 3DS models
- [ ] Custom 3D Home Menu banner, icon, and jingle for `.cia`
- [ ] FBI QR code & Universal-Updater compatibility
