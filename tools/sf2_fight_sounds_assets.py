"""The sounds of the Actions in the pack -> one file of 16-bit mono PCM.

Names come from the Sound, RandomSound and StopSound Actions of the prepared Moves
and Triggers; samples are the data chunk of assets/sounds/NAME.wav, found as the
original loader 0x4a002184 finds it, byte for byte. The rate is always 22050 Hz: the
original sets it for the whole output and ignores the one in the file.

The music is the Music of the Battle in stages.xml (0x4a415a34 plays it looped from the
start of the fight). gong.wav is not an Action: the button that starts a fight plays it (0x4a6c4034); the
labels of a round and the results of a fight are silent in the original. The original gives the MP3 to the decoder of the device; here
afconvert of macOS decodes it to 16-bit PCM at its own rate, without resampling.
"""
import json
import os
import shutil
import subprocess
import tempfile
import wave
import xml.etree.ElementTree as ElementTree
import zlib
from pathlib import Path

from sf2_fight_hits import STAGES, WARRIOR
from sf2_recovery import INPUT, ROOT, sha256
from sf2_roots import found
from sf2_sound_mixer_oracle import wav_pcm

RATE, ALIGN = 22050, 32
START = 'gong'


def find_ffmpeg():
    """Find ffmpeg binary: SF2_FFMPEG env, PATH, or pip-installed imageio-ffmpeg."""
    p = os.environ.get('SF2_FFMPEG') or shutil.which('ffmpeg')
    if p:
        return p
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def decode_audio_wav(source, out, rate=None, channels=2):
    """Cross-platform MP3/MP4 -> 16-bit PCM WAV decoder: macOS afconvert (when available) or ffmpeg on Windows/Linux/macOS."""
    afconvert = Path('/usr/bin/afconvert')
    if afconvert.is_file():
        fmt = f'LEI16@{rate}' if rate else 'LEI16'
        cmd = [str(afconvert), '-f', 'WAVE', '-d', fmt]
        if channels and rate:
            cmd += ['-c', str(channels)]
        cmd += [str(source), str(out)]
        subprocess.run(cmd, check=True)
        return f'afconvert -f WAVE -d {fmt}'
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError('Neither macOS afconvert nor ffmpeg/imageio-ffmpeg was found. Run: pip install imageio-ffmpeg')
    cmd = [ffmpeg, '-y', '-v', 'error', '-i', str(source), '-vn', '-c:a', 'pcm_s16le']
    if channels:
        cmd += ['-ac', str(channels)]
    if rate:
        cmd += ['-ar', str(rate)]
    cmd.append(str(out))
    subprocess.run(cmd, check=True)
    return 'ffmpeg -c:a pcm_s16le'


def music(destination):
    zone, battle, _ = WARRIOR
    name = ElementTree.parse(STAGES).getroot().find(f"./Zones/Zone[@Name='{zone}']/Battle[@Name='{battle}']").get('Music')
    source = INPUT / f'assets/music/{name}.mp3'
    with tempfile.TemporaryDirectory(prefix='sf2-music-') as folder:
        out = Path(folder) / 'music.wav'
        decoder = decode_audio_wav(source, out, rate=None, channels=2)
        with wave.open(str(out)) as w:
            rate, channels, frames = w.getframerate(), w.getnchannels(), w.getnframes()
            if w.getsampwidth() != 2 or channels != 2:
                raise ValueError('the music is not 16-bit stereo')
            data = w.readframes(frames)
    (destination / 'romfs/fight/music.pcm').write_bytes(data)
    return dict(file='romfs:/fight/music.pcm', name=name, rate=rate, channels=channels, frames=frames, bytes=len(data), sha256=sha256(data),
                decoder=decoder, source=source.relative_to(ROOT).as_posix(), source_sha256=sha256(source.read_bytes()))


def prepare(destination, pack, world, more=()):
    """more: sounds that no Action of the pack names, of the menus."""
    names = sorted(set(more) | {n.decode() if isinstance(n, bytes) else n for a in pack.writer.action_ids if 'sound' in world.actions[a]
                    for n in world.actions[a]['sound']['names']} | {START})
    data, rows = bytearray(), []
    for name in names:
        path = found(f'assets/sounds/{name}.wav')
        if not path.is_file():                              # the original plays no samples for it
            rows.append(dict(name=name, offset=0, samples=0, missing=True))
            continue
        pcm, rate = wav_pcm(path)
        rows.append(dict(name=name, offset=len(data), samples=len(pcm) // 2, file_rate=rate, pcm_sha256=sha256(pcm), crc32=zlib.crc32(pcm),
                         path=path.relative_to(ROOT).as_posix(), sha256=sha256(path.read_bytes())))
        data += pcm + bytes(-len(pcm) % ALIGN)
    target = destination / 'romfs/fight/sounds.pcm'
    target.write_bytes(data)
    lines = ['// Generated losslessly from SF2 1.9.38: 16-bit mono PCM, 22050 Hz.', '#pragma once', '#include <cstdint>',
             'struct SoundSpec { const char *name; uint32_t offset, samples, crc; };',
             f'constexpr const char *kSoundFile = "romfs:/fight/sounds.pcm";',
             f'constexpr uint32_t kSoundBytes = {len(data)}u, kSoundCrc = {zlib.crc32(data)}u, kSoundRate = {RATE}u;',
             'constexpr SoundSpec kSounds[] = {']
    lines += [f'    {{{json.dumps(r["name"])}, {r["offset"]}u, {r["samples"]}u, {r.get("crc32", 0)}u}},' for r in rows]
    tune = music(destination)
    lines += ['};', f'constexpr uint32_t kSoundCount = {len(rows)}u, kStartSound = {names.index(START)}u;', f'constexpr const char *kMusicFile = {json.dumps(tune["file"])};',
              f'constexpr uint32_t kMusicRate = {tune["rate"]}u, kMusicFrames = {tune["frames"]}u;  // stereo']
    (destination / 'source/generated_sound_assets.h').write_text('\n'.join(lines) + '\n')
    return dict(file='romfs:/fight/sounds.pcm', bytes=len(data), crc32=zlib.crc32(data), sha256=sha256(bytes(data)), rate=RATE, sounds=rows, music=tune)
