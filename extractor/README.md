# Shadow Fight 2 (1.9.38) — 3DS Asset Extractor

Подготавливает все данные игры для Nintendo 3DS (Old 3DS и New 3DS) из вашего собственного APK **Shadow Fight 2 1.9.38** (`versionCode 1000109`).

## Что делает программа

1. Проверяет пакет `com.nekki.shadowfight`, версию `1.9.38` (`versionCode 1000109`), контрольные суммы `ShadowFight2.s3e` и всех `.dz`-паков. Любой чужой, старый или повреждённый APK отклоняется.
2. Извлекает оригинальный `ShadowFight2.s3e`, ресурсы и `.dz`-паки (если паки лежат в отдельном OBB или папке — укажите их в поле Extra packs).
3. Конвертирует графику, шрифты всех 12 языков, анимации, звуки, музыку и ролики в форматы 3DS. C-код порта на компьютере пользователя не компилируется: используется один универсальный бинарник.
4. Собирает из картинок и звука вашего APK иконку 48×48/24×24, локализованный заголовок на 12 языков меню 3DS и 3D-баннер, и выдаёт:
   - `sd_card/3ds/ShadowFight2/ShadowFight2.3dsx` и `sd_card/3ds/sf2/data/` — просто скопировать на SD-карту.
   - `ShadowFight2.cia` — установить через FBI (использует ту же папку данных `sdmc:/3ds/sf2/data/` и то же сохранение `sdmc:/3ds/sf2/save.sf2`, что и `.3dsx`).

## Запуск

- **macOS** (проверено на macOS arm64): установите зависимости `pip3 install -r requirements.txt` и откройте `Run_macOS.command` двойным кликом (или в терминале: `python3 sf2_extractor.py путь/к/sf2_1.9.38.apk --out ~/Desktop/SF2_3DS`).
- **Windows** (подготовлено, на живой Windows не проверялось): установите Python 3 (`pip install -r requirements.txt`) и `ffmpeg`, запустите `Run_Windows.bat`.
- **Linux** (подготовлено, на живом Linux не проверялось): установите Python 3 (`pip3 install -r requirements.txt`), `tk` и `ffmpeg`, запустите `./Run_Linux.sh`.

## Внешние официальные инструменты для `.cia` и баннера

- `makerom` v0.19.0 — https://github.com/3DSGuy/Project_CTR/releases/tag/makerom-v0.19.0
- `bannertool` v1.2.3 — https://github.com/carstene1ns/3ds-bannertool/releases/tag/1.2.3
