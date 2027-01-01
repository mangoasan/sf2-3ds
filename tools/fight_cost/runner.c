/* Executes the ELF of bench.cpp on an emulated ARM11 MPCore (Unicorn) and counts: instructions, misses of both 16 KiB caches (4 ways, 32 bytes,
 * no second level: the Old 3DS), and waiting for results: one instruction a cycle in order, the latencies of the VFP11 and of loads. A model: It ranks functions; it is no console.
 * runner ELF ROMFS SAVE FIGHT FRAMES SEED KEEP EVERY MODE OUT      MODE 0: only the digests (fast), 1: counts */
#include <unicorn/unicorn.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define MISS_I 38
#define MISS_D 42
enum { TEXT = 0x00100000, TEXT_SIZE = 0x01000000 };
typedef struct { uint32_t type, offset, vaddr, paddr, filesz, memsz, flags, align; } Phdr;
typedef struct { uint32_t name, value, size; uint8_t info, other; uint16_t section; } Sym;
typedef struct { uint32_t name, type, flags, addr, offset, size, link, info, align, entsize; } Shdr;
static uint8_t *elf; static const char *names; static Sym *symbols; static unsigned symbol_count;
static const char *romfs, *save, *fight_name; static unsigned frames, seed, keep, every, mode, after;
static FILE *files[64]; static int code = -1;
static int32_t *entry_of, *owner_of;                      /* per word of the text: function that begins here / that holds it */
typedef struct { const char *name; uint32_t at; uint64_t self, whole, calls, instructions, missi, missd; uint32_t active; } Function;
static Function *functions; static unsigned function_count;
static uint32_t *words;                                    /* the text */
static uint64_t ready_f[33], ready_r[16], divider;         /* when a register has its value; [32]: the flags of the VFP */
static uint64_t cycles, instructions, missi, missd; static int counting;
static uint32_t icache[128][4], dcache[128][4]; static uint8_t inext[128], dnext[128];
static struct { int32_t f; uint32_t lr, sp; uint64_t begun; } stack[256]; static int depth;
static int32_t now = -1; static uint64_t *blocks;
static uint64_t frame_begun; static FILE *rows;
static int touch(uint32_t cache[128][4], uint8_t *next, uint32_t address) {
    const uint32_t line = address >> 5, set = line & 127u;
    for (int i = 0; i < 4; ++i) if (cache[set][i] == line + 1u) return 0;
    cache[set][next[set]++ & 3u] = line + 1u;
    return 1;
}
static uint64_t most(uint64_t a, uint64_t b) { return a > b ? a : b; }
static uint64_t have(unsigned r, unsigned two) { return two ? most(ready_f[r & 31u], ready_f[(r + 1u) & 31u]) : ready_f[r & 31u]; }
static void give(unsigned r, unsigned two, uint64_t at) { ready_f[r & 31u] = at; if (two) ready_f[(r + 1u) & 31u] = at; }
/* The time after this instruction, begun not before t. */
static uint64_t issue(uint32_t w, uint64_t t) {
    const unsigned two = w >> 8 & 1u;
    const unsigned d = two ? (w >> 12 & 15u) << 1 : (w >> 12 & 15u) << 1 | (w >> 22 & 1u), n = two ? (w >> 16 & 15u) << 1 : (w >> 16 & 15u) << 1 | (w >> 7 & 1u),
        m = two ? (w & 15u) << 1 : (w & 15u) << 1 | (w >> 5 & 1u);
    if (w >> 28 == 15u) return t + 1u;
    if ((w & 0x0f000e10u) == 0x0e000a00u) {
        const unsigned op = (w >> 21 & 4u) | (w >> 20 & 3u), slow = two ? 9u : 8u;
        if (op == 7u) {
            const unsigned what = w >> 16 & 15u;
            t = most(t, have(m, what == 8u ? 0u : two));
            if (what == 1u && (w >> 7 & 1u)) { t = most(t, divider); divider = t + (two ? 29u : 15u); give(d, two, t + (two ? 33u : 19u)); return t + 1u; }
            if (what == 4u || what == 5u) { t = most(t, have(d, two)); ready_f[32] = t + slow; return t + 1u; }
            give(d, two, t + (what < 2u ? 4u : slow));
            return t + 1u;
        }
        t = most(t, most(have(n, two), have(m, two)));
        if (op == 4u) { t = most(t, divider); divider = t + (two ? 29u : 15u); give(d, two, t + (two ? 33u : 19u)); return t + 1u; }
        if (op < 2u) t = most(t, have(d, two));
        give(d, two, t + slow);
        return t + (two && op < 3u ? 2u : 1u);
    }
    if ((w & 0x0fff0fffu) == 0x0ef10a10u) return most(t, ready_f[32]) + 1u;
    if ((w & 0x0f000e10u) == 0x0e000a10u) {
        if (w & 0x00100000u) { t = most(t, ready_f[n & 31u]); ready_r[w >> 12 & 15u] = t + 3u; } else { t = most(t, ready_r[w >> 12 & 15u]); give(n, 0u, t + 3u); }
        return t + 1u;
    }
    if ((w & 0x0e000e00u) == 0x0c000a00u) {
        const unsigned many = (w & 0x0f000000u) == 0x0d000000u && !(w & 0x00200000u) ? 1u + two : (w & 0xffu);
        t = most(t, ready_r[w >> 16 & 15u]);
        for (unsigned i = 0; i < many && i < 32u; ++i) { if (w & 0x00100000u) give(d + i, 0u, t + 4u + i / 2u); else t = most(t, most(have(d + i, 0u), 1u) - 1u); }
        return t + (many + 1u) / 2u;
    }
    if ((w & 0x0c000000u) == 0x04000000u) {
        t = most(t, ready_r[w >> 16 & 15u]); if (w & 0x02000000u) t = most(t, ready_r[w & 15u]);
        if (w & 0x00100000u) ready_r[w >> 12 & 15u] = t + 3u;
        return t + 1u;
    }
    if ((w & 0x0e000000u) == 0x08000000u) return most(t, ready_r[w >> 16 & 15u]) + 1u + (uint64_t)__builtin_popcount(w & 0xffffu) / 2u;
    if ((w & 0x0e000000u) == 0x0a000000u) return t + 2u;                                  /* a branch, guessed right or not */
    t = most(t, ready_r[w >> 16 & 15u]);
    if (!(w & 0x02000000u)) t = most(t, ready_r[w & 15u]);
    if ((w & 0x0e000090u) == 0x00000090u) { if ((w & 0x60u) || !(w & 0x01000000u)) ready_r[(w & 0x60u) ? w >> 12 & 15u : w >> 16 & 15u] = t + 3u; }
    return t + 1u;
}
static void on_block(uc_engine *uc, uint64_t address, uint32_t size, void *u) {
    (void)u;
    const uint32_t a = (uint32_t)address, w = (a - TEXT) >> 2;
    if (a < TEXT || a >= TEXT + TEXT_SIZE) return;
    uint32_t regs[2] = {0, 0};
    int32_t f = entry_of[w];
    if (depth || f >= 0) { int ids[2] = {UC_ARM_REG_SP, UC_ARM_REG_LR}; void *p[2] = {&regs[0], &regs[1]}; uc_reg_read_batch(uc, ids, p, 2); }
    while (depth && stack[depth - 1].lr == a && regs[0] >= stack[depth - 1].sp) {
        const int32_t g = stack[--depth].f;
        if (!--functions[g].active) functions[g].whole += cycles - stack[depth].begun;
    }
    if (f >= 0 && depth < 256) {
        stack[depth].f = f; stack[depth].lr = regs[1] & ~1u; stack[depth].sp = regs[0]; stack[depth].begun = cycles; ++depth;
        if (counting) ++functions[f].calls;
        ++functions[f].active;
    }
    now = owner_of[w];
    if (!counting) return;
    uint64_t c = cycles; unsigned m = 0;
    for (uint32_t i = 0; i < size / 4u; ++i) c = issue(words[w + i], c);
    c -= cycles;
    for (uint32_t l = a & ~31u; l < a + size; l += 32u) m += (unsigned)touch(icache, inext, l);
    instructions += size / 4u; missi += m; c += (uint64_t)m * MISS_I;
    cycles += c; blocks[w] += c;
    if (now >= 0) { functions[now].self += c; functions[now].instructions += size / 4u; functions[now].missi += m; }
}
static uint64_t dready[128][4], bus;                       /* when a line asked for by PLD is there; when the memory is free */
static int place(uint32_t address) { const uint32_t line = address >> 5, set = line & 127u; for (int i = 0; i < 4; ++i) if (dcache[set][i] == line + 1u) return i; return -1; }
static void wait_until(uint64_t at) {
    if (at <= cycles) return;
    if (now >= 0) functions[now].self += at - cycles;
    cycles = at;
}
static void on_memory(uc_engine *uc, uc_mem_type type, uint64_t address, int size, int64_t value, void *u) {
    (void)uc; (void)size; (void)value; (void)u; (void)type;
    if (!counting) return;
    const uint32_t set = (uint32_t)address >> 5 & 127u;
    if (!touch(dcache, dnext, (uint32_t)address)) { wait_until(dready[set][place((uint32_t)address)]); return; }
    ++missd; if (now >= 0) ++functions[now].missd;
    dready[set][place((uint32_t)address)] = 0;
    bus = most(bus, cycles) + MISS_D;
    wait_until(bus);
}
/* PLD: the line comes while the program goes on. */
static void on_ahead(uc_engine *uc, uint64_t at, uint32_t size, void *u) {
    (void)size; (void)u;
    if (!counting) return;
    const uint32_t w = words[((uint32_t)at - TEXT) / 4u]; uint32_t base, offset = w & 0xfffu;
    uc_reg_read(uc, (w >> 16 & 15u) == 13u ? UC_ARM_REG_SP : (w >> 16 & 15u) == 14u ? UC_ARM_REG_LR : UC_ARM_REG_R0 + (int)(w >> 16 & 15u), &base);
    if (w & 0x02000000u) { uc_reg_read(uc, (w & 15u) == 14u ? UC_ARM_REG_LR : UC_ARM_REG_R0 + (int)(w & 15u), &offset); offset <<= w >> 7 & 31u; }
    const uint32_t address = w & 0x00800000u ? base + offset : base - offset;
    if (!touch(dcache, dnext, address)) return;
    bus = most(bus, cycles) + MISS_D;
    dready[address >> 5 & 127u][place(address)] = bus;
}
static void text_at(uc_engine *uc, uint32_t at, char *out, unsigned size) {
    unsigned n = 0;
    while (n + 1 < size) { if (uc_mem_read(uc, at + n, out + n, 1) || !out[n]) break; ++n; }
    out[n] = 0;
}
static void on_call(uc_engine *uc, uint32_t number, void *u) {
    (void)number; (void)u;
    uint32_t pc, r[4], word = 0;
    uc_reg_read(uc, UC_ARM_REG_PC, &pc);
    for (int i = 0; i < 4; ++i) uc_reg_read(uc, UC_ARM_REG_R0 + i, &r[i]);
    uc_mem_read(uc, pc - 4u, &word, 4);
    char text[1024], path[2048];
    uint32_t out = 0;
    switch (word & 0xffffffu) {
    case 0x28: { static uint64_t tick = 268000000ull; tick += 4481136ull; r[1] = (uint32_t)(tick >> 32); out = (uint32_t)tick; uc_reg_write(uc, UC_ARM_REG_R1, &r[1]); break; }
    case 0xe0:
        text_at(uc, r[0], text, sizeof(text)); out = UINT32_MAX;
        if (!strncmp(text, "romfs:/", 7)) snprintf(path, sizeof(path), "%s/%s", romfs, text + 7);
        else if (!strcmp(text, "sdmc:/3ds/sf2/save.sf2") && *save) snprintf(path, sizeof(path), "%s", save);
        else break;
        if (getenv("TELL")) printf("open %s\n", path);
        for (uint32_t i = 0; i < 64; ++i) if (!files[i]) { files[i] = fopen(path, "rb"); if (files[i]) out = i; break; }
        break;
    case 0xe1: { void *b = malloc(r[2] + 1u); out = (uint32_t)fread(b, 1, r[2], files[r[0]]); uc_mem_write(uc, r[1], b, out); free(b); break; }
    case 0xe2: fseek(files[r[0]], (int32_t)r[1], (int)r[2]); out = (uint32_t)ftell(files[r[0]]); break;
    case 0xe3: fclose(files[r[0]]); files[r[0]] = NULL; break;
    case 0xe4: text_at(uc, r[0], text, sizeof(text)); puts(text); fflush(stdout); break;
    case 0xe5:
        if (r[0] == 3u && mode) {                                /* the loading is not counted, and it is fast without the hooks */
            static uc_hook h[2];
            uc_hook_add(uc, &h[0], UC_HOOK_BLOCK, (void *)on_block, NULL, 1, 0);
            uc_hook_add(uc, &h[1], UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, (void *)on_memory, NULL, 1, 0);
            { static uc_hook ahead[4096]; unsigned n = 0;
              for (uint32_t i = 0; i < TEXT_SIZE / 4u && n < 4096u; ++i) if ((words[i] & 0xfd70f000u) == 0xf550f000u)
                  uc_hook_add(uc, &ahead[n++], UC_HOOK_CODE, (void *)on_ahead, NULL, TEXT + i * 4u, TEXT + i * 4u); }
            uc_ctl_remove_cache(uc, TEXT, TEXT + TEXT_SIZE);
        }
        if (r[0] == 1u) { counting = mode != 0; frame_begun = cycles; }
        if (r[0] == 2u) { if (rows) fprintf(rows, "%llu %u\n", (unsigned long long)(cycles - frame_begun), r[1]); counting = 0; }
        break;
    case 0xe6:
        if (r[0] == 0u) uc_mem_write(uc, r[1], fight_name, strlen(fight_name) + 1u);
        else out = r[0] == 1u ? frames : r[0] == 2u ? seed : r[0] == 3u ? keep : r[0] == 5u ? after : every;
        break;
    case 0xe7: code = (int)r[0]; uc_emu_stop(uc); return;
    default: break;
    }
    uc_reg_write(uc, UC_ARM_REG_R0, &out);
}
static bool on_bad(uc_engine *uc, uc_mem_type type, uint64_t address, int size, int64_t value, void *u) {
    (void)size; (void)value; (void)u;
    uint32_t pc, lr; uc_reg_read(uc, UC_ARM_REG_PC, &pc); uc_reg_read(uc, UC_ARM_REG_LR, &lr);
    printf("bad memory %d at %08llx pc %08x lr %08x %s\n", type, (unsigned long long)address, pc, lr, pc >= TEXT && pc < TEXT + TEXT_SIZE && owner_of[(pc - TEXT) >> 2] >= 0 ? functions[owner_of[(pc - TEXT) >> 2]].name : "?");
    return false;
}
static int by_self(const void *a, const void *b) { const Function *x = a, *y = b; return x->self < y->self ? 1 : x->self > y->self ? -1 : 0; }
int main(int argc, char **argv) {
    if (argc != 12) return 2;
    romfs = argv[2]; save = argv[3]; fight_name = argv[4]; frames = (unsigned)atoi(argv[5]); seed = (unsigned)atoi(argv[6]); keep = (unsigned)atoi(argv[7]); every = (unsigned)atoi(argv[8]); mode = (unsigned)atoi(argv[9]); after = (unsigned)atoi(argv[11]);
    FILE *f = fopen(argv[1], "rb"); fseek(f, 0, SEEK_END); long n = ftell(f); rewind(f); elf = malloc((size_t)n); if (fread(elf, 1, (size_t)n, f) != (size_t)n) return 2; fclose(f);
    uc_engine *uc; uc_err e;
    if ((e = uc_open(UC_ARCH_ARM, UC_MODE_ARM, &uc))) { puts(uc_strerror(e)); return 2; }
    uc_ctl_set_cpu_model(uc, UC_CPU_ARM_11MPCORE);
    uc_mem_map(uc, TEXT, TEXT_SIZE, UC_PROT_ALL); uc_mem_map(uc, 0x08000000, 0x03000000, UC_PROT_ALL); uc_mem_map(uc, 0x14000000, 0x02000000, UC_PROT_ALL);
    uc_mem_map(uc, 0x1f000000, 0x00600000, UC_PROT_ALL); uc_mem_map(uc, 0x1ff80000, 0x2000, UC_PROT_ALL); uc_mem_map(uc, 0x0f000000, 0x00100000, UC_PROT_ALL);
    const uint32_t phoff = *(uint32_t *)(elf + 28), shoff = *(uint32_t *)(elf + 32); const uint16_t phnum = *(uint16_t *)(elf + 44), shnum = *(uint16_t *)(elf + 48);
    for (int i = 0; i < phnum; ++i) { Phdr *p = (Phdr *)(elf + phoff) + i; if (p->type == 1) uc_mem_write(uc, p->vaddr, elf + p->offset, p->filesz); }
    for (int i = 0; i < shnum; ++i) { Shdr *s = (Shdr *)(elf + shoff) + i; if (s->type == 2) { symbols = (Sym *)(elf + s->offset); symbol_count = s->size / 16u; names = (char *)elf + ((Shdr *)(elf + shoff) + s->link)->offset; } }
    entry_of = malloc(TEXT_SIZE); owner_of = malloc(TEXT_SIZE); blocks = calloc(TEXT_SIZE / 4u, 8);
    memset(entry_of, 255, TEXT_SIZE); memset(owner_of, 255, TEXT_SIZE);
    functions = calloc(symbol_count, sizeof(*functions)); uint32_t start = 0;
    for (unsigned i = 0; i < symbol_count; ++i) {
        const Sym *s = symbols + i; const char *name = names + s->name;
        if (!strcmp(name, "sf2_bench_start")) start = s->value;
        if ((s->info & 15u) != 2u || s->value < TEXT || s->value >= TEXT + TEXT_SIZE || (s->value & 1u) || entry_of[(s->value - TEXT) >> 2] >= 0) continue;
        functions[function_count].name = name; functions[function_count].at = s->value;
        entry_of[(s->value - TEXT) >> 2] = (int32_t)function_count;
        for (uint32_t w = 0; w < s->size / 4u || !w; ++w) owner_of[((s->value - TEXT) >> 2) + w] = (int32_t)function_count;
        ++function_count;
    }
    words = malloc(TEXT_SIZE); uc_mem_read(uc, TEXT, words, TEXT_SIZE);
    if (mode) rows = fopen(argv[10], "w");
    uint32_t v = 0x0f0f0000u; uc_reg_write(uc, UC_ARM_REG_SP, &v);
    v = 0x0f0ff000u; uc_reg_write(uc, UC_ARM_REG_C13_C0_3, &v);
    v = 0x00f00000u; uc_reg_write(uc, UC_ARM_REG_C1_C0_2, &v); v = 0x40000000u; uc_reg_write(uc, UC_ARM_REG_FPEXC, &v); v = 0x03c00010u; uc_reg_write(uc, UC_ARM_REG_FPSCR, &v);
    uc_hook h[2];
    uc_hook_add(uc, &h[0], UC_HOOK_INTR, (void *)on_call, NULL, 1, 0);
    uc_hook_add(uc, &h[1], UC_HOOK_MEM_INVALID, (void *)on_bad, NULL, 1, 0);
    e = uc_emu_start(uc, start, 0xfffffffc, getenv("SECONDS_MOST") ? strtoull(getenv("SECONDS_MOST"), NULL, 10) * 1000000ull : 0, 0);
    if (!e && code < 0) { puts("the time is over"); e = UC_ERR_HANDLE; }
    if (e) { uint32_t pc; uint32_t lr; uc_reg_read(uc, UC_ARM_REG_PC, &pc); uc_reg_read(uc, UC_ARM_REG_LR, &lr); printf("%s at %08x lr %08x %s\n", uc_strerror(e), pc, lr, pc >= TEXT && pc < TEXT + TEXT_SIZE && owner_of[(pc - TEXT) >> 2] >= 0 ? functions[owner_of[(pc - TEXT) >> 2]].name : "?"); }
    if (mode && rows) {
        fclose(rows);
        char path[1200]; snprintf(path, sizeof(path), "%s.functions", argv[10]); FILE *o = fopen(path, "w");
        fprintf(o, "# all %llu instructions %llu missi %llu missd %llu frames %u\n", (unsigned long long)cycles, (unsigned long long)instructions, (unsigned long long)missi, (unsigned long long)missd, frames);
        qsort(functions, function_count, sizeof(*functions), by_self);
        for (unsigned i = 0; i < function_count; ++i) { Function *g = functions + i; if (g->calls || g->self) fprintf(o, "%llu %llu %llu %llu %llu %llu %s\n", (unsigned long long)g->self, (unsigned long long)g->whole, (unsigned long long)g->calls, (unsigned long long)g->instructions, (unsigned long long)g->missi, (unsigned long long)g->missd, g->name); }
        fclose(o);
        snprintf(path, sizeof(path), "%s.blocks", argv[10]); o = fopen(path, "w");
        for (uint32_t i = 0; i < TEXT_SIZE / 4u; ++i) if (blocks[i] > cycles / 2000u) fprintf(o, "%llu %08x\n", (unsigned long long)blocks[i], TEXT + i * 4u);
        fclose(o);
    }
    return code < 0 ? 1 : code;
}
