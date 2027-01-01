#!/usr/bin/env python3
"""Shadow Fight 2 (1.9.38 / versionCode 1000109) 3DS Asset Extractor & Builder.

Takes the user's own Shadow Fight 2 1.9.38 APK (and optional separate .dz / OBB data),
verifies version and SHA-256 checksums, rejects any foreign, old, or corrupted input,
extracts and converts all game assets into 3DS formats without compiling C code,
and outputs:
  - SD card folder: sd_card/3ds/ShadowFight2/ShadowFight2.3dsx + sd_card/3ds/sf2/data/
  - Installable CIA: ShadowFight2.cia (with icon, 12-language SMDH, 3D CGFX banner, gong audio)

No game data is stored in this tool, the universal binary, or the repository.
"""
import argparse
import bz2
import hashlib
import json
import lzma
import os
import platform
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path

EXPECTED_PACKAGE = 'com.nekki.shadowfight'
EXPECTED_VERSION_CODE = 1000109
EXPECTED_VERSION_NAME = '1.9.38'
EXPECTED_S3E_RAW_SHA256 = '0cd914903535194a4ffb1d5a639ac81a4be833b83aa0a673961a9879debe5220'
EXPECTED_ELF_CODE_SHA256 = 'c91c3480'  # verified against exact s3e code slice below
EXPECTED_APK_DZ_SHA256 = {
    'files.dz':      'fd207051704c4faf3a69748fc92d077f5ef32b04b110d0f860489d0fc993e2ce',
    'animations.dz': '257e517a255b3251d3e37a948a82ef2392beb47ba15890ee8762ea8417eac361',
}

# Expected SHA-256 of the official 1.9.38 .dz packs (from packs-manifest.json)
# Note: Nekki's live server serves the raw ZONE_2.dz (f797ed05...); local pre-patched
# folders from unpack-marmalade.py may have 5920be9b... (2 shadowed magic XMLs hidden).
EXPECTED_PACKS_SHA256 = {
    'ZONE_2.dz':    'f797ed05b7ba6c08bb583c1a2eb2848ff1dbfd00ad1f9de661dc83d0c1bb33fb',
    'ZONE_3.dz':    'd309b7ddd9136a2d3661ed7d9756855dbc165e0cac3a0522de0f4a4bca4d0f96',
    'ZONE_4.dz':    '0d2d72a0eb97df38c4004aab40f5ff6ba249dbeeb64c37e930dd54b1c13b728d',
    'ZONE_5.dz':    '5fd2bbd6b95ef653f95458eb98fb792ccb0d2eb63d311f35e041fed733dbd58d',
    'ZONE_6.dz':    '89aa1c998964c1fbc83cb8446d706a9d5a3621e80d6bb263d9ea9f3c42f58a96',
    'ZONE_7.dz':    '4d9af353cb2421f936c43c8b2b2a5d2cec9a05d82e53fca215affe140064a97f',
    'ZONE_7_2.dz':  'c036f30d6393efe74fc1e10d08aeec268109e1c8c321fc8b86cc4697836dbfb0',
    'ZONE_7_3.dz':  'fdbf1e16f2d171317be0c32c9c302fa2d78c0244ac8eb821f510b2a509a1676c',
    'ZONE_IM.dz':   '012b60f6954ce388a62b0b5ce1615c4baad05dc4745b5e8a3ba95a815acca5d8',
    'MODELS.dz':    '1f0db88ae61f2da7fd3d66d05f768c43b7a2dc1cb8f76aa57122b76b9714c14c',
}
OPTIONAL_PACKS_SHA256 = {
    'ZONE_RAID.dz': '5de96174326ceff6c598de8dbb3c299c25b86269b3c2c9b70a37f449b21007cc',
    'CLANS.dz':     '99a53200b9ea97c8c50795612ec52cebed3095066e806c8489a0dc573e00a1cb',
}
ALT_COMPAT_PACKS_SHA256 = {
    'ZONE_2.dz':    ('5920be9bff66d4cf1459d0d61216c030e60eb38641c8d20cef7df5e9f0f53a11',),
    'ZONE_RAID.dz': ('42d3801ae4d406f0036e9c4e05e59c5c72c0b0f520dd899dbf64225c051890b5',),
}
SHADOWED_PACK_FILES = {
    'ZONE_2': (
        'assets/models/magic_fireball.xml',
        'assets/models/magic_root_stun.xml',
    ),
}


def _accepted_pack_shas(dz_name):
    all_packs = {**EXPECTED_PACKS_SHA256, **OPTIONAL_PACKS_SHA256}
    base = all_packs.get(dz_name)
    if not base:
        return ()
    return (base, *ALT_COMPAT_PACKS_SHA256.get(dz_name, ()))

# Official Nekki 1.9.38 pack URLs (from packs-manifest.json; plain HTTP supports Range resume)
OFFICIAL_PACK_URLS = {
    'ZONE_2.dz':   'http://assets.nekkimobile.ru/shadowfight/packs/zone_2_2017-01-24_10-37.dz',
    'ZONE_3.dz':   'http://assets.nekkimobile.ru/shadowfight/packs/zone_3_2015-09-11_12-33.dz',
    'ZONE_4.dz':   'http://assets.nekkimobile.ru/shadowfight/packs/zone_4_2015-09-11_12-34.dz',
    'ZONE_5.dz':   'http://assets.nekkimobile.ru/shadowfight/packs/zone_5_2015-09-11_12-35.dz',
    'ZONE_6.dz':   'http://assets.nekkimobile.ru/shadowfight/packs/zone_6_2016-03-29_17-59.dz',
    'ZONE_7.dz':   'http://assets.nekkimobile.ru/shadowfight/packs/zone_7_1_2016-09-29_12-34.dz',
    'ZONE_7_2.dz': 'http://assets.nekkimobile.ru/shadowfight/packs/zone_7_2_2015-09-11_12-40.dz',
    'ZONE_7_3.dz': 'http://assets.nekkimobile.ru/shadowfight/packs/zone_7_3_2016-09-15_12-53.dz',
    'ZONE_IM.dz':  'http://assets.nekkimobile.ru/shadowfight/packs/zone_IM_2016-09-29_12-33.dz',
    'MODELS.dz':   'http://assets.nekkimobile.ru/shadowfight/packs/models_fonts_2017-02-21_16-06.dz',
}


class ExtractorError(RuntimeError):
    """Raised when input APK/data is foreign, outdated, incomplete, or corrupted."""


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# 1. Pure-Python Android Binary XML (AXML) parser for AndroidManifest.xml
# ---------------------------------------------------------------------------
def parse_android_manifest_axml(data):
    """Parse Android binary XML (RES_XML_TYPE 0x0003) and return (package, versionCode, versionName)."""
    if len(data) < 8:
        raise ExtractorError('AndroidManifest.xml is too small or corrupted.')
    res_type, hdr_size, total_size = struct.unpack_from('<HHI', data, 0)
    if res_type != 0x0003 or total_size > len(data):
        raise ExtractorError('AndroidManifest.xml is not a valid Android binary XML file.')

    pos = hdr_size
    strings = []
    package = None
    version_code = None
    version_name = None

    while pos + 8 <= total_size:
        ctype, chdr, csize = struct.unpack_from('<HHI', data, pos)
        if csize < 8 or pos + csize > total_size:
            raise ExtractorError('AndroidManifest.xml chunk table is corrupted.')
        if ctype == 0x0001:  # RES_STRING_POOL_TYPE
            str_count, _style_count, flags, str_start, _style_start = struct.unpack_from('<5I', data, pos + 8)
            is_utf8 = bool(flags & (1 << 8))
            offsets = struct.unpack_from(f'<{str_count}I', data, pos + chdr)
            pool_base = pos + str_start
            for off in offsets:
                p = pool_base + off
                if is_utf8:
                    # UTF-16 length then UTF-8 byte length (each 1 or 2 bytes)
                    for _ in range(2):
                        b0 = data[p]
                        p += 2 if (b0 & 0x80) else 1
                    end = data.index(0, p)
                    strings.append(data[p:end].decode('utf-8', 'replace'))
                else:
                    n, = struct.unpack_from('<H', data, p)
                    p += 2
                    if n & 0x8000:
                        n2, = struct.unpack_from('<H', data, p)
                        p += 2
                        n = ((n & 0x7FFF) << 16) | n2
                    strings.append(data[p:p + n * 2].decode('utf-16le', 'replace'))
        elif ctype == 0x0102:  # RES_XML_START_ELEMENT_TYPE
            # Header: 16 bytes, Body: ns(i32), name(i32), attrStart(u16), attrSize(u16), attrCount(u16), ...
            _ns, name_idx, attr_start, attr_size, attr_count = struct.unpack_from('<iiHHH', data, pos + chdr)
            elem = strings[name_idx] if 0 <= name_idx < len(strings) else ''
            if elem == 'manifest':
                abase = pos + chdr + attr_start
                for i in range(attr_count):
                    aoff = abase + i * attr_size
                    _ans, aname, araw, _vsz, _zero, vtype, vdata = struct.unpack_from('<iiiHBBI', data, aoff)
                    attr_name = strings[aname] if 0 <= aname < len(strings) else ''
                    if attr_name == 'package':
                        package = strings[araw] if 0 <= araw < len(strings) else (strings[vdata] if vtype == 0x03 and 0 <= vdata < len(strings) else None)
                    elif attr_name == 'versionCode':
                        if vtype in (0x10, 0x11):  # TYPE_INT_DEC / HEX
                            version_code = vdata
                        elif 0 <= araw < len(strings) and strings[araw].isdigit():
                            version_code = int(strings[araw])
                    elif attr_name == 'versionName':
                        version_name = strings[araw] if 0 <= araw < len(strings) else (strings[vdata] if vtype == 0x03 and 0 <= vdata < len(strings) else None)
                break
        pos += csize

    return package, version_code, version_name


# ---------------------------------------------------------------------------
# 2. Marmalade S3E (XE3U / XE3C) -> ARM32 ELF converter (verified 0-byte diff)
# ---------------------------------------------------------------------------
def unpack_s3e_raw(s3e_bytes):
    """Decompress Marmalade S3E (LZMA-ALONE from real APK, XE3C zlib, or raw XE3U) and validate SHA-256."""
    lzma_err = None
    if s3e_bytes[:1] == b']' and len(s3e_bytes) > 13:
        # Marmalade packs ShadowFight2.s3e as LZMA1 with BOTH a known 64-bit uncompressed size
        # in the 13-byte header AND an LZMA end-of-stream marker. Newer liblzma (Python 3.12+/Windows)
        # rejects an EOS marker when FORMAT_ALONE has a finite uncompressed size (LZMAError: Corrupt input data).
        # Decoding via FORMAT_RAW with explicit LZMA1 props (or patching header size to unknown) works on all liblzma versions.
        props = s3e_bytes[0]
        pb = props // 45
        rem = props % 45
        lp = rem // 9
        lc = rem % 9
        dict_sz, uncomp_sz = struct.unpack_from('<IQ', s3e_bytes, 1)
        attempts = [
            lambda: lzma.LZMADecompressor(
                format=lzma.FORMAT_RAW,
                filters=[{'id': lzma.FILTER_LZMA1, 'lc': lc, 'lp': lp, 'pb': pb, 'dict_size': dict_sz}],
            ).decompress(s3e_bytes[13:]),
            lambda: lzma.decompress(s3e_bytes[:5] + b'\xff' * 8 + s3e_bytes[13:], format=lzma.FORMAT_ALONE),
            lambda: lzma.decompress(s3e_bytes, format=lzma.FORMAT_ALONE),
        ]
        for fn in attempts:
            try:
                raw = fn()
                if raw[:4] == b'XE3U':
                    s3e_bytes = raw
                    break
            except Exception as e:
                lzma_err = e
    if s3e_bytes[:4] == b'XE3C':
        # Marmalade compressed S3E: 4-byte magic + 4-byte uncompressed size (or header) + zlib stream
        for start in (8, 12, 16, 4):
            try:
                raw = zlib.decompress(s3e_bytes[start:])
                if raw[:4] == b'XE3U':
                    s3e_bytes = raw
                    break
            except Exception:
                continue
    if s3e_bytes[:4] != b'XE3U':
        detail = f' (LZMA decode error: {lzma_err})' if lzma_err else ''
        raise ExtractorError(f'ShadowFight2.s3e has unexpected header {s3e_bytes[:4]!r} (expected LZMA/XE3U/XE3C){detail}.')
    digest = hashlib.sha256(s3e_bytes).hexdigest()
    if digest != EXPECTED_S3E_RAW_SHA256:
        raise ExtractorError(
            f'ShadowFight2.s3e checksum mismatch!\n'
            f'  Got:      {digest}\n'
            f'  Expected: {EXPECTED_S3E_RAW_SHA256} (Shadow Fight 2 1.9.38 / versionCode 1000109)'
        )
    return s3e_bytes


def convert_s3e_to_elf(s3e_raw, out_elf):
    """Wrap verified Marmalade XE3U code/data image into a loadable ARM32 ELF for the data preparation tools."""
    # Exact fields from XE3U header (verified byte-exact against ShadowFight2.elf PT_LOAD):
    # magic(4s), version(I), flags(H), arch(H), fixup_off(I), fixup_size(I),
    # code_off(I), code_file(I), code_mem(I), sig_off(I), sig_size(I), entry(I),
    # config_off(I), config_size(I), base(I)
    (_magic, _ver, _flags, _arch, _foff, _fsz, code_off, code_file, code_mem,
     _soff, _ssz, entry, _coff, _csz, base) = struct.unpack_from('<4sIHH11I', s3e_raw, 0)
    code = s3e_raw[code_off:code_off + code_file]
    if len(code) != code_file:
        raise ExtractorError('ShadowFight2.s3e is truncated.')

    # Minimal valid ARM32 ET_EXEC ELF with 1 PT_LOAD segment at offset 0x1000, vaddr=base (0x4a000000)
    ehdr = struct.pack(
        '<16sHHIIIIIHHHHHH',
        b'\x7fELF\x01\x01\x01' + bytes(9),
        2,              # ET_EXEC
        40,             # EM_ARM
        1,              # EV_CURRENT
        base + entry,   # e_entry
        52,             # e_phoff
        0,              # e_shoff
        0x05000200,     # e_flags (ARM EABI5)
        52,             # e_ehsize
        32,             # e_phentsize
        1,              # e_phnum
        40,             # e_shentsize
        0,              # e_shnum
        0,              # e_shstrndx
    )
    phdr = struct.pack(
        '<8I',
        1,              # PT_LOAD
        0x1000,         # p_offset
        base,           # p_vaddr
        base,           # p_paddr
        code_file,      # p_filesz
        code_mem,       # p_memsz
        7,              # PF_R | PF_W | PF_X
        0x1000,         # p_align
    )
    pad = bytes(0x1000 - len(ehdr) - len(phdr))
    Path(out_elf).parent.mkdir(parents=True, exist_ok=True)
    Path(out_elf).write_bytes(ehdr + phdr + pad + code)
    return Path(out_elf)


# ---------------------------------------------------------------------------
# 3. Pure-Python Marmalade Derbh (DTRZ / .dz) unpacker
# ---------------------------------------------------------------------------
def _platform_subdir():
    sys_name = platform.system().lower()
    mach = platform.machine().lower()
    if sys_name == 'darwin':
        return 'macos-arm64' if mach in ('arm64', 'aarch64') else 'macos-x64'
    if sys_name == 'windows':
        return 'windows-x64'
    return 'linux-x64'


def locate_dzip_cli(root=None):
    """Find standalone dzip-cli for the current OS (needed only for Marmalade native DZ flag 0x004 in APK files.dz)."""
    sys_name = platform.system().lower()
    exe = '.exe' if sys_name == 'windows' else ''
    plat = _platform_subdir()
    here = Path(__file__).resolve().parent
    bases = [here / '3ds-tools' / plat, here / '3ds-tools', here / 'tools/3ds-tools' / plat, here / 'tools/3ds-tools']
    if root is not None:
        bases += [Path(root) / 'build/3ds-tools' / plat, Path(root) / 'build/3ds-tools']
    for base in bases:
        cand = base / f'dzip-cli{exe}'
        if cand.exists():
            return cand
    found = shutil.which(f'dzip-cli{exe}')
    return Path(found) if found else None


def unpack_dz(dz_path, out_dir, dzip_cli=None):
    """Unpack a Marmalade Derbh (.dz) archive into out_dir (bit-exact)."""
    dz = Path(dz_path).read_bytes()
    if len(dz) < 9 or dz[:4] != b'DTRZ':
        raise ExtractorError(f'{Path(dz_path).name} is not a valid Marmalade DTRZ (.dz) archive.')
    _magic, n_files, n_dirs, _ver = struct.unpack_from('<4sHHB', dz, 0)
    pos = 9
    files = []
    for _ in range(n_files):
        end = dz.index(0, pos)
        files.append(dz[pos:end].decode('utf-8'))
        pos = end + 1
    dirs = ['']
    for _ in range(n_dirs - 1):
        end = dz.index(0, pos)
        dirs.append(dz[pos:end].decode('utf-8'))
        pos = end + 1
    f_entries = []
    for _ in range(n_files):
        d_idx, = struct.unpack_from('<H', dz, pos)
        pos += 2
        chunks = []
        while True:
            c_idx, = struct.unpack_from('<H', dz, pos)
            pos += 2
            if c_idx == 0xFFFF:
                break
            chunks.append(c_idx)
        f_entries.append((d_idx, chunks))
    n_arch, n_chunks = struct.unpack_from('<HH', dz, pos)
    pos += 4
    for _ in range(n_arch - 1):
        end = dz.index(0, pos)
        pos = end + 1
    chunks_info = [struct.unpack_from('<IIII', dz, pos + i * 16) for i in range(n_chunks)]
    # Flag 0x004 is Marmalade native adaptive DZ codec (used by files.dz inside the APK)
    if any(c[3] & 0x004 for c in chunks_info):
        tool = dzip_cli or locate_dzip_cli()
        if not tool:
            raise ExtractorError(f'{Path(dz_path).name} uses native DZ compression (0x04), which requires dzip-cli in 3ds-tools/.')
        out_root = Path(out_dir)
        out_root.mkdir(parents=True, exist_ok=True)
        r = subprocess.run([str(tool), 'extract', str(dz_path), '-o', str(out_root)], capture_output=True, text=True)
        if r.returncode != 0:
            raise ExtractorError(f'dzip-cli failed on {Path(dz_path).name}: {r.stderr.strip() or r.stdout.strip()}')
        return n_files
    offs = sorted({c[0] for c in chunks_info} | {len(dz)})
    next_off = {offs[i]: offs[i + 1] for i in range(len(offs) - 1)}

    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    for idx, (d_idx, c_list) in enumerate(f_entries):
        d = dirs[d_idx].replace('\\', '/').strip('/')
        rel = f'{d}/{files[idx]}' if d else files[idx]
        # Skip editor backup artifacts (e.g. .xm~) if any
        if rel.endswith('~'):
            continue
        buf = bytearray()
        for ci in c_list:
            off, _csz, usz, flags = chunks_info[ci]
            raw = dz[off:next_off[off]]
            if flags & 0x008:  # GZIP
                dec = zlib.decompressobj(16 + zlib.MAX_WBITS)
                data = dec.decompress(raw) + dec.flush()
            elif flags & 0x100:  # STORE
                data = dz[off:off + usz]
            elif flags & 0x002:  # ZLIB
                data = zlib.decompress(raw)
            elif flags & 0x001:  # BZIP2
                data = bz2.decompress(raw)
            elif flags & 0x200:  # ZERO
                data = bytes(usz)
            else:
                raise ExtractorError(f'{Path(dz_path).name}: unsupported chunk flags 0x{flags:x}')
            if len(data) != usz:
                raise ExtractorError(f'{Path(dz_path).name}: corrupted entry {rel} ({len(data)} != {usz})')
            buf += data
        dst = out_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(buf)
    return n_files


# ---------------------------------------------------------------------------
# 4. Patch SMDH inside universal data-free .3dsx without compiling anything
# ---------------------------------------------------------------------------
def patch_3dsx_smdh(base_3dsx, smdh_path, out_3dsx):
    """Replace the 0x36c0-byte SMDH icon/title block inside a universal data-free .3dsx."""
    raw = bytearray(Path(base_3dsx).read_bytes())
    smdh = Path(smdh_path).read_bytes()
    if raw[:4] != b'3DSX' or len(raw) < 44:
        raise ExtractorError('Universal base .3dsx is invalid.')
    smdh_off, smdh_sz, romfs_off = struct.unpack_from('<3I', raw, 32)
    if romfs_off != 0 or smdh_off == 0 or smdh_sz != len(smdh) or smdh_off + smdh_sz != len(raw):
        raise ExtractorError(f'Unexpected .3dsx layout (smdh_off={smdh_off}, smdh_sz={smdh_sz}, romfs_off={romfs_off}).')
    raw[smdh_off:smdh_off + smdh_sz] = smdh
    Path(out_3dsx).parent.mkdir(parents=True, exist_ok=True)
    Path(out_3dsx).write_bytes(raw)
    return Path(out_3dsx)


# ---------------------------------------------------------------------------
# 5. Main extraction & verification pipeline
# ---------------------------------------------------------------------------
def locate_project_root():
    """Find tools/ and universal binary whether run from repository or packaged release folder."""
    here = Path(__file__).resolve().parent
    for cand in (here, here.parent):
        if (cand / 'tools/prepare-fighter-preview.py').exists():
            return cand
    raise ExtractorError('Cannot locate tools/prepare-fighter-preview.py next to extractor.')


def locate_3ds_tools(root):
    """Find makerom, bannertool, and bannertool data.h for the current OS (macOS / Windows / Linux)."""
    sys_name = platform.system().lower()
    exe = '.exe' if sys_name == 'windows' else ''
    plat = _platform_subdir()
    here = Path(__file__).resolve().parent
    for base in (here / '3ds-tools', root / 'build/3ds-tools', here / 'tools/3ds-tools'):
        hdr = base / 'src/bannertool-1.2.3/source/3ds/data.h'
        if not hdr.exists():
            hdr = base / 'banner_cgfx_header.h'
        for bin_dir in (base / plat, base):
            makerom = bin_dir / f'makerom{exe}'
            bannertool = bin_dir / f'bannertool{exe}'
            if makerom.exists() and bannertool.exists() and hdr.exists():
                return makerom, bannertool, hdr
    return None, None, None


def locate_universal_binaries(root):
    """Find the single precompiled data-free ELF and .3dsx (no game data inside)."""
    here = Path(__file__).resolve().parent
    candidates = [
        (here / 'bin/ShadowFight2-universal.elf', here / 'bin/ShadowFight2-universal.3dsx'),
        (root / 'build/releases/release-1.0/public-no-data/ShadowFight2-universal.elf', root / 'build/releases/release-1.0/public-no-data/ShadowFight2-universal.3dsx'),
        (root / 'build/fighter-preview/sf2-fighter-preview.elf', root / 'build/recovery/v1_public/ShadowFight2-universal.3dsx'),
        (root / 'build/releases/universal/ShadowFight2.elf', root / 'build/releases/universal/ShadowFight2.3dsx'),
        (root / 'build/recovery/datafree_test/sf2-fighter-preview.elf', root / 'build/recovery/datafree_test/sf2-fighter-preview.3dsx'),
    ]
    for elf, dsx in candidates:
        if elf.exists() and dsx.exists():
            return elf, dsx
    return None, None


def _resolve_pack_target_name(filename, file_sha256=None):
    """Map an input .dz filename (exact, case-insensitive, or SHA-256 match) to its canonical pack name."""
    all_packs = {**EXPECTED_PACKS_SHA256, **OPTIONAL_PACKS_SHA256}
    if filename in all_packs:
        return filename
    lower_map = {k.lower(): k for k in all_packs}
    canon = lower_map.get(filename.lower())
    if canon:
        return canon
    if file_sha256:
        for k in all_packs:
            if file_sha256 in _accepted_pack_shas(k):
                return k
    return None


def _parse_packs_xml_urls(xml_bytes):
    """Extract {canonical_dz_name: url} entries from a Shadow Fight 2 packs.xml file."""
    urls = {}
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return urls
    for elem in root.iter():
        tag = elem.tag.split('}')[-1].lower()
        if tag not in ('pack', 'item'):
            continue
        name = (elem.attrib.get('Name') or elem.attrib.get('name') or '').strip()
        url = (elem.attrib.get('Url') or elem.attrib.get('URL') or elem.attrib.get('url') or '').strip()
        if not name or not url or not url.lower().startswith(('http://', 'https://')):
            continue
        dz_name = name if name.lower().endswith('.dz') else f'{name}.dz'
        canon = _resolve_pack_target_name(dz_name)
        if canon:
            urls[canon] = url
    return urls


def _candidate_pack_urls(dz_name, xml_urls=None, mirror_url=None):
    """Build ordered list of download URLs for a required pack (user packs.xml -> user mirror -> official Nekki)."""
    out = []
    if xml_urls and dz_name in xml_urls:
        out.append(xml_urls[dz_name])
    official = OFFICIAL_PACK_URLS.get(dz_name)
    if mirror_url:
        base = mirror_url.rstrip('/')
        if official:
            orig_fname = urllib.parse.urlparse(official).path.rsplit('/', 1)[-1]
            out.append(f'{base}/{orig_fname}')
        out.append(f'{base}/{dz_name}')
        out.append(f'{base}/{dz_name.lower()}')
    if official:
        out.append(official)
    seen = set()
    return [u for u in out if not (u in seen or seen.add(u))]


def _download_pack_verified(dz_name, urls, expected_sha, cache_dir, log, retries=3):
    """Download a .dz pack with HTTP Range resume and strict SHA-256 verification."""
    import time as _time

    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    dst = cache / dz_name
    if dst.exists():
        if sha256_file(dst) == expected_sha:
            log(f'  Using cached {dz_name} (SHA-256 verified).')
            return dst
        dst.unlink(missing_ok=True)

    part = cache / f'{dz_name}.part'
    last_err = None
    for url in urls:
        for attempt in range(1, retries + 1):
            existing = part.stat().st_size if part.exists() else 0
            headers = {'User-Agent': 'SF2-3DS-Extractor/1.0'}
            if existing > 0:
                headers['Range'] = f'bytes={existing}-'
            try:
                log(f'  Downloading {dz_name} from {url}' + (f' (resume from {existing // (1024 * 1024)} MB)' if existing > 0 else '') + (f' [attempt {attempt}/{retries}]' if attempt > 1 else '') + '...')
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=30) as resp:
                    status = getattr(resp, 'status', 200)
                    if status == 206 and existing > 0:
                        mode = 'ab'
                        downloaded = existing
                        cr = resp.headers.get('Content-Range', '')
                        total = int(cr.rsplit('/', 1)[1]) if '/' in cr and cr.rsplit('/', 1)[1].isdigit() else 0
                    else:
                        mode = 'wb'
                        downloaded = 0
                        cl = resp.headers.get('Content-Length', '')
                        total = int(cl) if cl.isdigit() else 0
                    last_pct = -10
                    with open(part, mode) as f:
                        while True:
                            chunk = resp.read(256 * 1024)
                            if not chunk:
                                break
                            f.write(chunk)
                            downloaded += len(chunk)
                            if total > 0:
                                pct = int(downloaded * 100 / total)
                                if pct >= last_pct + 20 or pct == 100:
                                    last_pct = pct
                                    log(f'    {dz_name}: {pct}% ({downloaded / (1024 * 1024):.1f}/{total / (1024 * 1024):.1f} MB)')
                actual_sha = sha256_file(part)
                if actual_sha != expected_sha:
                    part.unlink(missing_ok=True)
                    raise ExtractorError(
                        f'Downloaded {dz_name} from {url} failed SHA-256 verification!\n'
                        f'  Got:      {actual_sha}\n'
                        f'  Expected: {expected_sha}'
                    )
                os.replace(part, dst)
                log(f'  Downloaded & verified {dz_name} (SHA-256 OK).')
                return dst
            except ExtractorError:
                raise
            except (urllib.error.URLError, urllib.error.HTTPError, OSError, TimeoutError) as e:
                last_err = e
                if isinstance(e, urllib.error.HTTPError) and e.code == 416 and part.exists():
                    # Range not satisfiable: check if already complete or restart fresh
                    if sha256_file(part) == expected_sha:
                        os.replace(part, dst)
                        return dst
                    part.unlink(missing_ok=True)
                elif isinstance(e, urllib.error.HTTPError) and e.code in (403, 404, 410):
                    break  # Don't hammer missing URLs; move to next candidate
                if attempt < retries:
                    _time.sleep(1.5 * attempt)
    raise ExtractorError(
        f'Could not download required pack {dz_name}.\n'
        f'  Last error: {last_err}\n'
        f'  Provide the .dz files locally in the Packs folder or retry when servers are reachable.'
    )


def verify_and_stage_input(source_path, extra_packs_path, stage_dir, log,
                           download_missing=True, mirror_url=None, packs_xml_path=None, cache_dir=None):
    """Validate APK/XAPK/unpacked folder (version + checksums) and stage into stage_dir."""
    source = Path(source_path).resolve()
    stage = Path(stage_dir)
    stage.mkdir(parents=True, exist_ok=True)

    if not source.exists():
        raise ExtractorError(f'Input path does not exist: {source}')

    # Mode A: Android APK / XAPK (ZIP archive)
    if source.is_file():
        log(f'Checking APK archive: {source.name}')
        try:
            zf = zipfile.ZipFile(source, 'r')
        except zipfile.BadZipFile:
            raise ExtractorError(f'{source.name} is not a valid APK (corrupted or non-ZIP file).')
        with zf:
            # Handle XAPK wrapping base APK + OBB
            names = set(zf.namelist())
            inner_apk = None
            if 'AndroidManifest.xml' not in names:
                apks = [n for n in names if n.endswith('.apk') and 'obb' not in n.lower()]
                if not apks:
                    raise ExtractorError(f'{source.name} does not contain AndroidManifest.xml (not an Android APK).')
                inner_apk = stage / '_inner.apk'
                inner_apk.write_bytes(zf.read(apks[0]))
                # Also extract any .obb or .dz inside XAPK
                for n in names:
                    if n.lower().endswith(('.obb', '.dz')):
                        out_p = stage / '_extra' / Path(n).name
                        out_p.parent.mkdir(parents=True, exist_ok=True)
                        out_p.write_bytes(zf.read(n))
                if (stage / '_extra').exists() and not extra_packs_path:
                    extra_packs_path = stage / '_extra'
                zf_apk = zipfile.ZipFile(inner_apk, 'r')
            else:
                zf_apk = zf

            try:
                bad = zf_apk.testzip()
                if bad is not None:
                    raise ExtractorError(f'Corrupted entry inside APK: {bad}')
                manifest_raw = zf_apk.read('AndroidManifest.xml')
                pkg, vcode, vname = parse_android_manifest_axml(manifest_raw)
                log(f'APK manifest: package={pkg}, versionCode={vcode}, versionName={vname}')
                if pkg != EXPECTED_PACKAGE:
                    raise ExtractorError(f'Foreign APK rejected: package is "{pkg}", expected "{EXPECTED_PACKAGE}".')
                if vcode != EXPECTED_VERSION_CODE or vname != EXPECTED_VERSION_NAME:
                    raise ExtractorError(
                        f'Unsupported Shadow Fight 2 version rejected!\n'
                        f'  Found:    {vname} (versionCode {vcode})\n'
                        f'  Required: {EXPECTED_VERSION_NAME} (versionCode {EXPECTED_VERSION_CODE})'
                    )
                apk_names = set(zf_apk.namelist())
                # Extract ShadowFight2.s3e from the APK itself
                s3e_candidates = [n for n in apk_names if n.endswith('ShadowFight2.s3e') or n.endswith('ShadowFight2.s3e.raw')]
                if not s3e_candidates:
                    raise ExtractorError('APK is missing ShadowFight2.s3e (invalid or stripped APK).')
                s3e_raw = unpack_s3e_raw(zf_apk.read(s3e_candidates[0]))
                (stage / 'ShadowFight2.s3e.raw').write_bytes(s3e_raw)
                convert_s3e_to_elf(s3e_raw, stage / 'ShadowFight2.elf')
                log('Verified ShadowFight2.s3e SHA-256 and converted to ARM32 ELF.')

                # Extract assets/ and any embedded .dz packs from APK
                for n in apk_names:
                    if n.endswith('/'):
                        continue
                    if n.startswith('assets/assets/'):
                        rel = n[len('assets/'):]
                        dst = stage / rel
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        dst.write_bytes(zf_apk.read(n))
                    elif n == 'assets/settings.xml':
                        (stage / 'settings.xml').write_bytes(zf_apk.read(n))
                    elif n.startswith('assets/') and n.lower().endswith('.dz'):
                        dst = stage / Path(n).name
                        dst.write_bytes(zf_apk.read(n))
            finally:
                if inner_apk is not None:
                    zf_apk.close()
                    inner_apk.unlink(missing_ok=True)

        # Pull separate OBB / folder of .dz packs if provided
        if extra_packs_path:
            ep = Path(extra_packs_path).resolve()
            if ep.is_file() and zipfile.is_zipfile(ep):
                with zipfile.ZipFile(ep, 'r') as oz:
                    for n in oz.namelist():
                        if n.lower().endswith('.dz'):
                            raw_dz = oz.read(n)
                            base_name = Path(n).name
                            canon = _resolve_pack_target_name(base_name, hashlib.sha256(raw_dz).hexdigest())
                            dst_name = canon or base_name
                            if not (stage / dst_name).exists():
                                (stage / dst_name).write_bytes(raw_dz)
            elif ep.is_dir():
                for dz in sorted(ep.rglob('*.dz'), key=lambda p: (len(p.relative_to(ep).parts), p.name)):
                    canon = _resolve_pack_target_name(dz.name)
                    if canon is None:
                        canon = _resolve_pack_target_name(dz.name, sha256_file(dz))
                    if canon and not (stage / canon).exists():
                        shutil.copyfile(dz, stage / canon)

        # Verify & unpack files.dz / animations.dz embedded inside APK assets
        dzip_cli = locate_dzip_cli(locate_project_root())
        for base_dz, expected_sha in EXPECTED_APK_DZ_SHA256.items():
            p = stage / 'assets' / base_dz
            if not p.exists():
                p = stage / base_dz
            if not p.exists():
                raise ExtractorError(f'APK is missing required archive assets/assets/{base_dz}.')
            actual_sha = sha256_file(p)
            if actual_sha != expected_sha:
                raise ExtractorError(
                    f'Corrupted or wrong-version {base_dz} inside APK!\n'
                    f'  Got:      {actual_sha}\n'
                    f'  Expected: {expected_sha}'
                )
            log(f'  Unpacking APK {base_dz} (SHA-256 verified)...')
            unpack_dz(p, stage / 'unpacked' / p.stem, dzip_cli=dzip_cli)

    # Mode B: Unpacked 1.9.38 data folder (verified with the same strict checksums)
    elif source.is_dir():
        log(f'Checking unpacked 1.9.38 directory: {source}')
        s3e_p = source / 'ShadowFight2.s3e.raw'
        if not s3e_p.exists():
            s3e_p = source / 'ShadowFight2.s3e'
        if not s3e_p.exists():
            raise ExtractorError('Directory is missing ShadowFight2.s3e / ShadowFight2.s3e.raw (not SF2 1.9.38).')
        s3e_raw = unpack_s3e_raw(s3e_p.read_bytes())
        (stage / 'ShadowFight2.s3e.raw').write_bytes(s3e_raw)
        convert_s3e_to_elf(s3e_raw, stage / 'ShadowFight2.elf')
        log('Verified ShadowFight2.s3e SHA-256 and built ARM32 ELF from S3E.')

        # Copy / symlink base assets and unpacked files (never modifying source!)
        def _link_or_copy(src_p, dst_p):
            try:
                os.symlink(src_p, dst_p)
            except OSError:
                if src_p.is_dir():
                    shutil.copytree(src_p, dst_p)
                else:
                    shutil.copyfile(src_p, dst_p)

        for sub in ('assets',):
            src_sub = source / sub
            if not src_sub.exists():
                raise ExtractorError(f'Directory is missing {sub}/')
            _link_or_copy(src_sub, stage / sub)
        for base_unpacked in ('files', 'animations'):
            src_u = source / 'unpacked' / base_unpacked
            if src_u.exists():
                (stage / 'unpacked').mkdir(exist_ok=True)
                _link_or_copy(src_u, stage / 'unpacked' / base_unpacked)
        # Copy or check .dz packs
        for dz_name in (*EXPECTED_PACKS_SHA256, *OPTIONAL_PACKS_SHA256):
            cand = source / dz_name
            if not cand.exists() and extra_packs_path:
                cand = Path(extra_packs_path) / dz_name
            if cand.exists():
                os.symlink(cand.resolve(), stage / dz_name)
    else:
        raise ExtractorError(f'Unsupported input: {source}')

    xml_urls = {}
    if packs_xml_path:
        xp = Path(packs_xml_path)
        if not xp.exists():
            raise ExtractorError(f'packs.xml path does not exist: {xp}')
        xml_urls.update(_parse_packs_xml_urls(xp.read_bytes()))
        log(f'Loaded {len(xml_urls)} pack URL(s) from {xp.name}.')

    # Strictly verify SHA-256 of every required .dz pack and unpack them into stage/unpacked/<NAME>
    apk_packs_xml = stage / 'assets/packs.xml'
    if not apk_packs_xml.exists():
        apk_packs_xml = stage / 'packs.xml'
    if apk_packs_xml.exists():
        found = _parse_packs_xml_urls(apk_packs_xml.read_bytes())
        for k, v in found.items():
            xml_urls.setdefault(k, v)
        if found:
            log(f'Found {len(found)} pack URL(s) in APK packs.xml.')

    default_cache = Path(cache_dir) if cache_dir else (Path.home() / '.sf2_3ds_packs_cache')
    for dz_name, expected_sha in EXPECTED_PACKS_SHA256.items():
        accepted = _accepted_pack_shas(dz_name)
        dz_path = stage / dz_name
        if not dz_path.exists():
            cached = default_cache / dz_name
            if cached.exists() and sha256_file(cached) in accepted:
                log(f'  Using cached {dz_name} from {default_cache} (SHA-256 verified).')
                shutil.copyfile(cached, dz_path)
            elif download_missing:
                urls = _candidate_pack_urls(dz_name, xml_urls=xml_urls, mirror_url=mirror_url)
                downloaded_p = _download_pack_verified(dz_name, urls, expected_sha, default_cache, log)
                shutil.copyfile(downloaded_p, dz_path)
            else:
                raise ExtractorError(
                    f'Missing required data pack {dz_name}.\n'
                    f'If your APK stores zone packs in a separate OBB/folder, select it in the Packs field (or enable auto-download).'
                )
        actual_sha = sha256_file(dz_path)
        if actual_sha not in accepted:
            raise ExtractorError(
                f'Corrupted or wrong-version pack {dz_name}!\n'
                f'  Got:      {actual_sha}\n'
                f'  Expected: {expected_sha}'
            )
        pack_out = stage / 'unpacked' / dz_path.stem
        if not pack_out.exists():
            log(f'  Unpacking {dz_name}...')
            unpack_dz(dz_path, pack_out)
            for shadowed_rel in SHADOWED_PACK_FILES.get(dz_path.stem, ()):
                sp = pack_out / shadowed_rel
                if sp.exists():
                    sp.unlink()

    for dz_name, expected_sha in OPTIONAL_PACKS_SHA256.items():
        dz_path = stage / dz_name
        if dz_path.exists():
            actual_sha = sha256_file(dz_path)
            if actual_sha not in _accepted_pack_shas(dz_name):
                raise ExtractorError(f'Corrupted optional pack {dz_name}: SHA-256 mismatch.')
            pack_out = stage / 'unpacked' / dz_path.stem
            if not pack_out.exists():
                log(f'  Unpacking {dz_name}...')
                unpack_dz(dz_path, pack_out)

    if not (stage / 'unpacked/files/assets/stages.xml').exists():
        raise ExtractorError('Missing unpacked/files/assets/stages.xml (incomplete 1.9.38 data).')
    if not (stage / 'unpacked/animations/assets/animations/binary').exists():
        raise ExtractorError('Missing unpacked/animations/assets/animations/binary (incomplete 1.9.38 data).')
    return stage


def _run_stream(cmd, cwd, env, log, label):
    """Run a child command and stream key progress lines to log()."""
    proc = subprocess.Popen(
        cmd, cwd=cwd, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding='utf-8', errors='replace', bufsize=1,
    )
    tail = []
    for line in proc.stdout:
        s = line.rstrip()
        if s:
            tail.append(s)
            if len(tail) > 20:
                tail.pop(0)
            log(f'  [{label}] {s}')
    rc = proc.wait()
    if rc != 0:
        raise ExtractorError(f'{label} failed (exit {rc}):\n' + '\n'.join(tail[-8:]))


def ensure_dependencies(log):
    """Auto-install required Python packages (and standalone ffmpeg/ziglang on Windows/Linux if missing)."""
    import importlib.util

    missing = []
    for mod, pkg in (('PIL', 'Pillow'), ('unicorn', 'unicorn'), ('elftools', 'pyelftools')):
        if importlib.util.find_spec(mod) is None:
            missing.append(pkg)

    has_afconvert = Path('/usr/bin/afconvert').is_file()
    has_ffmpeg = bool(os.environ.get('SF2_FFMPEG') or shutil.which('ffmpeg'))
    if not has_afconvert and not has_ffmpeg and importlib.util.find_spec('imageio_ffmpeg') is None:
        missing.append('imageio-ffmpeg')

    plat = _platform_subdir()
    exe = '.exe' if platform.system() == 'Windows' else ''
    ext = '.dll' if platform.system() == 'Windows' else '.dylib' if platform.system() == 'Darwin' else '.so'
    here = Path(__file__).resolve().parent
    has_prebuilt = any(
        (b / f'sf2-film-encode{exe}').is_file() and (b / f'sf2_etc1{ext}').is_file()
        for b in (here / '3ds-tools' / plat, here.parent / 'build/3ds-tools' / plat)
    )
    has_cc = has_prebuilt or any(shutil.which(c) for c in ('clang', 'cc', 'gcc'))
    if not has_cc and importlib.util.find_spec('ziglang') is None:
        missing.append('ziglang')

    if not missing:
        return

    log(f'Auto-installing missing components via pip: {", ".join(missing)} (one-time setup)...', 3)
    cmd = [sys.executable, '-m', 'pip', 'install', '--disable-pip-version-check', *missing]
    env = dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8')
    try:
        _run_stream(cmd, Path(__file__).resolve().parent, env, log, 'pip')
    except ExtractorError:
        # Retry with --user in case system site-packages is read-only
        log('Retrying pip install with --user...', 4)
        _run_stream([*cmd[:4], '--user', *cmd[4:]], Path(__file__).resolve().parent, env, log, 'pip')
    importlib.invalidate_caches()
    log('Components installed successfully!', 4)


def run_extraction(source_path, out_dir, extra_packs=None, build_sd=True, build_cia=True,
                   cia_embed_data=None, prebuilt_romfs=None, act_cache=None, act1_fights=None, pack_fights=None,
                   jobs=None, download_missing=True, mirror_url=None, packs_xml_path=None, cache_dir=None, progress_cb=None):
    """Run full extraction pipeline. Returns a dict with output paths and SHA-256 digests."""
    if not build_sd and not build_cia:
        raise ExtractorError('Nothing selected to build: enable SD card folder (.3dsx) and/or .cia.')
    # Never throw away 276 MB of prepared data: if building only .cia without sd_card/,
    # embed RomFS directly inside ShadowFight2.cia so it is 100% standalone!
    embed_romfs = bool(build_cia and (not build_sd if cia_embed_data is None else (cia_embed_data or not build_sd)))
    def log(msg, pct=None):
        if progress_cb:
            progress_cb(msg, pct)
        else:
            prefix = f'[{pct:3d}%] ' if pct is not None else ''
            print(f'{prefix}{msg}', flush=True)

    root = locate_project_root()
    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    elf_bin, dsx_bin = locate_universal_binaries(root)
    makerom, bannertool, cgfx_hdr = locate_3ds_tools(root)
    n_jobs = int(jobs) if jobs else max(1, min(8, (os.cpu_count() or 4) - 1))

    # Keep temporary work folder inside root/build so relative_to(ROOT) works cleanly everywhere
    work_base = root / 'build' / 'extractor-work'
    work_base.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix='run-', dir=work_base))

    try:
        ensure_dependencies(log)
        log(f'Step 1/7: Validating APK / 1.9.38 data and checksums (CPU workers: {n_jobs})...', 5)
        packs_cache = Path(cache_dir) if cache_dir else (out / 'sf2_packs_cache')
        stage = verify_and_stage_input(
            source_path, extra_packs, work / 'input_1938', log,
            download_missing=download_missing, mirror_url=mirror_url,
            packs_xml_path=packs_xml_path, cache_dir=packs_cache,
        )

        prep = work / 'prepared'
        prep.mkdir(parents=True, exist_ok=True)
        env = dict(
            os.environ,
            SF2_INPUT_DIR=str(stage),
            SF2_JOBS=str(n_jobs),
            PYTHONDONTWRITEBYTECODE='1',
            PYTHONUTF8='1',
            PYTHONIOENCODING='utf-8',
        )

        if prebuilt_romfs:
            shutil.copytree(prebuilt_romfs, prep / 'romfs')
            log('Step 2-6/7: Using provided romfs stage.', 78)
        else:
            if act_cache:
                log('Step 2-3/7: Using cached act stage (--act)...', 45)
                _run_stream([sys.executable, str(root / 'tools/prepare-fighter-preview.py'), '--act', str(act_cache), str(prep)],
                            root, env, log, 'prepare')
            else:
                act_stage = work / 'act_stage'
                act_stage.mkdir(parents=True, exist_ok=True)
                log('Step 2/7: Preparing Act 1 fights, models and move pack...', 15)
                act1_cmd = [sys.executable, str(root / 'tools/sf2_act_files.py'), str(act_stage)]
                if act1_fights:
                    act1_cmd += list(act1_fights)
                _run_stream(act1_cmd, root, env, log, 'act1')
                log('Step 3/7: Preparing Acts 2-7 fights, tactics and effects...', 35)
                packs_cmd = [sys.executable, str(root / 'tools/sf2_packs.py'), str(act_stage)]
                if pack_fights:
                    packs_cmd += list(pack_fights)
                _run_stream(packs_cmd, root, env, log, 'acts2-7')
                log('Step 4/7: Preparing menus, 12 languages, films, audio and game/assets.sf2...', 55)
                _run_stream([sys.executable, str(root / 'tools/prepare-fighter-preview.py'), '--act', str(act_stage), str(prep)],
                            root, env, log, 'prepare')
            log('Step 5/7: Converting arena textures to 3DS GPU formats (ETC1/RGB8/A8)...', 68)
            _run_stream([sys.executable, str(root / 'tools/sf2_scene_formats.py'), str(prep)],
                        root, env, log, 'scenes')
            log('Step 6/7: Deduplicating and compressing data files (SF2Z LZMA2)...', 78)
            _run_stream([sys.executable, str(root / 'tools/sf2_packed_files.py'), str(prep)],
                        root, env, log, 'pack')

        results = {'outputs': {}, 'host_os': f'{platform.system()} {platform.machine()}'}
        romfs_dir = prep / 'romfs'

        # Compute deterministic tree digest of all prepared data files
        tree_h = hashlib.sha256()
        file_count = 0
        total_bytes = 0
        for p in sorted(p for p in romfs_dir.rglob('*') if p.is_file()):
            rel = p.relative_to(romfs_dir).as_posix()
            raw = p.read_bytes()
            tree_h.update(rel.encode('utf-8') + b'\0' + hashlib.sha256(raw).digest())
            file_count += 1
            total_bytes += len(raw)
        results['data_files'] = file_count
        results['data_bytes'] = total_bytes
        results['data_tree_sha256'] = tree_h.hexdigest()
        log(f'Prepared {file_count} data files ({total_bytes / (1024 * 1024):.2f} MB), digest={results["data_tree_sha256"][:16]}', 82)

        # Build icon, 12-language SMDH, and 3D banner from user's APK art & sound (never stored in repo)
        smdh_path = None
        bnr_path = None
        if bannertool and cgfx_hdr:
            log('Step 7/7: Building 3DS icon (48x48/24x24), 12-language SMDH, 3D banner, .3dsx and .cia...', 86)
            sys.path.insert(0, str(root / 'tools'))
            import sf2_3ds_menu as menu
            meta_dir = work / 'menu_meta'
            icon_png = menu.make_icon(stage, meta_dir / 'icon48.png', meta_dir / 'icon24.png')
            smdh_path = menu.make_smdh(bannertool, icon_png, meta_dir / 'sf2.smdh')
            if build_cia:
                bnr_path = menu.make_banner(bannertool, stage, meta_dir / 'sf2.bnr', meta_dir / 'banner_work', cgfx_hdr)

        if build_sd:
            sd_root = out / 'sd_card'
            sd_data = sd_root / '3ds/sf2/data'
            if sd_data.exists():
                shutil.rmtree(sd_data)
            sd_data.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(romfs_dir, sd_data)
            if dsx_bin:
                dst_3dsx = sd_root / '3ds/ShadowFight2/ShadowFight2.3dsx'
                if smdh_path:
                    patch_3dsx_smdh(dsx_bin, smdh_path, dst_3dsx)
                else:
                    dst_3dsx.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(dsx_bin, dst_3dsx)
                results['outputs']['3dsx'] = str(dst_3dsx)
                results['outputs']['3dsx_sha256'] = sha256_file(dst_3dsx)
            results['outputs']['sd_data'] = str(sd_data)

        if build_cia:
            if makerom and bannertool and elf_bin and smdh_path and bnr_path:
                mode_label = 'standalone full RomFS (~280 MB)' if embed_romfs else 'SD-data mode (uses sd:/3ds/sf2/data/)'
                log(f'Step 7/7: Packaging installable ShadowFight2.cia ({mode_label})...', 92)
                sys.path.insert(0, str(root / 'tools'))
                import sf2_3ds_menu as menu
                cia_out = out / 'ShadowFight2.cia'
                menu.build_cia(makerom, elf_bin, smdh_path, bnr_path, cia_out, work / 'cia_work',
                               romfs_dir=(romfs_dir if embed_romfs else None))
                results['outputs']['cia'] = str(cia_out)
                results['outputs']['cia_sha256'] = sha256_file(cia_out)
                results['outputs']['cia_mode'] = 'full-romfs' if embed_romfs else 'sd-data'
            else:
                log('Notice: makerom/bannertool or universal ELF not found; skipped .cia build.', 92)

        manifest_out = out / 'extract-manifest.json'
        manifest_out.write_text(json.dumps(results, indent=2) + '\n')
        if cache_dir is None and packs_cache.exists():
            shutil.rmtree(packs_cache, ignore_errors=True)
        if embed_romfs and not build_sd:
            log('Done! Install ShadowFight2.cia via FBI — all game data is embedded inside.', 100)
        elif build_cia and build_sd and not embed_romfs:
            log('Done! Copy sd_card/ to your 3DS SD card root, and install ShadowFight2.cia via FBI.', 100)
        else:
            log('Done! Ready to copy to your 3DS SD card.', 100)
        return results
    finally:
        shutil.rmtree(work, ignore_errors=True)
        # In standalone packaged extractor (outside git repo), also remove temporary build/ caches (~980 MB)
        if not (root / '.git').exists():
            shutil.rmtree(root / 'build', ignore_errors=True)


# ---------------------------------------------------------------------------
# 6. Modern cross-platform Web GUI (macOS / Windows / Linux) + Tk fallback
#    Why Web UI by default: Apple's system /usr/bin/python3 ships broken Tk 8.5.9
#    which renders a blank dark window on macOS 14+. Local 127.0.0.1 HTTP + native
#    OS file/folder dialogs (osascript / PowerShell / zenity) works identically
#    with zero external dependencies and looks sharp on all three platforms.
# ---------------------------------------------------------------------------
def _open_folder_in_os(path):
    p = str(Path(path).resolve())
    os.makedirs(p, exist_ok=True)
    sys_name = platform.system()
    if sys_name == 'Darwin':
        subprocess.Popen(['open', p])
    elif sys_name == 'Windows':
        os.startfile(p)
    else:
        subprocess.Popen(['xdg-open', p])


def _native_pick_path(mode='file', title='Select'):
    """Open native OS file/folder dialog without touching macOS broken Tk 8.5."""
    sys_name = platform.system()
    if sys_name == 'Darwin':
        safe_title = title.replace('"', '\\"')
        if mode == 'dir':
            script = f'POSIX path of (choose folder with prompt "{safe_title}")'
        else:
            script = f'POSIX path of (choose file with prompt "{safe_title}")'
        r = subprocess.run(['osascript', '-e', script], capture_output=True, text=True)
        return r.stdout.strip().rstrip('/') if r.returncode == 0 else ''
    if sys_name == 'Windows':
        if mode == 'dir':
            ps = (
                'Add-Type -AssemblyName System.Windows.Forms; '
                '$d = New-Object System.Windows.Forms.FolderBrowserDialog; '
                'if ($d.ShowDialog() -eq "OK") { Write-Output $d.SelectedPath }'
            )
        else:
            ps = (
                'Add-Type -AssemblyName System.Windows.Forms; '
                '$d = New-Object System.Windows.Forms.OpenFileDialog; '
                '$d.Filter = "APK / OBB / ZIP|*.apk;*.xapk;*.zip;*.obb|All files|*.*"; '
                'if ($d.ShowDialog() -eq "OK") { Write-Output $d.FileName }'
            )
        r = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, text=True)
        return r.stdout.strip() if r.returncode == 0 else ''
    # Linux: try zenity, kdialog, then tkinter
    if shutil.which('zenity'):
        cmd = ['zenity', '--file-selection', f'--title={title}']
        if mode == 'dir':
            cmd.append('--directory')
        r = subprocess.run(cmd, capture_output=True, text=True)
        return r.stdout.strip() if r.returncode == 0 else ''
    if shutil.which('kdialog'):
        cmd = ['kdialog', '--getexistingdirectory' if mode == 'dir' else '--getopenfilename', str(Path.home())]
        r = subprocess.run(cmd, capture_output=True, text=True)
        return r.stdout.strip() if r.returncode == 0 else ''
    try:
        import tkinter as tk
        from tkinter import filedialog
        r = tk.Tk()
        r.withdraw()
        p = filedialog.askdirectory(title=title) if mode == 'dir' else filedialog.askopenfilename(title=title)
        r.destroy()
        return p or ''
    except Exception:
        return ''


def _default_ui_lang():
    return 'en'


_WEB_GUI_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Shadow Fight 2 (1.9.38) — 3DS Builder</title>
<style>
  :root {
    --bg: #110f0d;
    --card: #1a1613;
    --card-2: #221c18;
    --border: #332922;
    --gold: #e7c988;
    --gold-bright: #f7e4b5;
    --crimson: #c62822;
    --crimson-hover: #df332c;
    --text: #eee5d4;
    --muted: #a69882;
    --ok: #59c97a;
    --err: #ff6659;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    background: radial-gradient(circle at 50% -20%, #2c1612 0%, var(--bg) 52%);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
    min-height: 100vh;
    padding: 24px 16px 40px;
  }
  .wrap { max-width: 820px; margin: 0 auto; }
  .hero {
    background: linear-gradient(135deg, #1d1714 0%, #281915 60%, #1a1512 100%);
    border: 1px solid var(--border);
    border-bottom: 3px solid var(--crimson);
    border-radius: 14px;
    padding: 20px 24px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    box-shadow: 0 12px 32px rgba(0,0,0,0.45);
  }
  .brand { display: flex; flex-direction: column; gap: 4px; }
  .brand-title {
    font-size: 24px;
    font-weight: 800;
    letter-spacing: 2px;
    background: linear-gradient(180deg, #fff6de 0%, #e4be70 65%, #b88b3d 100%);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
  }
  .brand-title .two {
    background: linear-gradient(180deg, #ff564c 0%, #b51f1a 100%);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
  }
  .brand-sub { color: var(--muted); font-size: 13px; }
  .hero-right { display: flex; align-items: center; gap: 10px; }
  .pill {
    display: inline-flex; align-items: center; gap: 6px;
    background: rgba(255,255,255,0.05);
    border: 1px solid var(--border);
    border-radius: 999px;
    padding: 5px 12px;
    font-size: 12px;
    color: var(--gold);
  }
  .pill.ok { border-color: rgba(89,201,122,0.4); color: var(--ok); }
  .lang-select {
    background: #2b221c;
    color: var(--gold-bright);
    border: 1px solid #4a3a2d;
    border-radius: 8px;
    padding: 7px 12px;
    font-weight: 600;
    cursor: pointer;
    font-size: 13px;
    outline: none;
  }
  .lang-select:hover, .lang-select:focus { background: #3b2e25; border-color: var(--gold); }
  .meta-bar {
    display: flex; flex-wrap: wrap; gap: 8px;
    margin: 12px 0 16px;
  }
  .card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 18px 20px;
    margin-bottom: 14px;
    box-shadow: 0 6px 20px rgba(0,0,0,0.28);
  }
  .card h2 {
    margin: 0 0 14px;
    font-size: 14px;
    text-transform: uppercase;
    letter-spacing: 0.9px;
    color: var(--gold);
    display: flex; align-items: center; gap: 8px;
  }
  .step-num {
    display: inline-flex; align-items: center; justify-content: center;
    width: 22px; height: 22px; border-radius: 50%;
    background: var(--crimson); color: #fff; font-size: 12px; font-weight: 700;
  }
  .field { margin-bottom: 12px; }
  .field:last-child { margin-bottom: 0; }
  .field label { display: block; font-size: 13px; color: var(--text); margin-bottom: 5px; font-weight: 500; }
  .hint { font-size: 11.5px; color: var(--muted); margin-top: 4px; }
  .row { display: flex; gap: 8px; }
  input[type="text"] {
    flex: 1;
    background: #120f0d;
    color: var(--text);
    border: 1px solid #3a2f26;
    border-radius: 8px;
    padding: 9px 12px;
    font-size: 13px;
    outline: none;
  }
  input[type="text"]:focus { border-color: var(--gold); }
  button.sec {
    background: var(--card-2);
    color: var(--text);
    border: 1px solid #44372d;
    border-radius: 8px;
    padding: 8px 13px;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
    white-space: nowrap;
  }
  button.sec:hover:not(:disabled) { background: #312721; border-color: #635040; }
  button.sec:disabled { opacity: 0.45; cursor: not-allowed; }
  .opts-grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 10px;
    margin-bottom: 14px;
  }
  @media (max-width: 640px) { .opts-grid { grid-template-columns: 1fr; } }
  .opt-box {
    display: flex; align-items: flex-start; gap: 10px;
    background: var(--card-2);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 12px;
    cursor: pointer;
  }
  .opt-box:hover { border-color: #544234; }
  .opt-box input { margin-top: 3px; accent-color: var(--crimson); width: 16px; height: 16px; }
  .opt-title { font-weight: 600; font-size: 13.5px; color: var(--gold-bright); }
  .opt-desc { font-size: 12px; color: var(--muted); margin-top: 2px; }
  .cpu-row {
    display: flex; align-items: center; gap: 12px;
    background: var(--card-2);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 10px 14px;
  }
  .cpu-row input[type="range"] { flex: 1; accent-color: var(--crimson); }
  .cpu-val {
    min-width: 84px; text-align: right;
    font-weight: 700; color: var(--gold-bright); font-size: 13px;
  }
  .actions {
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
    gap: 10px;
    margin-top: 6px;
  }
  .actions-left, .actions-right { display: flex; gap: 8px; flex-wrap: wrap; }
  button.primary {
    background: linear-gradient(180deg, #d7332c 0%, #a51c17 100%);
    color: #fff6e5;
    border: 1px solid #f0655d;
    border-radius: 10px;
    padding: 11px 22px;
    font-size: 14.5px;
    font-weight: 700;
    letter-spacing: 0.3px;
    cursor: pointer;
    box-shadow: 0 4px 16px rgba(198,40,34,0.38);
  }
  button.primary:hover:not(:disabled) { background: linear-gradient(180deg, #e73d36 0%, #b8211b 100%); }
  button.primary:disabled { opacity: 0.5; cursor: not-allowed; }
  .prog-top {
    display: flex; justify-content: space-between; align-items: baseline;
    gap: 12px; margin-bottom: 8px;
  }
  .status-text { font-weight: 600; font-size: 13.5px; }
  .status-text.ok { color: var(--ok); }
  .status-text.err { color: var(--err); }
  .timer { font-variant-numeric: tabular-nums; font-size: 12.5px; color: var(--gold); white-space: nowrap; }
  .bar-bg {
    height: 12px; border-radius: 999px;
    background: #120f0d; border: 1px solid var(--border);
    overflow: hidden; margin-bottom: 12px;
  }
  .bar-fill {
    height: 100%; width: 0%;
    background: linear-gradient(90deg, #a71c17 0%, #e13b31 60%, #e7c988 100%);
    transition: width 0.25s ease;
  }
  .log-box {
    background: #0d0b0a;
    border: 1px solid #2b231d;
    border-radius: 8px;
    padding: 10px 12px;
    height: 190px;
    overflow-y: auto;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 11.8px;
    line-height: 1.48;
    color: #d9cebc;
    white-space: pre-wrap;
    word-break: break-word;
  }
  .hidden { display: none !important; }
  .log-box.hidden { display: none; }
  .banner-msg {
    display: none;
    margin-bottom: 12px;
    padding: 11px 14px;
    border-radius: 10px;
    font-size: 13px;
    line-height: 1.45;
  }
  .banner-msg.ok { display: block; background: rgba(89,201,122,0.12); border: 1px solid rgba(89,201,122,0.45); color: #bff2cc; }
  .banner-msg.err { display: block; background: rgba(255,102,89,0.12); border: 1px solid rgba(255,102,89,0.45); color: #ffc7c2; }
</style>
</head>
<body>
<div class="wrap">
  <div class="hero">
    <div class="brand">
      <div class="brand-title">SHADOW FIGHT <span class="two">2</span> · 3DS</div>
    </div>
    <div class="hero-right">
      <select class="lang-select" id="sel_lang" onchange="setLang(this.value)" aria-label="Language">
        <option value="en">English</option>
        <option value="ru">Русский</option>
        <option value="de">Deutsch</option>
        <option value="fr">Français</option>
        <option value="es">Español</option>
        <option value="it">Italiano</option>
        <option value="pt">Português</option>
        <option value="tr">Türkçe</option>
        <option value="ja">日本語</option>
        <option value="ko">한국어</option>
        <option value="zh-CN">简体中文</option>
        <option value="zh-TW">繁體中文</option>
      </select>
    </div>
  </div>

  <div class="meta-bar">
    <span class="pill" id="meta_os">…</span>
    <span class="pill ok" id="meta_tools">…</span>
    <span class="pill" id="meta_ver">SF2 1.9.38 · versionCode 1000109</span>
  </div>

  <div id="alert_box" class="banner-msg"></div>

  <div class="card">
    <h2><span class="step-num">1</span> <span id="t_sec_files"></span></h2>
    <div class="field">
      <label id="t_lbl_apk"></label>
      <div class="row">
        <input type="text" id="inp_apk" placeholder="/path/to/com.nekki.shadowfight_1.9.38-1000109.apk">
        <button class="sec" id="btn_pick_apk" onclick="pick('file','inp_apk')"></button>
        <button class="sec" id="btn_pick_apk_dir" onclick="pick('dir','inp_apk')"></button>
      </div>
    </div>
    <div class="field">
      <label id="t_lbl_packs_mode"></label>
      <div class="opts-grid" style="margin-bottom:8px;">
        <label class="opt-box" id="box_mode_server">
          <input type="radio" name="packs_mode" id="rad_packs_server" value="server" checked onchange="syncOpts()">
          <div>
            <div class="opt-title" id="t_mode_server"></div>
            <div class="opt-desc" id="t_mode_server_d"></div>
          </div>
        </label>
        <label class="opt-box" id="box_mode_local">
          <input type="radio" name="packs_mode" id="rad_packs_local" value="local" onchange="syncOpts()">
          <div>
            <div class="opt-title" id="t_mode_local"></div>
            <div class="opt-desc" id="t_mode_local_d"></div>
          </div>
        </label>
      </div>
      <div id="local_packs_wrap" class="hidden">
        <div class="row">
          <input type="text" id="inp_packs" placeholder="">
          <button class="sec" id="btn_pick_packs_f" onclick="pick('file','inp_packs')"></button>
          <button class="sec" id="btn_pick_packs_d" onclick="pick('dir','inp_packs')"></button>
        </div>
        <div class="hint" id="t_hint_packs"></div>
      </div>
    </div>
    <div class="field">
      <label id="t_lbl_out"></label>
      <div class="row">
        <input type="text" id="inp_out">
        <button class="sec" id="btn_pick_out" onclick="pick('dir','inp_out')"></button>
      </div>
    </div>
  </div>

  <div class="card">
    <h2><span class="step-num">2</span> <span id="t_sec_opts"></span></h2>
    <div class="opts-grid">
      <label class="opt-box">
        <input type="checkbox" id="chk_sd" checked onchange="syncOpts()">
        <div>
          <div class="opt-title" id="t_chk_sd"></div>
        </div>
      </label>
      <label class="opt-box">
        <input type="checkbox" id="chk_cia" checked onchange="syncOpts()">
        <div>
          <div class="opt-title" id="t_chk_cia"></div>
        </div>
      </label>
    </div>
    <label class="opt-box" style="margin-bottom:12px;" id="box_cia_full">
      <input type="checkbox" id="chk_cia_full" onchange="syncOpts()">
      <div>
        <div class="opt-title" id="t_chk_cia_full"></div>
        <div class="opt-desc" id="t_chk_cia_full_d"></div>
      </div>
    </label>
    <div class="cpu-row">
      <span id="t_lbl_jobs" style="font-size:13px;"></span>
      <input type="range" id="rng_jobs" min="1" max="8" value="4" oninput="updateJobsLabel()">
      <span class="cpu-val" id="lbl_jobs_val">4</span>
    </div>
  </div>

  <div class="card">
    <h2><span class="step-num">3</span> <span id="t_sec_prog"></span></h2>
    <div class="prog-top">
      <div class="status-text" id="status_text"></div>
      <div class="timer" id="timer_text">0%</div>
    </div>
    <div class="bar-bg"><div class="bar-fill" id="bar_fill"></div></div>
    <div class="log-box" id="log_box"></div>
    <div class="actions" style="margin-top:14px;">
      <div class="actions-left">
        <button class="primary" id="btn_start" onclick="startBuild()"></button>
        <button class="sec" id="btn_verify" onclick="startVerify()"></button>
      </div>
      <div class="actions-right">
        <button class="sec" id="btn_toggle_log" onclick="toggleLog()"></button>
        <button class="sec" id="btn_open" disabled onclick="openOut()"></button>
      </div>
    </div>
  </div>
</div>

<script>
const STR = {
  en: {
    sec_files: 'Source Files',
    lbl_apk: 'APK 1.9.38 (or unpacked folder)',
    lbl_packs: 'Extra .dz packs folder or OBB (if separate)',
    lbl_packs_mode: 'Content packs (Acts 2–7, ~230 MB)',
    mode_server: 'Download from Nekki servers (recommended)',
    mode_server_d: 'Main automatic mode: downloads missing .dz packs with resume and verifies SHA-256.',
    mode_local: 'Use local .zip / .obb / .dz packs (optional)',
    mode_local_d: 'Pick your own archive or folder containing ZONE_*.dz / MODELS.dz files.',
    hint_packs: 'Point to your .zip, .obb, or folder containing ZONE_*.dz / MODELS.dz packs.',
    lbl_out: 'Output folder',
    btn_file: 'Select File…',
    btn_dir: 'Folder…',
    sec_opts: 'Output & Speed Options',
    chk_sd: 'SD Card folder (.3dsx)',
    chk_cia: 'HOME Menu installer (.cia)',
    chk_cia_full: 'Embed all game data inside .cia (~280 MB all-in-one)',
    chk_cia_full_d: 'Install one .cia via FBI without copying 3ds/sf2/data/ to SD. Automatically enabled when SD folder is unchecked.',
    chk_download: 'Auto-download missing .dz packs from Nekki servers (~230 MB)',
    chk_download_d: 'If Packs folder is empty, missing Act 2–7 packs are downloaded automatically, cached for resume, and verified by SHA-256.',
    lbl_jobs: 'CPU workers (parallel speedup):',
    jobs_unit: 'threads',
    sec_prog: 'Progress',
    ready: 'Select your Shadow Fight 2 1.9.38 APK and click "Build for 3DS".',
    btn_start: 'Build for 3DS',
    btn_verify: 'Verify APK',
    btn_open: 'Open Output Folder',
    log_hide: 'Hide Log',
    log_show: 'Show Log',
    no_apk: 'Please select your Shadow Fight 2 1.9.38 APK (or unpacked folder) first.',
    no_out_opts: 'Please select at least one output: SD card folder and/or .cia.',
    verifying: 'Verifying APK manifest & SHA-256 checksums…',
    building: 'Building Nintendo 3DS package…',
  },
  ru: {
    sec_files: 'Исходные файлы',
    lbl_apk: 'APK 1.9.38 (или распакованная папка)',
    lbl_packs: 'Папка с .dz-паками или OBB (если лежат отдельно)',
    lbl_packs_mode: 'Пакеты данных (акты 2–7, ~230 МБ)',
    mode_server: 'Скачать с серверов Nekki (рекомендуется)',
    mode_server_d: 'Основной режим: автоматически скачает недостающие .dz-паки с докачкой и проверкой SHA-256.',
    mode_local: 'Свой локальный .zip / .obb / папка с .dz (опционально)',
    mode_local_d: 'Выберите свой архив или папку с файлами ZONE_*.dz / MODELS.dz.',
    hint_packs: 'Укажите ваш .zip, .obb или папку с файлами ZONE_*.dz / MODELS.dz.',
    lbl_out: 'Папка для готовой сборки',
    btn_file: 'Выбрать файл…',
    btn_dir: 'Папка…',
    sec_opts: 'Формат сборки и скорость',
    chk_sd: 'Папка для SD-карты (.3dsx)',
    chk_cia: 'Установочный .cia на главный экран',
    chk_cia_full: 'Вшить все данные игры внутрь .cia (~280 МБ, один файл)',
    chk_cia_full_d: 'Устанавливается через FBI целиком без папки 3ds/sf2/data/ на SD. Включается автоматически, если отключена папка SD.',
    chk_download: 'Автоскачивание недостающих .dz-паков с серверов Nekki (~230 МБ)',
    chk_download_d: 'Если папка с паками пуста, акты 2–7 скачаются сами с докачкой и строгой проверкой SHA-256.',
    lbl_jobs: 'Потоков CPU (многопоточное ускорение):',
    jobs_unit: 'пот.',
    sec_prog: 'Ход работы',
    ready: 'Выберите APK Shadow Fight 2 1.9.38 и нажмите «Собрать для 3DS».',
    btn_start: 'Собрать для 3DS',
    btn_verify: 'Проверить APK',
    btn_open: 'Открыть папку',
    log_hide: 'Скрыть журнал',
    log_show: 'Показать журнал',
    no_apk: 'Сначала выберите файл APK Shadow Fight 2 1.9.38 (или распакованную папку).',
    no_out_opts: 'Выберите хотя бы один формат: папку для SD-карты и/или установочный .cia.',
    verifying: 'Проверяю версию APK и контрольные суммы SHA-256…',
    building: 'Идёт сборка для Nintendo 3DS…',
  },
  de: {
    sec_files: 'Quelldateien',
    lbl_apk: 'APK 1.9.38 (oder entpackter Ordner)',
    lbl_packs: 'Zusätzlicher .dz-Ordner oder OBB (falls getrennt)',
    hint_packs: 'Ordner mit ZONE_*.dz / MODELS.dz angeben, falls diese nicht in der APK enthalten sind.',
    lbl_out: 'Ausgabeordner',
    btn_file: 'Datei wählen…',
    btn_dir: 'Ordner…',
    sec_opts: 'Ausgabe & Geschwindigkeit',
    chk_sd: 'SD-Karten-Ordner (.3dsx)',
    chk_cia: 'HOME-Menü-Installer (.cia)',
    chk_cia_full: 'Alle Spieldaten in .cia einbetten (~280 MB, eine Datei)',
    chk_cia_full_d: 'Per FBI installieren, ohne 3ds/sf2/data/ auf die SD-Karte zu kopieren. Automatisch aktiv, wenn SD-Ordner deaktiviert ist.',
    lbl_jobs: 'CPU-Threads (parallele Beschleunigung):',
    jobs_unit: 'Threads',
    sec_prog: 'Fortschritt',
    ready: 'Wählen Sie Ihre Shadow Fight 2 1.9.38 APK und klicken Sie auf „Für 3DS erstellen“.',
    btn_start: 'Für 3DS erstellen',
    btn_verify: 'APK prüfen',
    btn_open: 'Ausgabeordner öffnen',
    log_hide: 'Protokoll ausblenden',
    log_show: 'Protokoll anzeigen',
    no_apk: 'Bitte wählen Sie zuerst Ihre Shadow Fight 2 1.9.38 APK (oder einen entpackten Ordner).',
    no_out_opts: 'Bitte mindestens eine Ausgabe wählen: SD-Ordner und/oder .cia.',
    verifying: 'Prüfe APK-Manifest & SHA-256-Prüfsummen…',
    building: 'Erstelle Nintendo-3DS-Paket…',
  },
  fr: {
    sec_files: 'Fichiers sources',
    lbl_apk: 'APK 1.9.38 (ou dossier décompressé)',
    lbl_packs: 'Dossier des packs .dz ou OBB (si séparés)',
    hint_packs: 'Indiquez le dossier contenant ZONE_*.dz / MODELS.dz s’ils ne sont pas dans l’APK.',
    lbl_out: 'Dossier de sortie',
    btn_file: 'Choisir un fichier…',
    btn_dir: 'Dossier…',
    sec_opts: 'Format de sortie et vitesse',
    chk_sd: 'Dossier carte SD (.3dsx)',
    chk_cia: 'Installateur menu HOME (.cia)',
    chk_cia_full: 'Intégrer toutes les données dans le .cia (~280 Mo tout-en-un)',
    chk_cia_full_d: 'Installation unique via FBI sans copier 3ds/sf2/data/ sur la SD. Activé automatiquement si le dossier SD est décoché.',
    lbl_jobs: 'Threads CPU (accélération parallèle) :',
    jobs_unit: 'threads',
    sec_prog: 'Progression',
    ready: 'Sélectionnez votre APK Shadow Fight 2 1.9.38 puis cliquez sur « Créer pour 3DS ».',
    btn_start: 'Créer pour 3DS',
    btn_verify: 'Vérifier l’APK',
    btn_open: 'Ouvrir le dossier',
    log_hide: 'Masquer le journal',
    log_show: 'Afficher le journal',
    no_apk: 'Veuillez d’abord sélectionner votre APK Shadow Fight 2 1.9.38 (ou dossier).',
    no_out_opts: 'Veuillez cocher au moins une sortie : dossier SD et/ou .cia.',
    verifying: 'Vérification du manifeste APK et des sommes SHA-256…',
    building: 'Création du paquet Nintendo 3DS…',
  },
  es: {
    sec_files: 'Archivos de origen',
    lbl_apk: 'APK 1.9.38 (o carpeta descomprimida)',
    lbl_packs: 'Carpeta de paquetes .dz u OBB (si están aparte)',
    hint_packs: 'Indica la carpeta con ZONE_*.dz / MODELS.dz si no vienen dentro del APK.',
    lbl_out: 'Carpeta de salida',
    btn_file: 'Elegir archivo…',
    btn_dir: 'Carpeta…',
    sec_opts: 'Formato y velocidad',
    chk_sd: 'Carpeta para tarjeta SD (.3dsx)',
    chk_cia: 'Instalador del menú HOME (.cia)',
    chk_cia_full: 'Incrustar todos los datos dentro del .cia (~280 MB todo en uno)',
    chk_cia_full_d: 'Instala un solo .cia con FBI sin copiar 3ds/sf2/data/ a la SD. Se activa automáticamente al desmarcar SD.',
    lbl_jobs: 'Hilos de CPU (aceleración en paralelo):',
    jobs_unit: 'hilos',
    sec_prog: 'Progreso',
    ready: 'Selecciona tu APK de Shadow Fight 2 1.9.38 y pulsa «Compilar para 3DS».',
    btn_start: 'Compilar para 3DS',
    btn_verify: 'Verificar APK',
    btn_open: 'Abrir carpeta',
    log_hide: 'Ocultar registro',
    log_show: 'Mostrar registro',
    no_apk: 'Primero selecciona tu APK de Shadow Fight 2 1.9.38 (o carpeta).',
    no_out_opts: 'Selecciona al menos una salida: carpeta SD y/o .cia.',
    verifying: 'Verificando manifiesto APK y sumas SHA-256…',
    building: 'Generando paquete para Nintendo 3DS…',
  },
  it: {
    sec_files: 'File di origine',
    lbl_apk: 'APK 1.9.38 (o cartella estratta)',
    lbl_packs: 'Cartella pacchetti .dz o OBB (se separati)',
    hint_packs: 'Indica la cartella con ZONE_*.dz / MODELS.dz se non sono inclusi nell’APK.',
    lbl_out: 'Cartella di destinazione',
    btn_file: 'Seleziona file…',
    btn_dir: 'Cartella…',
    sec_opts: 'Formato e velocità',
    chk_sd: 'Cartella scheda SD (.3dsx)',
    chk_cia: 'Installer menu HOME (.cia)',
    chk_cia_full: 'Includi tutti i dati di gioco nel .cia (~280 MB tutto in uno)',
    chk_cia_full_d: 'Installa un solo .cia con FBI senza copiare 3ds/sf2/data/ su SD. Si attiva automaticamente se SD è deselezionata.',
    lbl_jobs: 'Thread CPU (accelerazione parallela):',
    jobs_unit: 'thread',
    sec_prog: 'Avanzamento',
    ready: 'Seleziona il tuo APK di Shadow Fight 2 1.9.38 e fai clic su «Crea per 3DS».',
    btn_start: 'Crea per 3DS',
    btn_verify: 'Verifica APK',
    btn_open: 'Apri cartella',
    log_hide: 'Nascondi log',
    log_show: 'Mostra log',
    no_apk: 'Seleziona prima l’APK di Shadow Fight 2 1.9.38 (o una cartella).',
    no_out_opts: 'Seleziona almeno un formato: cartella SD e/o .cia.',
    verifying: 'Verifica del manifest APK e checksum SHA-256…',
    building: 'Creazione pacchetto Nintendo 3DS…',
  },
  pt: {
    sec_files: 'Arquivos de origem',
    lbl_apk: 'APK 1.9.38 (ou pasta extraída)',
    lbl_packs: 'Pasta de pacotes .dz ou OBB (se separados)',
    hint_packs: 'Indique a pasta com ZONE_*.dz / MODELS.dz caso não estejam dentro do APK.',
    lbl_out: 'Pasta de saída',
    btn_file: 'Selecionar arquivo…',
    btn_dir: 'Pasta…',
    sec_opts: 'Formato e velocidade',
    chk_sd: 'Pasta do cartão SD (.3dsx)',
    chk_cia: 'Instalador do Menu HOME (.cia)',
    chk_cia_full: 'Embutir todos os dados do jogo no .cia (~280 MB tudo-em-um)',
    chk_cia_full_d: 'Instale um único .cia via FBI sem copiar 3ds/sf2/data/ para o SD. Ativado automaticamente ao desmarcar SD.',
    lbl_jobs: 'Threads de CPU (aceleração paralela):',
    jobs_unit: 'threads',
    sec_prog: 'Progresso',
    ready: 'Selecione seu APK do Shadow Fight 2 1.9.38 e clique em «Gerar para 3DS».',
    btn_start: 'Gerar para 3DS',
    btn_verify: 'Verificar APK',
    btn_open: 'Abrir pasta',
    log_hide: 'Ocultar log',
    log_show: 'Mostrar log',
    no_apk: 'Primeiro selecione o APK do Shadow Fight 2 1.9.38 (ou pasta extraída).',
    no_out_opts: 'Selecione pelo menos uma saída: pasta SD e/ou .cia.',
    verifying: 'Verificando manifesto do APK e somas SHA-256…',
    building: 'Gerando pacote para Nintendo 3DS…',
  },
  tr: {
    sec_files: 'Kaynak Dosyalar',
    lbl_apk: 'APK 1.9.38 (veya açılmış klasör)',
    lbl_packs: 'Ek .dz paket klasörü veya OBB (ayrıysa)',
    hint_packs: 'APK içinde değilse ZONE_*.dz / MODELS.dz dosyalarının bulunduğu klasörü seçin.',
    lbl_out: 'Çıktı klasörü',
    btn_file: 'Dosya Seç…',
    btn_dir: 'Klasör…',
    sec_opts: 'Çıktı ve Hız Seçenekleri',
    chk_sd: 'SD Kart klasörü (.3dsx)',
    chk_cia: 'HOME Menüsü kurulumu (.cia)',
    chk_cia_full: 'Tüm oyun verilerini .cia içine göm (~280 MB tek dosya)',
    chk_cia_full_d: '3ds/sf2/data/ kopyalamadan FBI ile tek .cia kurun. SD klasörü kapalıysa otomatik etkinleşir.',
    lbl_jobs: 'CPU iş parçacığı (paralel hızlandırma):',
    jobs_unit: 'iş parç.',
    sec_prog: 'İlerleme',
    ready: 'Shadow Fight 2 1.9.38 APK dosyanızı seçin ve «3DS için Oluştur»a tıklayın.',
    btn_start: '3DS için Oluştur',
    btn_verify: 'APK Doğrula',
    btn_open: 'Çıktı Klasörünü Aç',
    log_hide: 'Günlüğü Gizle',
    log_show: 'Günlüğü Göster',
    no_apk: 'Lütfen önce Shadow Fight 2 1.9.38 APK dosyanızı (veya klasörünü) seçin.',
    no_out_opts: 'En az bir çıktı seçin: SD kart klasörü ve/veya .cia.',
    verifying: 'APK bildirimi ve SHA-256 sağlama toplamları doğrulanıyor…',
    building: 'Nintendo 3DS paketi oluşturuluyor…',
  },
  ja: {
    sec_files: 'ソースファイル',
    lbl_apk: 'APK 1.9.38（または展開済みフォルダ）',
    lbl_packs: '追加 .dz パックまたは OBB フォルダ（別置きの場合）',
    hint_packs: 'ZONE_*.dz / MODELS.dz が APK 内にない場合、そのフォルダを指定してください。',
    lbl_out: '出力フォルダ',
    btn_file: 'ファイルを選択…',
    btn_dir: 'フォルダ…',
    sec_opts: '出力形式と速度',
    chk_sd: 'SD カード用フォルダ (.3dsx)',
    chk_cia: 'HOME メニュー用インストーラー (.cia)',
    chk_cia_full: 'すべてのゲームデータを .cia に内蔵（約 280 MB・単一ファイル）',
    chk_cia_full_d: '3ds/sf2/data/ をコピーせず FBI から 1 つの .cia で導入できます。SD 出力を外すと自動で有効になります。',
    lbl_jobs: 'CPU スレッド数（並列高速化）：',
    jobs_unit: 'スレッド',
    sec_prog: '進行状況',
    ready: 'Shadow Fight 2 1.9.38 の APK を選択し、「3DS 用にビルド」を押してください。',
    btn_start: '3DS 用にビルド',
    btn_verify: 'APK を検証',
    btn_open: '出力フォルダを開く',
    log_hide: 'ログを隠す',
    log_show: 'ログを表示',
    no_apk: '先に Shadow Fight 2 1.9.38 の APK（または展開フォルダ）を選択してください。',
    no_out_opts: 'SD フォルダまたは .cia の少なくとも一方を選択してください。',
    verifying: 'APK マニフェストと SHA-256 を検証中…',
    building: 'Nintendo 3DS パッケージを作成中…',
  },
  ko: {
    sec_files: '원본 파일',
    lbl_apk: 'APK 1.9.38 (또는 압축 해제 폴더)',
    lbl_packs: '추가 .dz 팩 폴더 또는 OBB (별도인 경우)',
    hint_packs: 'ZONE_*.dz / MODELS.dz 파일이 APK 밖에 있으면 해당 폴더를 지정하세요.',
    lbl_out: '출력 폴더',
    btn_file: '파일 선택…',
    btn_dir: '폴더…',
    sec_opts: '출력 형식 및 속도',
    chk_sd: 'SD 카드 폴더 (.3dsx)',
    chk_cia: 'HOME 메뉴 설치 파일 (.cia)',
    chk_cia_full: '모든 게임 데이터를 .cia 안에 포함 (~280 MB 단일 파일)',
    chk_cia_full_d: 'SD에 3ds/sf2/data/를 복사하지 않고 FBI로 .cia 하나만 설치합니다. SD 폴더를 끄면 자동 활성화됩니다.',
    lbl_jobs: 'CPU 스레드 (병렬 가속):',
    jobs_unit: '스레드',
    sec_prog: '진행 상황',
    ready: 'Shadow Fight 2 1.9.38 APK를 선택하고 «3DS용 빌드»를 클릭하세요.',
    btn_start: '3DS용 빌드',
    btn_verify: 'APK 검증',
    btn_open: '출력 폴더 열기',
    log_hide: '로그 숨기기',
    log_show: '로그 보기',
    no_apk: '먼저 Shadow Fight 2 1.9.38 APK(또는 폴더)를 선택해 주세요.',
    no_out_opts: 'SD 카드 폴더 또는 .cia 중 하나 이상을 선택해 주세요.',
    verifying: 'APK 매니페스트 및 SHA-256 체크섬 검증 중…',
    building: 'Nintendo 3DS 패키지 빌드 중…',
  },
  'zh-CN': {
    sec_files: '源文件',
    lbl_apk: 'APK 1.9.38（或已解压目录）',
    lbl_packs: '额外 .dz 资源包目录或 OBB（若单独存放）',
    hint_packs: '如果 ZONE_*.dz / MODELS.dz 不在 APK 内，请选择它们所在的文件夹。',
    lbl_out: '输出目录',
    btn_file: '选择文件…',
    btn_dir: '文件夹…',
    sec_opts: '输出格式与速度',
    chk_sd: 'SD 卡目录 (.3dsx)',
    chk_cia: '主菜单安装包 (.cia)',
    chk_cia_full: '将全部游戏数据内嵌进 .cia（约 280 MB，单文件）',
    chk_cia_full_d: '通过 FBI 直接安装单个 .cia，无需复制 3ds/sf2/data/ 到 SD 卡。取消勾选 SD 卡目录时自动启用。',
    lbl_jobs: 'CPU 线程数（多线程加速）：',
    jobs_unit: '线程',
    sec_prog: '进度',
    ready: '请选择您的 Shadow Fight 2 1.9.38 APK，然后点击“生成 3DS 文件”。',
    btn_start: '生成 3DS 文件',
    btn_verify: '校验 APK',
    btn_open: '打开输出目录',
    log_hide: '隐藏日志',
    log_show: '显示日志',
    no_apk: '请先选择 Shadow Fight 2 1.9.38 APK（或解压目录）。',
    no_out_opts: '请至少选择一种输出：SD 卡目录和/或 .cia。',
    verifying: '正在校验 APK 清单和 SHA-256 校验和…',
    building: '正在构建 Nintendo 3DS 文件…',
  },
  'zh-TW': {
    sec_files: '來源檔案',
    lbl_apk: 'APK 1.9.38（或已解壓資料夾）',
    lbl_packs: '額外 .dz 資源包資料夾或 OBB（若分開存放）',
    hint_packs: '若 ZONE_*.dz / MODELS.dz 不在 APK 內，請指定它們所在的資料夾。',
    lbl_out: '輸出資料夾',
    btn_file: '選擇檔案…',
    btn_dir: '資料夾…',
    sec_opts: '輸出格式與速度',
    chk_sd: 'SD 卡資料夾 (.3dsx)',
    chk_cia: '主選單安裝檔 (.cia)',
    chk_cia_full: '將全部遊戲資料內嵌至 .cia（約 280 MB，單一檔案）',
    chk_cia_full_d: '透過 FBI 直接安裝單一 .cia，無須複製 3ds/sf2/data/ 至 SD 卡。取消勾選 SD 卡資料夾時自動啟用。',
    lbl_jobs: 'CPU 執行緒數（多執行緒加速）：',
    jobs_unit: '執行緒',
    sec_prog: '進度',
    ready: '請選擇您的 Shadow Fight 2 1.9.38 APK，然後點擊「產生 3DS 檔案」。',
    btn_start: '產生 3DS 檔案',
    btn_verify: '驗證 APK',
    btn_open: '開啟輸出資料夾',
    log_hide: '隱藏日誌',
    log_show: '顯示日誌',
    no_apk: '請先選擇 Shadow Fight 2 1.9.38 APK（或解壓資料夾）。',
    no_out_opts: '請至少選擇一種輸出：SD 卡資料夾和/或 .cia。',
    verifying: '正在驗證 APK 清單與 SHA-256 校驗碼…',
    building: '正在建置 Nintendo 3DS 檔案…',
  }
};
let lang = 'en';
let logShown = true;
let busy = false;
let lastLogLen = 0;

function T(k) { return (STR[lang] && STR[lang][k]) || STR.en[k] || k; }
function updateJobsLabel() {
  const v = document.getElementById('rng_jobs').value;
  document.getElementById('lbl_jobs_val').textContent = v + ' ' + T('jobs_unit');
}
function applyLang() {
  const sel = document.getElementById('sel_lang');
  if (sel && sel.value !== lang) sel.value = lang;
  const ids = ['sec_files','lbl_apk','lbl_packs_mode','mode_server','mode_server_d','mode_local','mode_local_d','hint_packs','lbl_out','sec_opts','chk_sd','chk_cia','chk_cia_full','chk_cia_full_d','lbl_jobs','sec_prog'];
  ids.forEach(k => { const el = document.getElementById('t_' + k); if (el) el.textContent = T(k); });
  document.getElementById('btn_pick_apk').textContent = T('btn_file');
  document.getElementById('btn_pick_apk_dir').textContent = T('btn_dir');
  document.getElementById('btn_pick_packs_f').textContent = T('btn_file');
  document.getElementById('btn_pick_packs_d').textContent = T('btn_dir');
  document.getElementById('btn_pick_out').textContent = T('btn_dir');
  document.getElementById('btn_start').textContent = T('btn_start');
  document.getElementById('btn_verify').textContent = T('btn_verify');
  document.getElementById('btn_open').textContent = T('btn_open');
  document.getElementById('btn_toggle_log').textContent = logShown ? T('log_hide') : T('log_show');
  if (!busy && lastLogLen === 0) document.getElementById('status_text').textContent = T('ready');
  updateJobsLabel();
}
function setLang(code) { lang = STR[code] ? code : 'en'; applyLang(); }
function toggleLog() {
  logShown = !logShown;
  document.getElementById('log_box').classList.toggle('hidden', !logShown);
  document.getElementById('btn_toggle_log').textContent = logShown ? T('log_hide') : T('log_show');
}
function showAlert(kind, msg) {
  const b = document.getElementById('alert_box');
  b.className = 'banner-msg ' + (kind || '');
  b.textContent = msg || '';
}
async function pick(mode, targetId) {
  const r = await fetch('/api/pick', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({mode, title: targetId === 'inp_apk' ? T('lbl_apk') : targetId === 'inp_packs' ? T('lbl_packs') : T('lbl_out')})
  });
  const d = await r.json();
  if (d.path) document.getElementById(targetId).value = d.path;
}
async function openOut() {
  await fetch('/api/open', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({path: document.getElementById('inp_out').value})});
}
async function startVerify() {
  const src = document.getElementById('inp_apk').value.trim();
  if (!src) { showAlert('err', T('no_apk')); return; }
  showAlert('', '');
  await fetch('/api/verify', {
    method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({
      source: src,
      packs: document.getElementById('rad_packs_local').checked ? document.getElementById('inp_packs').value.trim() : '',
      download_missing: document.getElementById('rad_packs_server').checked
    })
  });
  pollStatus();
}
function syncOpts() {
  const isLocal = document.getElementById('rad_packs_local').checked;
  document.getElementById('local_packs_wrap').classList.toggle('hidden', !isLocal);
  document.getElementById('box_mode_server').style.borderColor = isLocal ? '' : 'var(--gold)';
  document.getElementById('box_mode_local').style.borderColor = isLocal ? 'var(--gold)' : '';
  const sd = document.getElementById('chk_sd').checked;
  const cia = document.getElementById('chk_cia').checked;
  const full = document.getElementById('chk_cia_full');
  const box = document.getElementById('box_cia_full');
  if (!cia) {
    full.disabled = true;
    box.style.opacity = '0.45';
  } else if (!sd) {
    full.checked = true;
    full.disabled = true;
    box.style.opacity = '0.85';
  } else {
    full.disabled = false;
    box.style.opacity = '1';
  }
}
async function startBuild() {
  const src = document.getElementById('inp_apk').value.trim();
  if (!src) { showAlert('err', T('no_apk')); return; }
  const bsd = document.getElementById('chk_sd').checked;
  const bcia = document.getElementById('chk_cia').checked;
  if (!bsd && !bcia) { showAlert('err', T('no_out_opts')); return; }
  showAlert('', '');
  const isLocal = document.getElementById('rad_packs_local').checked;
  await fetch('/api/build', {
    method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({
      source: src,
      packs: isLocal ? document.getElementById('inp_packs').value.trim() : '',
      out: document.getElementById('inp_out').value.trim(),
      build_sd: bsd,
      build_cia: bcia,
      cia_embed_data: document.getElementById('chk_cia_full').checked,
      download_missing: !isLocal,
      jobs: parseInt(document.getElementById('rng_jobs').value, 10)
    })
  });
  pollStatus();
}
async function pollStatus() {
  try {
    const r = await fetch('/api/status');
    const s = await r.json();
    busy = !!s.running;
    document.getElementById('btn_start').disabled = busy;
    document.getElementById('btn_verify').disabled = busy;
    document.getElementById('btn_open').disabled = !s.can_open;
    document.getElementById('bar_fill').style.width = (s.pct || 0) + '%';
    const st = document.getElementById('status_text');
    st.className = 'status-text' + (s.state === 'ok' ? ' ok' : s.state === 'err' ? ' err' : '');
    if (s.status) st.textContent = s.status;
    const mm = String(Math.floor((s.elapsed || 0) / 60)).padStart(2, '0');
    const ss = String((s.elapsed || 0) % 60).padStart(2, '0');
    document.getElementById('timer_text').textContent = (s.elapsed > 0 ? mm + ':' + ss + ' · ' : '') + (s.pct || 0) + '%';
    if (s.logs && s.logs.length !== lastLogLen) {
      lastLogLen = s.logs.length;
      const box = document.getElementById('log_box');
      box.textContent = s.logs.join('\n');
      box.scrollTop = box.scrollHeight;
    }
    if (s.alert_kind && s.alert_msg) showAlert(s.alert_kind, s.alert_msg);
  } catch (e) {}
}
async function init() {
  const r = await fetch('/api/info');
  const info = await r.json();
  lang = info.lang || 'en';
  document.getElementById('meta_os').textContent = info.os;
  const mt = document.getElementById('meta_tools');
  mt.textContent = info.tools;
  if (!info.tools_ok) mt.classList.remove('ok');
  document.getElementById('inp_out').value = info.default_out;
  const rng = document.getElementById('rng_jobs');
  rng.max = info.max_cpu;
  rng.value = info.default_jobs;
  applyLang();
  syncOpts();
  setInterval(pollStatus, 400);
}
init();
</script>
</body>
</html>
"""


def launch_web_gui():
    import time as _time
    import webbrowser
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    max_cpu = max(1, os.cpu_count() or 4)
    default_jobs = max(1, min(8, max_cpu - 1))
    default_out = str(Path.home() / 'Desktop' / 'ShadowFight2_3DS')
    default_lang = _default_ui_lang()
    try:
        root_probe = locate_project_root()
        mk, bt, dz = locate_3ds_tools(root_probe)
        tools_ok = bool(mk and bt)
        tools_str = 'makerom + bannertool' + (' + dzip-cli OK' if dz else ' OK') if tools_ok else 'SD only (no makerom/bannertool)'
    except Exception:
        tools_ok = False
        tools_str = '?'

    state_lock = threading.Lock()
    state = dict(running=False, pct=0, status='', state='idle', logs=[], start_ts=0.0, elapsed=0,
                 can_open=False, alert_kind='', alert_msg='')

    def log_cb(msg, pct=None):
        with state_lock:
            state['logs'].append(str(msg))
            if pct is not None:
                state['pct'] = int(pct)
                state['status'] = f'[{int(pct)}%] {msg}'
            else:
                state['status'] = str(msg)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _send_json(self, obj, code=200):
            data = json.dumps(obj).encode('utf-8')
            self.send_response(code)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _read_json(self):
            n = int(self.headers.get('Content-Length', '0') or '0')
            return json.loads(self.rfile.read(n).decode('utf-8')) if n > 0 else {}

        def do_GET(self):
            if self.path == '/' or self.path.startswith('/?'):
                data = _WEB_GUI_HTML.encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if self.path == '/api/info':
                self._send_json(dict(
                    lang=default_lang,
                    os=f'{platform.system()} {platform.machine()} · Python {platform.python_version()}',
                    tools=tools_str,
                    tools_ok=tools_ok,
                    max_cpu=max_cpu,
                    default_jobs=default_jobs,
                    default_out=default_out,
                ))
                return
            if self.path == '/api/status':
                with state_lock:
                    cur = dict(state)
                    if cur['running'] and cur['start_ts']:
                        cur['elapsed'] = int(_time.monotonic() - cur['start_ts'])
                self._send_json(cur)
                return
            self.send_response(404)
            self.end_headers()

        def do_POST(self):
            body = self._read_json()
            if self.path == '/api/pick':
                p = _native_pick_path(body.get('mode', 'file'), body.get('title', 'Select'))
                self._send_json(dict(path=p))
                return
            if self.path == '/api/open':
                p = body.get('path', '').strip() or default_out
                _open_folder_in_os(p)
                self._send_json(dict(ok=True))
                return
            if self.path == '/api/verify':
                with state_lock:
                    if state['running']:
                        self._send_json(dict(ok=False), 409)
                        return
                    state.update(running=True, pct=5, status='Verifying APK…', state='running',
                                 logs=[], start_ts=_time.monotonic(), elapsed=0, alert_kind='', alert_msg='')
                src = body.get('source', '').strip()
                packs = body.get('packs', '').strip() or None
                dl_missing = bool(body.get('download_missing', True))

                def worker():
                    try:
                        with tempfile.TemporaryDirectory(prefix='sf2-verify-') as td:
                            verify_and_stage_input(src, packs, td, lambda m: log_cb(m), download_missing=dl_missing)
                        with state_lock:
                            state['pct'] = 100
                            state['state'] = 'ok'
                            state['status'] = 'OK: Shadow Fight 2 1.9.38 (versionCode 1000109)'
                            state['logs'].append('VERIFICATION PASS: Shadow Fight 2 1.9.38 (1000109)')
                            state['alert_kind'] = 'ok'
                            state['alert_msg'] = 'Verified: Shadow Fight 2 1.9.38 (versionCode 1000109) + .dz packs OK!'
                    except Exception as e:
                        with state_lock:
                            state['state'] = 'err'
                            state['status'] = f'ERROR: {e}'
                            state['logs'].append(f'ERROR: {e}')
                            state['alert_kind'] = 'err'
                            state['alert_msg'] = str(e)
                    finally:
                        with state_lock:
                            state['elapsed'] = int(_time.monotonic() - state['start_ts'])
                            state['running'] = False

                threading.Thread(target=worker, daemon=True).start()
                self._send_json(dict(ok=True))
                return
            if self.path == '/api/build':
                with state_lock:
                    if state['running']:
                        self._send_json(dict(ok=False), 409)
                        return
                    state.update(running=True, pct=2, status='Starting build…', state='running',
                                 logs=[], start_ts=_time.monotonic(), elapsed=0,
                                 can_open=False, alert_kind='', alert_msg='')
                src = body.get('source', '').strip()
                packs = body.get('packs', '').strip() or None
                out_dir = body.get('out', '').strip() or default_out
                build_sd = bool(body.get('build_sd', True))
                build_cia = bool(body.get('build_cia', True))
                cia_embed = body.get('cia_embed_data', None)
                if cia_embed is not None:
                    cia_embed = bool(cia_embed)
                jobs = int(body.get('jobs', default_jobs) or default_jobs)
                dl_missing = bool(body.get('download_missing', True))

                def worker():
                    try:
                        run_extraction(src, out_dir, extra_packs=packs,
                                       build_sd=build_sd, build_cia=build_cia,
                                       cia_embed_data=cia_embed,
                                       jobs=jobs, download_missing=dl_missing, progress_cb=log_cb)
                        with state_lock:
                            state['pct'] = 100
                            state['state'] = 'ok'
                            state['can_open'] = True
                            state['alert_kind'] = 'ok'
                            state['alert_msg'] = f'Done! Files saved to: {out_dir}'
                    except Exception as e:
                        with state_lock:
                            state['state'] = 'err'
                            state['status'] = f'ERROR: {e}'
                            state['logs'].append(f'ERROR: {e}')
                            state['alert_kind'] = 'err'
                            state['alert_msg'] = str(e)
                    finally:
                        with state_lock:
                            state['elapsed'] = int(_time.monotonic() - state['start_ts'])
                            state['running'] = False

                threading.Thread(target=worker, daemon=True).start()
                self._send_json(dict(ok=True))
                return
            self.send_response(404)
            self.end_headers()

    srv = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    port = srv.server_address[1]
    url = f'http://127.0.0.1:{port}/'
    print(f'Shadow Fight 2 (1.9.38) 3DS Builder UI -> {url}', flush=True)
    print('Press Ctrl+C to stop.', flush=True)
    threading.Timer(0.25, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


def launch_gui():
    launch_web_gui()


_UI_STRINGS = {
    'ru': dict(
        title='Shadow Fight 2 (1.9.38) — Конвертер для Nintendo 3DS',
        subtitle='',
        sec_files='1. Исходные файлы',
        lbl_apk='APK 1.9.38 (или папка):',
        lbl_packs='Папка с .dz / OBB:',
        lbl_out='Куда сохранить:',
        btn_file='Выбрать APK…',
        btn_dir='Папка…',
        btn_verify='Проверить APK',
        sec_opts='2. Что собрать и скорость',
        chk_sd='Папка для SD-карты (.3dsx)',
        chk_cia='Установочный .cia на главный экран',
        lbl_jobs='Потоков CPU (ускорение):',
        sec_prog='3. Ход работы',
        ready='Выберите ваш APK Shadow Fight 2 1.9.38 и нажмите «Собрать для 3DS».',
        btn_start='Собрать для 3DS',
        btn_open='Открыть папку',
        btn_log_hide='Скрыть журнал',
        btn_log_show='Показать журнал',
        warn_title='Не выбран файл',
        warn_no_apk='Укажите ваш файл APK Shadow Fight 2 1.9.38 (или распакованную папку).',
        verifying='Проверка версии APK и контрольных сумм…',
        verify_ok_title='APK подтверждён',
        verify_ok='Всё отлично! Найден официальный Shadow Fight 2 1.9.38 (versionCode 1000109) и все нужные .dz-паки.',
        done_title='Готово!',
        done_msg='Файлы для Nintendo 3DS успешно собраны в:\n{out}\n\nСкопируйте содержимое sd_card/ в корень SD-карты или установите ShadowFight2.cia через FBI.',
        err_title='Ошибка проверки / сборки',
        elapsed='Прошло: {mm:02d}:{ss:02d}',
        plat_info='Платформа: {os} · Инструменты 3DS: {tools}',
    ),
    'en': dict(
        title='Shadow Fight 2 (1.9.38) — Nintendo 3DS Extractor & Builder',
        subtitle='',
        sec_files='1. Source Files',
        lbl_apk='APK 1.9.38 (or folder):',
        lbl_packs='Extra .dz packs / OBB:',
        lbl_out='Output folder:',
        btn_file='Select APK…',
        btn_dir='Folder…',
        btn_verify='Verify APK',
        sec_opts='2. Output & Speed Options',
        chk_sd='SD Card folder (.3dsx)',
        chk_cia='HOME Menu installer (.cia)',
        lbl_jobs='CPU workers (faster):',
        sec_prog='3. Progress',
        ready='Select your Shadow Fight 2 1.9.38 APK and click "Build for 3DS".',
        btn_start='Build for 3DS',
        btn_open='Open Output Folder',
        btn_log_hide='Hide Log',
        btn_log_show='Show Log',
        warn_title='Missing Input',
        warn_no_apk='Please select your Shadow Fight 2 1.9.38 APK (or unpacked folder).',
        verifying='Verifying APK manifest & SHA-256 checksums…',
        verify_ok_title='APK Verified',
        verify_ok='Valid Shadow Fight 2 1.9.38 (versionCode 1000109) APK and required .dz packs confirmed!',
        done_title='Build Complete!',
        done_msg='Nintendo 3DS files created in:\n{out}\n\nCopy sd_card/ to your 3DS SD card root or install ShadowFight2.cia via FBI.',
        err_title='Verification / Build Failed',
        elapsed='Elapsed: {mm:02d}:{ss:02d}',
        plat_info='Host: {os} · 3DS tools: {tools}',
    ),
}


def launch_tk_gui():
    import time as _time
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    lang = [_default_ui_lang()]
    T = lambda k: _UI_STRINGS[lang[0]][k]

    win = tk.Tk()
    win.title(T('title'))
    win.geometry('740x610')
    win.minsize(680, 520)

    style = ttk.Style(win)
    try:
        if platform.system() == 'Darwin':
            style.theme_use('aqua')
        elif 'clam' in style.theme_names():
            style.theme_use('clam')
    except Exception:
        pass

    # Styled Shadow Fight 2 header banner (dark charcoal + warm parchment gold + crimson accent bar)
    hdr = tk.Frame(win, bg='#1b1714', padx=16, pady=12)
    hdr.pack(fill='x')
    hdr_top = tk.Frame(hdr, bg='#1b1714')
    hdr_top.pack(fill='x')
    lbl_title = tk.Label(hdr_top, text='SHADOW FIGHT 2  ·  3DS BUILDER', fg='#f4dfb0', bg='#1b1714', font=('TkDefaultFont', 15, 'bold'))
    lbl_title.pack(side='left')
    btn_lang = tk.Button(hdr_top, text='EN' if lang[0] == 'ru' else 'RU', bg='#342a22', fg='#f4dfb0', relief='flat', padx=10, pady=2)
    btn_lang.pack(side='right')
    lbl_sub = tk.Label(hdr, text=T('subtitle'), fg='#c9b794', bg='#1b1714', font=('TkDefaultFont', 10))
    lbl_sub.pack(anchor='w', pady=(3, 0))
    tk.Frame(win, bg='#b52520', height=3).pack(fill='x')

    body = ttk.Frame(win, padding=14)
    body.pack(fill='both', expand=True)

    src_var = tk.StringVar()
    packs_var = tk.StringVar()
    out_var = tk.StringVar(value=str(Path.home() / 'Desktop' / 'ShadowFight2_3DS'))
    sd_var = tk.BooleanVar(value=True)
    cia_var = tk.BooleanVar(value=True)
    max_cpu = max(1, os.cpu_count() or 4)
    jobs_var = tk.IntVar(value=max(1, min(8, max_cpu - 1)))

    # Card 1: Source files
    f_files = ttk.LabelFrame(body, text=T('sec_files'), padding=10)
    f_files.pack(fill='x', pady=(0, 8))

    labels_to_update = []
    buttons_to_update = []

    def add_path_row(parent, lbl_key, var, allow_file=True, is_dir=False):
        r = ttk.Frame(parent)
        r.pack(fill='x', pady=3)
        l = ttk.Label(r, text=T(lbl_key), width=23)
        l.pack(side='left')
        labels_to_update.append((l, lbl_key))
        ttk.Entry(r, textvariable=var).pack(side='left', fill='x', expand=True, padx=4)
        if allow_file and not is_dir:
            def pick_f():
                p = filedialog.askopenfilename(filetypes=[('Android APK / XAPK / OBB', '*.apk *.xapk *.zip *.obb'), ('All files', '*.*')])
                if p:
                    var.set(p)
            bf = ttk.Button(r, text=T('btn_file'), command=pick_f)
            bf.pack(side='left', padx=(0, 4))
            buttons_to_update.append((bf, 'btn_file'))
        def pick_d():
            p = filedialog.askdirectory()
            if p:
                var.set(p)
        bd = ttk.Button(r, text=T('btn_dir'), command=pick_d)
        bd.pack(side='left')
        buttons_to_update.append((bd, 'btn_dir'))

    add_path_row(f_files, 'lbl_apk', src_var, allow_file=True)
    add_path_row(f_files, 'lbl_packs', packs_var, allow_file=True)
    add_path_row(f_files, 'lbl_out', out_var, allow_file=False, is_dir=True)

    # Card 2: Options & CPU speedup
    f_opts = ttk.LabelFrame(body, text=T('sec_opts'), padding=10)
    f_opts.pack(fill='x', pady=(0, 8))
    chk_sd = ttk.Checkbutton(f_opts, text=T('chk_sd'), variable=sd_var)
    chk_sd.pack(anchor='w')
    chk_cia = ttk.Checkbutton(f_opts, text=T('chk_cia'), variable=cia_var)
    chk_cia.pack(anchor='w', pady=(2, 6))
    r_cpu = ttk.Frame(f_opts)
    r_cpu.pack(fill='x')
    lbl_jobs = ttk.Label(r_cpu, text=T('lbl_jobs'))
    lbl_jobs.pack(side='left')
    ttk.Spinbox(r_cpu, from_=1, to=max_cpu, textvariable=jobs_var, width=5).pack(side='left', padx=(8, 12))
    try:
        root_probe = locate_project_root()
        mk, bt, _ = locate_3ds_tools(root_probe)
        tools_ok = 'makerom + bannertool OK' if (mk and bt) else 'SD only (no makerom/bannertool)'
    except Exception:
        tools_ok = '?'
    lbl_plat = ttk.Label(r_cpu, text=T('plat_info').format(os=f'{platform.system()} {platform.machine()}', tools=tools_ok))
    lbl_plat.pack(side='right')

    # Card 3: Progress & Log
    f_prog = ttk.LabelFrame(body, text=T('sec_prog'), padding=10)
    f_prog.pack(fill='both', expand=True, pady=(0, 8))
    top_p = ttk.Frame(f_prog)
    top_p.pack(fill='x')
    status_var = tk.StringVar(value=T('ready'))
    lbl_status = ttk.Label(top_p, textvariable=status_var, font=('TkDefaultFont', 10, 'bold'))
    lbl_status.pack(side='left', fill='x', expand=True)
    time_var = tk.StringVar(value='')
    ttk.Label(top_p, textvariable=time_var).pack(side='right')

    pbar = ttk.Progressbar(f_prog, mode='determinate', maximum=100)
    pbar.pack(fill='x', pady=(6, 6))

    log_wrap = ttk.Frame(f_prog)
    log_wrap.pack(fill='both', expand=True)
    log_box = tk.Text(log_wrap, height=10, state='disabled', wrap='word', bg='#151311', fg='#e8dfd0', font=('Courier', 10))
    sb = ttk.Scrollbar(log_wrap, orient='vertical', command=log_box.yview)
    log_box.configure(yscrollcommand=sb.set)
    log_box.pack(side='left', fill='both', expand=True)
    sb.pack(side='right', fill='y')

    # Bottom action bar
    bar = ttk.Frame(body)
    bar.pack(fill='x')
    log_visible = [True]

    def toggle_log():
        if log_visible[0]:
            log_wrap.pack_forget()
            btn_toggle.configure(text=T('btn_log_show'))
        else:
            log_wrap.pack(fill='both', expand=True)
            btn_toggle.configure(text=T('btn_log_hide'))
        log_visible[0] = not log_visible[0]

    btn_toggle = ttk.Button(bar, text=T('btn_log_hide'), command=toggle_log)
    btn_toggle.pack(side='left')
    btn_verify = ttk.Button(bar, text=T('btn_verify'))
    btn_verify.pack(side='left', padx=(8, 0))
    btn_open = ttk.Button(bar, text=T('btn_open'), state='disabled', command=lambda: _open_folder_in_os(out_var.get().strip()))
    btn_open.pack(side='right', padx=(8, 0))
    btn_start = ttk.Button(bar, text=T('btn_start'))
    btn_start.pack(side='right')

    def refresh_language():
        win.title(T('title'))
        lbl_sub.configure(text=T('subtitle'))
        btn_lang.configure(text='EN' if lang[0] == 'ru' else 'RU')
        f_files.configure(text=T('sec_files'))
        f_opts.configure(text=T('sec_opts'))
        f_prog.configure(text=T('sec_prog'))
        chk_sd.configure(text=T('chk_sd'))
        chk_cia.configure(text=T('chk_cia'))
        lbl_jobs.configure(text=T('lbl_jobs'))
        lbl_plat.configure(text=T('plat_info').format(os=f'{platform.system()} {platform.machine()}', tools=tools_ok))
        for l, k in labels_to_update:
            l.configure(text=T(k))
        for b, k in buttons_to_update:
            b.configure(text=T(k))
        btn_verify.configure(text=T('btn_verify'))
        btn_start.configure(text=T('btn_start'))
        btn_open.configure(text=T('btn_open'))
        btn_toggle.configure(text=T('btn_log_hide') if log_visible[0] else T('btn_log_show'))
        if pbar['value'] == 0:
            status_var.set(T('ready'))

    def switch_lang():
        lang[0] = 'en' if lang[0] == 'ru' else 'ru'
        refresh_language()

    btn_lang.configure(command=switch_lang)

    running = [False]
    start_ts = [0.0]

    def tick_timer():
        if running[0]:
            dt = int(_time.monotonic() - start_ts[0])
            time_var.set(T('elapsed').format(mm=dt // 60, ss=dt % 60))
            win.after(500, tick_timer)

    def append_log(msg, pct=None):
        def _ui():
            if pct is not None:
                pbar['value'] = pct
                status_var.set(f'[{pct}%] {msg}')
            log_box.configure(state='normal')
            log_box.insert('end', msg + '\n')
            log_box.see('end')
            log_box.configure(state='disabled')
        win.after(0, _ui)

    def set_busy(busy):
        running[0] = busy
        st = 'disabled' if busy else 'normal'
        btn_start.configure(state=st)
        btn_verify.configure(state=st)
        if busy:
            start_ts[0] = _time.monotonic()
            tick_timer()

    def do_verify():
        if not src_var.get().strip():
            messagebox.showwarning(T('warn_title'), T('warn_no_apk'))
            return
        set_busy(True)
        status_var.set(T('verifying'))
        def worker():
            try:
                with tempfile.TemporaryDirectory(prefix='sf2-verify-') as td:
                    verify_and_stage_input(src_var.get().strip(), packs_var.get().strip() or None, td, lambda m: append_log(m))
                append_log('VERIFICATION PASS: Shadow Fight 2 1.9.38 (1000109)', 100)
                win.after(0, lambda: messagebox.showinfo(T('verify_ok_title'), T('verify_ok')))
            except Exception as e:
                append_log(f'ERROR: {e}')
                win.after(0, lambda: messagebox.showerror(T('err_title'), str(e)))
            finally:
                win.after(0, lambda: set_busy(False))
        threading.Thread(target=worker, daemon=True).start()

    def do_start():
        if not src_var.get().strip():
            messagebox.showwarning(T('warn_title'), T('warn_no_apk'))
            return
        set_busy(True)
        btn_open.configure(state='disabled')
        pbar['value'] = 0
        def worker():
            try:
                run_extraction(
                    src_var.get().strip(), out_var.get().strip(),
                    extra_packs=packs_var.get().strip() or None,
                    build_sd=sd_var.get(), build_cia=cia_var.get(),
                    jobs=jobs_var.get(), progress_cb=append_log,
                )
                def on_ok():
                    btn_open.configure(state='normal')
                    messagebox.showinfo(T('done_title'), T('done_msg').format(out=out_var.get().strip()))
                win.after(0, on_ok)
            except Exception as e:
                append_log(f'ERROR: {e}')
                win.after(0, lambda: messagebox.showerror(T('err_title'), str(e)))
            finally:
                win.after(0, lambda: set_busy(False))
        threading.Thread(target=worker, daemon=True).start()

    btn_verify.configure(command=do_verify)
    btn_start.configure(command=do_start)
    win.mainloop()


def main():
    if len(sys.argv) == 1 or (len(sys.argv) == 2 and sys.argv[1] == '--gui'):
        launch_web_gui()
        return
    if len(sys.argv) == 2 and sys.argv[1] == '--tk':
        launch_tk_gui()
        return
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('source', help='Path to Shadow Fight 2 1.9.38 APK (versionCode 1000109) or unpacked folder')
    ap.add_argument('--packs', default=None, help='Optional separate OBB or folder containing ZONE_*.dz / MODELS.dz packs')
    ap.add_argument('--out', required=True, help='Output directory for sd_card/ and ShadowFight2.cia')
    ap.add_argument('--jobs', type=int, default=None, help='Number of parallel CPU workers (default: cpu_count - 1, max 8)')
    ap.add_argument('--no-sd', action='store_true', help='Skip SD card folder output (auto-embeds RomFS into .cia)')
    ap.add_argument('--no-cia', action='store_true', help='Skip .cia packaging')
    ap.add_argument('--cia-full', action='store_true', help='Embed all game data inside ShadowFight2.cia (~280 MB all-in-one)')
    ap.add_argument('--no-download', action='store_true', help='Disable auto-downloading missing .dz packs from Nekki servers')
    ap.add_argument('--mirror-url', default=None, help='Optional base URL for a user-supplied mirror hosting the original 1.9.38 .dz packs')
    ap.add_argument('--packs-xml', default=None, help='Optional path to a user-supplied packs.xml with .dz download URLs')
    ap.add_argument('--cache-dir', default=None, help='Optional cache directory for downloaded .dz packs')
    ap.add_argument('--verify-only', action='store_true', help='Only validate APK/folder version and checksums, then exit')
    args = ap.parse_args()
    try:
        if args.verify_only:
            with tempfile.TemporaryDirectory(prefix='sf2-verify-') as td:
                verify_and_stage_input(
                    args.source, args.packs, td, lambda m: print(m, flush=True),
                    download_missing=not args.no_download, mirror_url=args.mirror_url,
                    packs_xml_path=args.packs_xml, cache_dir=args.cache_dir,
                )
            print('VERIFICATION PASS: valid Shadow Fight 2 1.9.38 (1000109) input.')
            return
        res = run_extraction(args.source, args.out, extra_packs=args.packs,
                             build_sd=not args.no_sd, build_cia=not args.no_cia,
                             cia_embed_data=(True if args.cia_full else None), jobs=args.jobs,
                             download_missing=not args.no_download, mirror_url=args.mirror_url,
                             packs_xml_path=args.packs_xml, cache_dir=args.cache_dir)
        print(json.dumps(res, indent=2))
    except ExtractorError as e:
        print(f'ERROR: {e}', file=sys.stderr)
        sys.exit(2)


if __name__ == '__main__':
    main()
