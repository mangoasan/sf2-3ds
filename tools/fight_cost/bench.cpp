/* The fight of the application without a console: the same objects of the ARM11 build, the same files, no picture and no sound. Linked in
 * place of main.o by tools/measure-fight-cost.py and executed by runner.c, which counts instructions and cache misses of every function. */
#include <3ds.h>
#include <citro2d.h>
#include <sys/iosupport.h>
#include <fcntl.h>
#include "app.h"
#include "fight_screen.h"

/* ---- calls of the runner */
extern "C" {
int bench_open(const char *path);
int bench_read(int file, void *out, unsigned size);
int bench_seek(int file, int offset, int whence);
void bench_close(int file);
void bench_say(const char *text);
void bench_mark(unsigned what, unsigned value);             /* 1: a frame begins, 2: it ends, 3: measure from here on */
unsigned bench_option(unsigned which, char *text, unsigned size);
void bench_exit(int code);
}
__asm__(".text\n.arm\n"
        ".global bench_open\nbench_open: svc 0xe0\n bx lr\n.global bench_read\nbench_read: svc 0xe1\n bx lr\n.global bench_seek\nbench_seek: svc 0xe2\n bx lr\n"
        ".global bench_close\nbench_close: svc 0xe3\n bx lr\n.global bench_say\nbench_say: svc 0xe4\n bx lr\n.global bench_mark\nbench_mark: svc 0xe5\n bx lr\n"
        ".global bench_option\nbench_option: svc 0xe6\n bx lr\n.global bench_exit\nbench_exit: svc 0xe7\n b .\n");

static int file_open(struct _reent *r, void *st, const char *path, int, int) {
    const int f = bench_open(path);
    if (f < 0) { r->_errno = ENOENT; return -1; }
    *static_cast<int *>(st) = f;
    return 0;
}
static int file_close(struct _reent *, void *st) { bench_close(*static_cast<int *>(st)); return 0; }
static ssize_t file_read(struct _reent *, void *st, char *out, size_t n) { return bench_read(*static_cast<int *>(st), out, n); }
static off_t file_seek(struct _reent *, void *st, off_t to, int whence) { return bench_seek(*static_cast<int *>(st), static_cast<int>(to), whence); }
static int file_stat(struct _reent *, void *st, struct stat *s) {
    const int f = *static_cast<int *>(st), at = bench_seek(f, 0, SEEK_CUR);
    std::memset(s, 0, sizeof(*s));
    s->st_mode = S_IFREG;
    s->st_size = bench_seek(f, 0, SEEK_END);
    (void)bench_seek(f, at, SEEK_SET);
    return 0;
}

static devoptab_t files(const char *name) {
    devoptab_t d{};
    d.name = name;
    d.structSize = sizeof(int);
    d.open_r = file_open;
    d.close_r = file_close;
    d.read_r = file_read;
    d.seek_r = file_seek;
    d.fstat_r = file_stat;
    return d;
}

/* ---- what the console does */
static uint32_t frame_number = 0;
extern "C" {
extern char *fake_heap_start, *fake_heap_end;
extern unsigned long __malloc_max_total_mem;
extern u32 __ctru_heap, __ctru_heap_size, __ctru_linear_heap, __ctru_linear_heap_size;
u64 osGetTime(void) { return 3900000000000ull + frame_number * 17ull; }
struct _reent *__syscall_getreent(void) { return _impure_ptr; }        /* one thread, without the variables libctru keeps for it */
void C3D_FrameSync(void) {}
void C3D_SyncTextureCopy(u32 *from, u32, u32 *to, u32, u32 size, u32) { std::memcpy(to, from, size); }
u32 C3D_FrameCounter(int) { return frame_number; }
void __libc_init_array(void);
volatile int sf2_bench_unused;
}

static uint32_t option(unsigned which, char *text = nullptr, unsigned size = 0) { return bench_option(which, text, size); }
static void say(const char *format, ...) __attribute__((format(printf, 1, 2)));
static void say(const char *format, ...) {
    char line[512];
    va_list a;
    va_start(a, format);
    std::vsnprintf(line, sizeof(line), format, a);
    va_end(a);
    bench_say(line);
}

/* What the program gets on an Old 3DS: half of the 64 MB of an application without its own image, a little less than the console has. */
static constexpr u32 kHeap = 0x01f00000u;

static App app;
static FightScreen fight;

static uint32_t digest(uint32_t crc) {
    const auto &s = fight.arena.session;
    const auto add = [&](const void *p, size_t n) { crc = crc_update(crc, p, n); };
    for (unsigned i = 0; i < 2u; ++i) {
        const auto &f = s.fighters[i].runtime;
        for (uint32_t n = 0; n < f.node_count; ++n) add(&f.nodes[n].position, sizeof(f.nodes[n].position));
        add(&s.hurt[i].health, 4); add(&s.hurt[i].magic, 4); add(&s.hurt[i].damage_scale, 4);
        const uint32_t move = fight.arena.move_number(i);
        add(&move, 4);
        add(&s.live[i]->move.model.producer.owner->model.bullets, sizeof(s.live[i]->move.model.producer.owner->model.bullets));
        add(&s.round.wins[i], 4);
    }
    for (uint32_t i = 0; i < fight.arena.flying_count; ++i)
        for (const auto &c : fight.arena.flying[i].capsules) { add(&c.p1, 12); add(&c.p2, 12); }
    add(&s.manager.random_state, sizeof(s.manager.random_state));
    add(&s.round.ticks, 4);
    add(&fight.arena.touches.hits, 4);
    add(&fight.arena.touches.camera.shake_x, 4);
    return crc;
}

static void pieces() {
    const auto &a = fight.arena;
    say("memory: opponent %lu, fight %u%s, perks %u%s, children %u%s (%u kinds), tables %u, end of malloc %lu, linear free %lu", fight.enemy, a.block.size, a.block.linear ? " linear" : "", a.perk_block.size, a.perk_block.linear ? " linear" : "",
        a.child_block.size, a.child_block.linear ? " linear" : "", fight.assets.made_count, fight.assets.tables.capacity(), static_cast<unsigned long>(mallinfo().arena), static_cast<unsigned long>(linearSpaceFree()));
}

/* Options: 0 the fight, "zone|battle|number"; 1 frames; 2 seed of the buttons; 3: 1 the player loses no health, 2 both stay alive, 4 the opponent falls from a touch, 8 the player beats every opponent before number keep >> 8 with a knockout after N frames of the round (option 5), 16 a line for every Move of the opponent; 4 a line of digests every so many frames. */
extern "C" __attribute__((noreturn)) void sf2_bench_start(void) {
    fake_heap_start = reinterpret_cast<char *>(0x08000000u);
    fake_heap_end = reinterpret_cast<char *>(0x08000000u + kHeap);
    __ctru_heap = 0x08000000u; __ctru_heap_size = kHeap;
    __ctru_linear_heap = 0x14000000u; __ctru_linear_heap_size = kHeap;
    __libc_init_array();
    static devoptab_t romfs = files("romfs"), card = files("sdmc");
    AddDevice(&romfs);
    AddDevice(&card);
    fight.assets.settle();
    if (!app.load_tables()) { say("tables: %s %s", GameFiles::missing, GameFiles::reason); bench_exit(2); }
    app.load_ratings();
    const bool again = app.save.load(app.account, app.scratch);
    if (!app.begin(again) || !app.load_language("eng")) { say("begin: %s %s", GameFiles::missing, GameFiles::reason); bench_exit(3); }
    if (!(app.sound_ready = app.sound.load(false))) { say("sounds: %s %s", GameFiles::missing, GameFiles::reason); bench_exit(6); }
    option(0, app.fight, sizeof(app.fight));
    char name[SF2_NAME];
    std::snprintf(name, sizeof(name), "%s", app.fight);
    for (char *c = name; *c; ++c) if (*c == '|') *c = '_';
    fight.arena.brain = true;
    if (!fight.open(app, name)) { say("open %s: step %lu error %lu / %lu, %s %s", name, fight.step, fight.assets.error, fight.arena.error, GameFiles::missing, GameFiles::reason); bench_exit(4); }
    say("open: save %d level %lu, folder %s, perks %lu %lu, made %u, pack moves %lu", again, app.account.level, fight.assets.folder, fight.arena.perks_given, fight.arena.perks_met, fight.assets.made_count, fight.arena.session.pack->move_count);
    say("memory: taken %lu used %lu linear free %lu of %lu", static_cast<unsigned long>(mallinfo().arena), static_cast<unsigned long>(mallinfo().uordblks), static_cast<unsigned long>(linearSpaceFree()), static_cast<unsigned long>(kHeap));
    const uint32_t frames = option(1), every = option(4);
    uint32_t random = option(2) * 2654435761u + 1u, crc = 0xffffffffu, held = 0, until = 0;
    int button = 0, stick = 0;
    fight.immortal = option(3) & 1u;
    fight.weak = option(3) & 4u;
    const bool both = option(3) & 2u;
    uint32_t enemy_was = fight.enemy;
    unsigned most_flying = 0, fighting = 0;
    const bool wins = option(3) & 8u, tells = option(3) & 16u;
    const unsigned after = option(5);
    uint32_t move_was = 0;
    pieces();
    uint32_t least = linearSpaceFree();
    bench_mark(3u, 0u);
    for (frame_number = 1; frame_number <= frames; ++frame_number) {
        bool keys[2][kKeys] = {};
        if (frame_number >= until) {
            random = random * 1664525u + 1013904223u;
            held = random >> 8;
            until = frame_number + 4u + (held >> 3) % 14u;
            button = static_cast<int>((held >> 8) % 10u);
            stick = static_cast<int>((held >> 14) % 7u);
        }
        const auto &s = fight.arena.session;
        const bool rightward = s.fighters[1].runtime.com_position.x > s.fighters[0].runtime.com_position.x;
        const int ahead = rightward ? 3 : 7, back = rightward ? 7 : 3;
        const int directions[7] = {ahead, ahead, ahead, back, 1, 5, 0};
        if (directions[stick]) keys[0][directions[stick]] = true;
        if (button < 8 && until - frame_number > 3u) keys[0][sf2_input_3ds_action_key(static_cast<unsigned>(button < 3 ? 0 : button < 6 ? 1 : button == 6 ? 2 : 3))] = true;
        bench_mark(1u, frame_number);
        fight.advance(app, keys, true);
        bench_mark(2u, static_cast<unsigned>(fight.arena.session.round.running) | fight.arena.session.fight.round_stage << 1 | (fight.arena.rounds.over ? 16u : 0u) | fight.arena.flying_count << 8);
        if (fight.arena.error || !fight.arena.ready) { say("frame %lu: error %lu", frame_number, fight.arena.error); bench_exit(5); }
        if (frame_number == 1u) for (const auto &f : fight.arena.session.fighters) {
            unsigned loops = 0;
            for (uint32_t i = 0; i < f.runtime.edge_count; ++i) loops += f.runtime.edges[i].end1 == f.runtime.edges[i].end2;
            say("model: nodes %lu edges %lu (loops %u) capsules %lu triangles %lu skeleton %lu", f.runtime.node_count, f.runtime.edge_count, loops, f.runtime.capsule_count, f.runtime.triangle_count, f.runtime.skeleton_node_count);
        }
        if (both) for (unsigned i = 0; i < 2u; ++i) if (fight.arena.session.hurt[i].health < 0.3f && fight.arena.session.round.running) {
            fight.arena.session.hurt[i].health = 1.0f;
            sf2_fight_set_health(&fight.arena.session.live[i]->move.model.producer.owner->model, 1.0f);
        }
        if (fight.enemy != enemy_was) {
            say("frame %lu: opponent %lu, magic %.4f %ld / %.4f %ld, ring %.1f to %08lx", frame_number, fight.enemy, static_cast<double>(fight.arena.session.hurt[0].magic), fight.arena.session.live[0]->move.model.producer.owner->model.bullets[0],
                static_cast<double>(fight.arena.session.hurt[1].magic), fight.arena.session.live[1]->move.model.producer.owner->model.bullets[0], static_cast<double>(fight.arena.magic.percent()), fight.arena.magic.state.target_bits);
            enemy_was = fight.enemy;
            pieces();
        }
        if (every && frame_number % every == 0u) say("  magic %lu: %.4f %ld / %.4f %ld round %lu ring %.1f", frame_number, static_cast<double>(fight.arena.session.hurt[0].magic), fight.arena.session.live[0]->move.model.producer.owner->model.bullets[0],
            static_cast<double>(fight.arena.session.hurt[1].magic), fight.arena.session.live[1]->move.model.producer.owner->model.bullets[0], fight.arena.session.round.number, static_cast<double>(fight.arena.magic.percent()));
        most_flying = std::max(most_flying, static_cast<unsigned>(fight.arena.flying_count));
        const bool open = fight.arena.session.fight.round_stage == SF2_ROUND_STAGE_FIGHT;
        fighting = open ? fighting + 1u : 0u;
        if (wins && fighting == after && fight.enemy < std::max<uint32_t>(1u, option(3) >> 8)) {                     /* a knockout: the health is gone and the body is told dead */
            auto &session = fight.arena.session;
            session.hurt[1].health = 0.01f;
            sf2_fight_set_health(&session.live[1]->move.model.producer.owner->model, 0.01f);
            session.round.hits->models[1].dead = 1u;
        }
        if (const auto *move = fight.arena.session.live[1]->current; tells && move && fight.arena.move_number(1) != move_was) {
            move_was = fight.arena.move_number(1);
            const auto &n = move->names.items[0];
            say("move %lu: opponent %lu stage %lu %.*s, apart %.0f, x %.0f, health %.2f, flying %u", frame_number, fight.enemy, fight.arena.session.fight.round_stage, static_cast<int>(n.length), n.data,
                static_cast<double>(fight.arena.session.fighters[0].runtime.com_position.x - fight.arena.session.fighters[1].runtime.com_position.x), static_cast<double>(fight.arena.session.fighters[1].runtime.com_position.x), static_cast<double>(fight.arena.session.hurt[0].health), static_cast<unsigned>(fight.arena.flying_count));
        }
        least = std::min<uint32_t>(least, linearSpaceFree());
        crc = digest(crc);
        if (every && frame_number % every == 0u) say("digest %lu %08lx enemy %lu round %lu wins %lu %lu hits %lu health %.3f %.3f magic %.2f %.2f flying %u", frame_number, crc, fight.enemy, fight.arena.session.round.number,
            fight.arena.session.round.wins[0], fight.arena.session.round.wins[1], fight.arena.touches.hits, static_cast<double>(s.hurt[0].health), static_cast<double>(s.hurt[1].health),
            static_cast<double>(s.hurt[0].magic), static_cast<double>(s.hurt[1].magic), most_flying);
    }
    say("sounds: wanted %lu, read %lu, missing %lu %s", static_cast<unsigned long>(app.sound.wanted), static_cast<unsigned long>(app.sound.brought), static_cast<unsigned long>(app.sound.missing), app.sound.silent);
    say("memory: most taken %lu, least linear free %lu", static_cast<unsigned long>(__malloc_max_total_mem), static_cast<unsigned long>(least));
    bench_exit(0);
}
int main() { sf2_bench_start(); }
