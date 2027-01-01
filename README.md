# Shadow Fight 2 — Native Nintendo 3DS Port (`v1.0`)

An unofficial, fan-made **native C/C++ port** of *Shadow Fight 2* (`v1.9.38` / `versionCode 1000109`, with an optional offline **Special Edition** economy mode) built for the Nintendo 3DS family of systems — running at **60 FPS on Old 3DS and New 3DS**, with full **stereoscopic 3D** support and **all 7 Acts + Interlude + Titan**.

<p align="center">
  <img src="docs/screenshots/hermit-battle.png" alt="Shadow Fight 2 on Nintendo 3DS — Shadow vs Hermit" width="760">
</p>

> [!IMPORTANT]
> **No copyrighted game assets are included in this repository or its releases.**
> This project contains zero artwork, audio, animations, XML data, or proprietary binaries from Nekki. Releases distribute only the clean universal port binary and a standalone PC asset builder that extracts and converts data from your own legally obtained *Shadow Fight 2* `v1.9.38` (`armeabi-v7a`) APK.

> [!TIP]
> **`v1.0` is out now!** Download the standalone builder for **Windows**, **macOS**, or **Linux** from the **[Releases](https://github.com/mangoasan/sf2-3ds/releases/latest)** page — no compiler or Python setup required.

---

## Project Snapshot

| Property | Status |
| :--- | :--- |
| **Release** | **`v1.0`** (Full Single-Player Campaign) |
| **Type** | Native C/C++ port (not an Android emulator) |
| **Supported Hardware** | Old 3DS / Old 3DS XL / Old 2DS & New 3DS / New 3DS XL / New 2DS XL |
| **Performance** | **~60 FPS** on Old 3DS (fits in 31 MiB heap) and New 3DS |
| **Stereoscopic 3D** | Full 3D depth on arenas, VS screens, and maps; crisp screen-plane HUD/text |
| **Playable Content** | **Acts I–VII**, **Interlude**, **Gates of Shadows**, **Titan** (ending & credits), **Eclipse Mode**, **Ascension**, **Forge**, **Achievements** |
| **Languages** | All **12 original languages** (`EN, RU, DE, FR, ES, IT, PT, TR, JP, KR, ZH-CN, ZH-TW`, including CJK) |
| **Economy Modes** | Classic `1.9.38` or offline **Special Edition** (exact SE rewards) |
| **Formats** | All-in-one **`.cia`** (HOME Menu, 3D banner + stereo koto audio) and **`.3dsx`** (Homebrew Launcher) with shared saves |
| **License** | GNU General Public License v3.0 (GPL-3.0) |

---

## Key Features

- **True 60 FPS on Old & New 3DS:** Written in native C/C++ optimized for ARM11 / PICA200, tested on real Old 3DS and New 3DS hardware.
- **Full Single-Player Campaign (Acts I–VII + Titan):** Every act, bodyguard, boss, tournament, survival, challenge, Gates of Shadows, Interlude, and Titan through the ending and credits.
- **Eclipse Mode, Ascension & Forge:** Boss rematches with boss weapon drops, shadow energy orbs, weapon/armor enchantments, Monk set & Ascension wheel, perks, achievements, and a built-in Cheats menu.
- **Stereoscopic 3D & Dual-Screen UI:** Multi-layered arena parallax and 3D VS screens, native touch-friendly bottom screen bar, and a built-in **Nintendo 3DS Controls** diagram inside Settings.
- **Native 3DS HOME Menu Integration:** Clean 16-slot SMDH icon, stacked 3D CGFX banner (`SHADOW FIGHT 2`), and stereo koto audio (`win.wav`), generated locally from your own APK.
- **12 Languages + CJK:** Full localization with crisp 1:1 fonts for Latin/Cyrillic and multi-sheet `GPU_A4` fonts for Japanese, Korean, Simplified Chinese, and Traditional Chinese.
- **Shared Save File:** Both `.cia` and `.3dsx` read and write the same save file at `sdmc:/3ds/sf2/save.sf2`.

---

## World Map

<p align="center">
  <img src="docs/screenshots/world-map.png" alt="Shadow Fight 2 on Nintendo 3DS — Act II World Map" width="760">
</p>

---

## Controls

The port includes a built-in Nintendo 3DS controls diagram right inside **Settings → Controls**:

| Battle Controls | Menu Controls |
| :---: | :---: |
| ![Battle Controls](docs/screenshots/controls-battle.png) | ![Menu Controls](docs/screenshots/controls-menu.png) |

| Button | Battle | Menus & Shop |
| :--- | :--- | :--- |
| **Circle Pad / D-Pad** | Move, jump, crouch, roll, directional combos | Navigate |
| **A** | Punch / Weapon | Confirm / Buy |
| **B** | Kick | Back |
| **X** | Magic | Equip / Try On weapon |
| **Y** | Ranged weapon | Switch currency (Coins / Rubies) |
| **L / R** | — | Switch tabs |
| **START** | Pause | Open side menu |
| **SELECT** | Toggle FPS / performance overlay | — |
| **Touchscreen** | Pause & Magic ring | Full touch navigation |

---

## Installation (`v1.0`)

You do **not** need to compile any C/C++ code or install Python manually. Everything is bundled in the standalone PC builder:

1. **Download the builder for your OS** from **[GitHub Releases](https://github.com/mangoasan/sf2-3ds/releases/latest)**:
   - **Windows x64:** `SF2-3DS-Extractor-Windows-x64.zip`
   - **macOS (Apple Silicon):** `SF2-3DS-Extractor-macOS-arm64.zip`
   - **Linux x64:** `SF2-3DS-Extractor-Linux-x64.tar.gz` *(requires `glibc 2.38+`, e.g. Ubuntu 24.04+, Debian 13+, Fedora 39+, Arch)*
2. **Unzip and launch:**
   - **Windows:** double-click `Run_Windows.bat` *(if Windows SmartScreen warns about an unsigned script, click **More info → Run anyway**)*
   - **macOS:** double-click `Run_macOS.command`
   - **Linux:** run `./Run_Linux.sh`
3. **Select your Shadow Fight 2 `v1.9.38` (`versionCode 1000109`, `armeabi-v7a`) APK:**
   - **Automatic mode (default):** the builder verifies your APK, automatically downloads the official 1.9.38 Act 2–7 `.dz` packs (~230 MB) from Nekki's servers with resume support, verifies every pack against its exact SHA-256 checksum, and cleans up temporary caches automatically when done.
   - **Local packs mode (optional):** you can also select your own local `.zip`, `.obb`, or folder containing the `.dz` packs.
4. **Copy to your 3DS and play:**
   - **`.cia` (recommended):** install the generated `ShadowFight2.cia` (~270 MB all-in-one) via **FBI** — all game data is embedded inside.
   - **`.3dsx` (Homebrew Launcher):** copy the generated `sd_card/` folder to the root of your 3DS SD card (`sdmc:/3ds/ShadowFight2/ShadowFight2.3dsx` + `sdmc:/3ds/sf2/data/`).

---

## Development Progress

See [ROADMAP.md](ROADMAP.md) for the complete milestone checklist.

| Component | Status | Notes |
| :--- | :---: | :--- |
| Native 3DS Engine & Combat Loop | Done | ~60 FPS on Old & New 3DS, physics, perks, AI, audio mixer |
| Menus, World Map, Armory & Forge | Done | Smooth try-on animations, enchantments, achievements, 12 languages |
| Special Edition Economy Mode | Done | Exact SE 3.0.9 ruby/coin reward tables, offline progression |
| Acts I–VI + Interlude + Gates of Shadows | Done | Lynx, Hermit, Butcher, Wasp, Widow, Shogun — all playable start to finish |
| Eclipse Mode & Ascension | Done | Boss rematches, boss weapons, Monk set & Ascension wheel |
| Act VII — Titan & Ending | Done | Full final chapter, bodyguards, Titan boss fight, ending & credits |
| Standalone PC Builder & `v1.0` Release | Done | Windows / macOS / Linux builders, 3D banner + stereo audio, `.cia` & `.3dsx` |

---

## Limitations (`v1.0`)

- Offline single-player port only (no online Underworld Raids or Clans).
- Linux x64 prebuilt `bannertool` / `makerom` require `glibc 2.38+`.

---

## Development & Transparency

- The port is a native C/C++ reimplementation (`engine/`, `fighter/`, `extractor/`, `tools/`) verified against *Shadow Fight 2* `v1.9.38` behavior and tested on real Old 3DS / New 3DS hardware.
- **AI Disclosure:** AI coding assistants were used extensively during development for ARM reverse-engineering verification, C/C++ engine implementation, asset tooling, and automated testing. All source code is public in this repository under GPL-3.0.
- Uses official open-source 3DS packaging tools: `makerom` (Project_CTR), `bannertool`, and `dzip-cli`.

---

## Support the Project

This port is completely free and open-source. If you enjoy playing *Shadow Fight 2* on your 3DS and want to support future updates and ports, you can buy me a coffee on **[Ko-fi](https://ko-fi.com/asinus)**.

---

## Feedback & Community

- Have a question or suggestion? Open a topic in **Discussions** or **Issues**.
- Found a bug? Use the **Bug Report** or **Hardware Test Report** issue templates and include your 3DS model (Old/New 3DS/2DS) and format (`.cia`/`.3dsx`).
- Please do **not** post links to APKs, ROMs, or copyrighted game files anywhere in Issues or Discussions — they will be removed immediately.

---

## Legal Notice & Credits

- *Shadow Fight 2* and all associated characters, artwork, music, sound effects, and trademarks are the property of **Nekki**.
- This is an unofficial, non-commercial fan project and is not affiliated with, endorsed by, or supported by Nekki or Nintendo.
- No copyrighted assets are hosted or distributed in this repository or its releases.
