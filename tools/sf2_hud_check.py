"""Shared plumbing of the HUD verifiers: host library, ARM11 calls, sanitizer, report."""
import argparse
import ctypes as C
import json
import subprocess

from unicorn.arm_const import UC_ARM_REG_S0, UC_ARM_REG_S1, UC_ARM_REG_S2, UC_ARM_REG_S3, UC_ARM_REG_S4, UC_ARM_REG_S5

from sf2_recovery import ROOT, INPUT, Arm11Reader, sha256, temp_path
from sf2_fight_hud_oracle import bits

FLAGS = ['clang', '-std=c11', '-Wall', '-Wextra', '-Werror', '-Wconversion', '-ffp-contract=off', '-I', str(ROOT / 'engine/include')]
BOUNDARY = ['heap new/malloc/free/realloc', '__cxa_guard_acquire/release, atexit', 'CCFileUtils 0x4a05c730, 0x4a05e650 (genuine bytes), '
            'path search 0x4a1ff2a4', 'textures 0x4a11a834, 0x4a11aef8 (real PNG sizes, no pixels)', 'shader programs 0x4a100590',
            'vertex buffers 0x4a721844, 0x4a7215d8, 0x4a721600, 0x4a1013d8', 's3eDeviceRegister 0x4a000fc8',
            'localization 0x4a2242bc', 'font record 0x4a21dfc0 (row of localization.xml)']


class Arm11:
    """The compiled C inside an ARM11 ELF; float arguments follow the ABI of that ELF."""
    BASE = 0x10400000

    def __init__(self, elf, hard):
        self.m, self.hard = Arm11Reader(elf), hard

    def call(self, name, *args):
        words, floats = [], []
        for a in args:
            if not isinstance(a, float):
                words.append(a)
            elif self.hard:
                floats.append(bits(a))
            else:
                words.append(bits(a))
        if len(floats) > 6:
            raise ValueError('more float arguments than registers')
        for reg, value in zip((UC_ARM_REG_S0, UC_ARM_REG_S1, UC_ARM_REG_S2, UC_ARM_REG_S3, UC_ARM_REG_S4, UC_ARM_REG_S5), floats):
            self.m.reg32_write(reg, value)
        return self.m.call(self.m.symbols[name], *words)

    def call_float(self, name, *args):
        """As call, for a function that returns a float in s0 (hardfp)."""
        self.call(name, *args)
        return self.m.reg32_read(UC_ARM_REG_S0)

    def fill(self, address, size):
        self.m.uc.mem_write(address - 8, b'\xa5' * (size + 16))

    def read(self, address, size):
        raw = bytes(self.m.uc.mem_read(address - 8, size + 16))
        if raw[:8] + raw[-8:] != b'\xa5' * 16:
            raise RuntimeError('ARM11 canary changed')
        return raw[8:-8]

    def write(self, address, data):
        self.m.uc.mem_write(address, data)


class Check:
    def __init__(self, stem, doc, extra=()):
        """extra: other engine modules the verifier calls on the host."""
        ap = argparse.ArgumentParser(description=doc)
        ap.add_argument('--hard-float', action='store_true')
        ap.add_argument('--application', action='store_true')
        ap.add_argument('--report-name')
        self.args = ap.parse_args()
        self.stem, self.hard = stem, self.args.hard_float or self.args.application
        self.module = stem.replace('-', '_')
        self.source = ROOT / f'engine/src/{self.module}.c'
        self.extra = extra
        so = temp_path(f'libsf2-{stem}.so')
        subprocess.run(FLAGS + ['-O2', '-shared', '-fPIC', str(self.source), *(str(ROOT / f'engine/src/{m}.c') for m in extra),
                                '-o', str(so)], check=True)
        self.lib = C.CDLL(str(so))
        self.elf = ROOT / ('build/fighter-preview/sf2-fighter-preview.elf' if self.args.application else
                           'build/recovery/armv6k/' + ('sf2-engine-hardfp.elf' if self.hard else 'sf2-animation-armv6k.elf'))
        self.arm = Arm11(self.elf, self.hard)
        self.pending = None

    def same(self, host, arm11, what):
        """Host and ARM11 must agree. The difference is raised by settle(), after the
        comparison with the original, so that names the real cause when both differ."""
        if host != arm11 and not self.pending:
            self.pending = f'ARM11 {what} differs from the host: {arm11} {host}'

    def settle(self):
        if self.pending:
            raise RuntimeError(self.pending)

    def sanitize(self):
        out = temp_path(f'test-{self.stem}-sanitize')
        subprocess.run(FLAGS + ['-O1', '-g', '-fsanitize=address,undefined', '-fno-omit-frame-pointer', str(self.source),
                                *(str(ROOT / f'engine/src/{m}.c') for m in self.extra), str(ROOT / f'engine/tests/test_{self.module}.c'), '-o', str(out)], check=True)
        return subprocess.check_output([str(out)], text=True).strip()

    def report(self, digest, entries, layouts, limitations, **measured):
        self.settle()
        paths = [f'engine/src/{self.module}.c', f'engine/include/sf2/{self.module}.h', f'engine/tests/test_{self.module}.c',
                 'tools/sf2_fight_hud_oracle.py', 'tools/sf2_hud_check.py', f'tools/verify-{self.stem}.py']
        paths += [p for m in self.extra for p in (f'engine/src/{m}.c', f'engine/include/sf2/{m}.h')]
        report = dict(
            status='pass', hard_float=self.hard, application_elf=self.args.application,
            original_sha256=sha256((INPUT / 'ShadowFight2.elf').read_bytes()),
            artifact=self.elf.relative_to(ROOT).as_posix(), artifact_sha256=sha256(self.elf.read_bytes()),
            implementation_sha256={p: sha256((ROOT / p).read_bytes()) for p in paths}, **measured,
            original_entries=entries, service_boundary=BOUNDARY, portable_arm32_layouts=layouts,
            sanitizer_run=self.sanitize(), result_sha256=digest.hexdigest(), limitations=limitations)
        name = self.args.report_name or ('fighter-preview-' if self.args.application else '') + self.stem + (
            '-hardfp' if self.hard and not self.args.application else '') + '-validation.json'
        (ROOT / 'build/recovery' / name).write_text(json.dumps(report, indent=2) + '\n')
        print(f'PASS {self.stem}:', ', '.join(f'{k} {v}' for k, v in measured.items() if isinstance(v, (int, float))),
              '; digest', digest.hexdigest(), flush=True)
