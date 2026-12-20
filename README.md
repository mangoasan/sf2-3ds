# Shadow Fight 2 — Native Nintendo 3DS Port

An unofficial, fan-made **native C/C++ port** of *Shadow Fight 2* (targeting `v1.9.38` with an optional **Special Edition** offline economy mode) built for the Nintendo 3DS family of systems — running at **60 FPS on Old 3DS and New 3DS**, with **stereoscopic 3D** support.

> [!IMPORTANT]
> **No copyrighted game assets are included in this repository.**
> This project contains zero artwork, audio, animations, XML data, or proprietary binaries from Nekki. Public releases will distribute only clean port binaries and a PC asset packer that extracts and converts data from your own legally obtained *Shadow Fight 2* `v1.9.38` APK.

> [!NOTE]
> **Current Status: Work in Progress (Pre-Beta)**
> Acts I and II are playable on real Old 3DS hardware at 60 FPS. The next milestone before the first public beta (`v0.1-beta`) is separating packed game data onto the SD card, finishing Eclipse Mode, and shipping a one-click PC asset packer.
> **Star** this repository or click **Watch -> Custom -> Releases** to get notified when the first public beta drops!

---

## Project Snapshot

| Property | Status |
| :--- | :--- |
| **Type** | Native C/C++ port (not an Android emulator) |
| **Supported Hardware** | Old 3DS / Old 3DS XL / Old 2DS & New 3DS / New 3DS XL / New 2DS XL |
| **Performance** | Locked **60 FPS** on Old 3DS and New 3DS |
| **Stereoscopic 3D** | Supported (depth on multi-layer backgrounds, crisp screen-plane UI/text) |
| **Playable Content** | Intro, full menus, weapon shop, **Act I (Lynx)** & **Act II (Hermit)** |
| **Economy Modes** | Classic `1.9.38` or offline **Special Edition** (no ads, no energy timers) |
| **Planned Formats** | `.3dsx` (Homebrew Launcher) and `.cia` (Home Menu) |
| **License** | GNU General Public License v3.0 (GPL-3.0) |

---

## Key Features

- **True 60 FPS on Old 3DS:** Written in native C/C++ specifically optimized for the 3DS CPU/GPU (ARM11 / PICA200), keeping smooth frame pacing in fights, menus, and the armory without requiring a New 3DS.
- **Stereoscopic 3D:** Multi-layered arena backgrounds and map scenery render with stereoscopic depth, while HUD elements, dialogs, and text stay on the screen plane for comfortable reading.
- **Complete Game Shell:** Working intro, interactive world map, quest dialogs, achievements, save system, and armory with smooth weapon/armor try-on animations.
- **Physical Controls & Dual-Screen UI:** Designed for 3DS buttons and dual screens rather than touchscreen-only mobile controls.
- **Offline Special Edition Mode:** Optional built-in Special Edition economy (exact ruby/coin rewards, zero ads, zero energy limits, zero online nag screens), plus the ability to play with classic `1.9.38` progression.
- **Compact Asset Packing:** Game data is compressed with LZMA2 (~104 MB total) with zero noticeable stutter during gameplay.

---

## Development Progress

See [ROADMAP.md](ROADMAP.md) for the full milestone breakdown.

| Component | Status | Notes |
| :--- | :---: | :--- |
| Native 3DS Engine & Combat Loop | Done | 60 FPS on Old & New 3DS, physics, perks, AI, audio mixer |
| Menus, World Map & Armory | Done | Full shop, smooth try-on blending, profile, settings |
| Special Edition Economy Mode | Done | Exact ruby/coin reward tables, offline progression |
| Act I — Lynx (Bodyguards + Boss) | Done | Playable start to finish, including transition to Act II |
| Act II — Hermit (Bodyguards + Boss) | Done | Playable start to finish |
| Eclipse Mode | In Progress | Engine quest/reward support implemented; battle packs next |
| SD-Card Asset Loading & PC Packer | In Progress | Required for legal public beta (`v0.1-beta`) |
| Acts III & IV — Butcher & Wasp | Planned | Next content milestone after Eclipse + Packer |
| Acts V & VI — Widow & Shogun | Planned | Including Gates of Shadows / Interlude |
| Act VII — Titan & `v1.0` Polish | Planned | Final act, 3D Home Menu banner/jingle, full release |

---

## How Installation Will Work (Public Beta)

To keep the project 100% legal and easy to install without requiring any compiler toolchain:

1. **Download the release** from the GitHub **Releases** tab once `v0.1-beta` is live:
   - Clean port binary (`.3dsx` or `.cia`, ~1–3 MB — code only).
   - One-click PC Asset Packer (`Windows` / `macOS` / `Linux`).
2. **Prepare game data on your PC:**
   - Provide your own legally obtained **Shadow Fight 2 `v1.9.38` (`armeabi-v7a`) APK** to the packer.
   - The tool verifies the APK, converts and packs the assets into a ready-to-use `sf2/` folder.
3. **Copy to your 3DS SD card and play:**
   - Place the generated `sf2/` folder on your SD card (e.g. `sdmc:/3ds/sf2/`).
   - Launch via Homebrew Launcher (`.3dsx`) or install the `.cia` with FBI.

Future updates will only require replacing the small `.3dsx`/`.cia` binary — no need to repack the game assets for every patch.

---

## Development & Transparency

- The port is a clean-room native C/C++ implementation built and verified against the behavior of *Shadow Fight 2* `v1.9.38`.
- **AI Disclosure:** AI coding assistants are used during development for parts of the C/C++ implementation, tooling, and debugging, with all builds verified and tested on real Old 3DS / New 3DS hardware and automated checks.
- **Source Code:** Clean source code (`engine/`, `fighter/`, and the standalone asset packer) will be published alongside the first public beta once SD-card asset separation is complete.

---

## Feedback & Community

- Have a question or suggestion? Open a topic in **Discussions** or **Issues**.
- Found a bug once betas are out? Use the **Bug Report** or **Hardware Test Report** issue templates and include your 3DS model.
- Please do **not** post links to APKs, ROMs, or copyrighted game files anywhere in Issues or Discussions — they will be removed immediately.

---

## Legal Notice & Credits

- *Shadow Fight 2* and all associated characters, artwork, music, sound effects, and trademarks are the property of **Nekki**.
- This is an unofficial, non-commercial fan project and is not affiliated with, endorsed by, or supported by Nekki or Nintendo.
- No copyrighted assets are hosted or distributed in this repository or its releases.
