#!/usr/bin/env python3
"""The films of assets/video for the console, which has no decoder of H.264 (Old 3DS): intro.mp4 of every start and those the story shows
(ShowVideo: shadow_gate.mp4 behind the last fight of zone 6, Shadow_fight_ending.mp4 behind the Titan).

The frames are read by AVFoundation (tools/film/frames.swift), scaled to the width of the top screen and packed by
tools/film/encode.c: blocks of ETC1, only those that changed (engine/include/sf2/film.h). The sound is 16-bit PCM at 32 kHz.
Everything is cached in build/film by the checksums of the input and of the tools, because it takes a minute.

Files of a film: film/<name>.sf2 (FILM: sizes, rate, offset of every frame), film/<name>.bin (the frames), film/<name>_sound.sf2 (MUSC; that of
the first film is film/sound.sf2).
"""
import hashlib
import json
import os
import platform
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import sf2_data_files as D
from sf2_fight_sounds_assets import decode_audio_wav
from sf2_recovery import INPUT, ROOT
from sf2_roots import found

FILM = INPUT / 'assets/video/intro.mp4'
STORY = {'shadow_gate': 'unpacked/ZONE_6/assets/video/shadow_gate.mp4', 'Shadow_fight_ending': 'unpacked/ZONE_7_3/assets/video/Shadow_fight_ending.mp4'}
TOOLS = ROOT / 'tools/film'
VERSION, WIDTH, HEIGHT, TEXTURE, STEP, LIMIT, SOUND_RATE = 1, 400, 224, (512, 256), 1, 30, 32000
NAMES = ('intro.sf2', 'intro.bin', 'sound.sf2')


def names_of(name):
    return (f'{name}.sf2', f'{name}.bin', 'sound.sf2' if name == 'intro' else f'{name}_sound.sf2')


def key(film=FILM, names=NAMES):
    h = hashlib.sha256(repr((VERSION, names, WIDTH, HEIGHT, TEXTURE, STEP, LIMIT, SOUND_RATE)).encode())
    for p in (film, TOOLS / 'frames.swift', TOOLS / 'encode.c', ROOT / 'engine/src/film.c', ROOT / 'engine/include/sf2/film.h'):
        h.update(p.read_bytes())
    return h.hexdigest()[:16]


def samples(data, rate=SOUND_RATE):
    """The samples of a WAVE file with stereo 16-bit PCM (afconvert writes the extensible header)."""
    at, form = 12, None
    while at + 8 <= len(data):
        name, size = struct.unpack_from('<4sI', data, at)
        if name == b'fmt ':
            form = struct.unpack_from('<HHIIHH', data, at + 8)
        if name == b'data':
            if form is None or form[1:3] != (2, rate) or form[5] != 16:
                raise RuntimeError(f'another sound: {form}')
            return data[at + 8:at + 8 + size]
        at += 8 + size + size % 2
    raise RuntimeError('no samples')


def _find_compiler_cmd():
    import importlib.util
    for name in ('clang', 'cc', 'gcc'):
        p = shutil.which(name)
        if p:
            return [p]
    if importlib.util.find_spec('ziglang') is not None:
        return [sys.executable, '-m', 'ziglang', 'cc']
    raise RuntimeError('No C compiler (clang/cc/gcc or pip ziglang) found to build tools/film/encode.c.')


def _prebuilt_encoder():
    sys_name = platform.system().lower()
    mach = platform.machine().lower()
    exe = '.exe' if sys_name == 'windows' else ''
    plat = ('macos-arm64' if mach in ('arm64', 'aarch64') else 'macos-x64') if sys_name == 'darwin' else ('windows-x64' if sys_name == 'windows' else 'linux-x64')
    for base in (ROOT / '3ds-tools' / plat, ROOT / 'build/3ds-tools' / plat):
        cand = base / f'sf2-film-encode{exe}'
        if cand.is_file():
            return cand
    return None


def _has_macos_clt():
    if platform.system() != 'Darwin':
        return False
    try:
        return subprocess.run(['xcode-select', '-p'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3).returncode == 0
    except Exception:
        return False


def _extract_yuv(film, yuv_path, tmp_dir):
    """Extract raw NV12 (4:2:0 semi-planar) frames: AVFoundation frames.swift on macOS (when CLT present), or ffmpeg/imageio-ffmpeg."""
    import re
    from sf2_fight_sounds_assets import find_ffmpeg
    swiftc = shutil.which('swiftc') if _has_macos_clt() else None
    if swiftc and (TOOLS / 'frames.swift').is_file():
        frames_bin = tmp_dir / 'frames'
        subprocess.run([swiftc, '-O', TOOLS / 'frames.swift', '-o', frames_bin], check=True)
        said = subprocess.run([frames_bin, film, yuv_path], check=True, capture_output=True, text=True).stdout.split()
        width, height, rate, frames, first, last = int(said[0]), int(said[1]), float(said[2]), int(said[3]), float(said[4]), float(said[5])
        seconds = (last - first) / (frames - 1)
        if abs(seconds - 1 / 25) > 1e-4 or first:
            raise RuntimeError(f'the frames are not 25 a second: {said}')
        return width, height, frames
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError('Neither macOS swiftc nor ffmpeg/imageio-ffmpeg was found. Run: pip install imageio-ffmpeg')
    probe = subprocess.run([ffmpeg, '-hide_banner', '-i', str(film)], capture_output=True, text=True, encoding='utf-8', errors='replace')
    m = re.search(r'Video:.*?,\s*(\d{2,4})x(\d{2,4})\b', probe.stderr)
    if not m:
        raise RuntimeError(f'Could not determine video resolution of {film} via ffmpeg')
    width, height = int(m.group(1)), int(m.group(2))
    # encode.c expects NV12 (interleaved CbCr plane matching macOS kCVPixelFormatType_420YpCbCr8BiPlanarFullRange)
    subprocess.run([ffmpeg, '-y', '-v', 'error', '-i', str(film), '-an', '-r', '25', '-f', 'rawvideo', '-pix_fmt', 'nv12', str(yuv_path)], check=True)
    frame_bytes = width * height * 3 // 2
    frames = yuv_path.stat().st_size // frame_bytes
    if frames <= 0:
        raise RuntimeError(f'ffmpeg extracted 0 frames from {film}')
    return width, height, frames


def make(out, film=FILM, names=NAMES):
    with tempfile.TemporaryDirectory(prefix='sf2-film-') as d:
        d = Path(d)
        encode_bin = _prebuilt_encoder()
        if encode_bin is None:
            exe = '.exe' if platform.system() == 'Windows' else ''
            encode_bin = d / f'encode{exe}'
            cc_cmd = _find_compiler_cmd()
            subprocess.run([*cc_cmd, '-O3', '-std=c11', '-Wall', '-Wextra', '-I', str(ROOT / 'engine/include'),
                            str(TOOLS / 'encode.c'), str(ROOT / 'engine/src/film.c'), '-o', str(encode_bin)], check=True)
        width, height, frames = _extract_yuv(film, d / 'film.yuv', d)
        made = subprocess.run([str(encode_bin), *map(str, (width, height, frames, WIDTH, HEIGHT, TEXTURE[0], STEP, LIMIT)), str(d / 'film.yuv'), str(out / names[1]), str(d / 'index')],
                              check=True, capture_output=True, text=True).stdout.split()
        kept, size, largest = int(made[0]), int(made[1]), int(made[2])
        decode_audio_wav(film, d / 'film.wav', rate=SOUND_RATE, channels=2)
        sound = samples((d / 'film.wav').read_bytes())
        D.write_music(out / names[2], SOUND_RATE, sound)
        info = struct.pack('<12I', WIDTH, HEIGHT, *TEXTURE, 25, STEP, kept, largest, SOUND_RATE, 2, len(sound) // 4, 0)
        D.write(out / names[0], 'FILM', VERSION, info + (d / 'index').read_bytes())
        (out / 'made.json').write_text(json.dumps(dict(frames=kept, bytes=size, largest=largest, mean_squared_error=float(made[3]), blocks_kept=int(made[4]),
                                                       blocks_flat=int(made[5]), blocks_whole=int(made[6]), sound_bytes=len(sound))) + '\n')


def ready(film=FILM, names=NAMES):
    cache = ROOT / 'build/film' / key(film, names)
    if not (cache / 'made.json').exists():
        cache.mkdir(parents=True, exist_ok=True)
        make(cache, film, names)
    return cache


def prepare(destination, story=STORY):
    target = Path(destination) / 'romfs/film'
    target.mkdir(parents=True, exist_ok=True)
    made = {}
    for name, film in (('intro', FILM), *((n, INPUT / p) for n, p in story.items())):
        names = names_of(name)
        cache = ready(film, names)
        for one in names:
            shutil.copyfile(cache / one, target / one)
        made[name] = dict(json.loads((cache / 'made.json').read_text()), files={n: hashlib.sha256((cache / n).read_bytes()).hexdigest() for n in names})
    return dict(made.pop('intro'), story=made)


def song(path, name):
    """A piece of assets/music: the MP3 itself. Decoded here only to know that it is whole and how long it is."""
    source = found(f'assets/music/{name}.mp3')
    with tempfile.TemporaryDirectory(prefix='sf2-song-') as d:
        out = Path(d) / 'song.wav'
        decode_audio_wav(source, out, rate=44100, channels=2)
        data = samples(out.read_bytes(), 44100)
    raw = source.read_bytes()
    D.write_mp3(path, 44100, len(data) // 4, raw)
    return dict(frames=len(data) // 4, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())


if __name__ == '__main__':
    print(prepare(sys.argv[1]))
