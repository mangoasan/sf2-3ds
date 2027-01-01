#pragma once
#include <citro2d.h>
#include <atomic>
#include "data_file.h"
#include "music_output.h"
#include "sf2/film.h"

/* The film of tools/sf2_film_assets.py. Its frames are read ahead by a thread; the sound is the clock when there is a DSP, else
 * the time. Every frame must be unpacked, for it only says what changed; the picture shows the last one that is due. */
class FilmPlayer {
    static constexpr size_t kRing = 768 * 1024, kPiece = 32 * 1024;
    DataFile index;
    Sf2FilmInfo info{};
    const uint32_t *offsets = nullptr;
    FILE *file = nullptr;
    std::vector<uint8_t> ring, frame;
    std::vector<uint64_t> blocks;
    std::atomic<uint32_t> written{0}, used{0};          /* bytes of the stream since its start */
    std::atomic<bool> running{false}, broken{false};
    Thread thread = nullptr;
    LightEvent wake{};
    C3D_Tex textures[2]{};
    unsigned made = 0, shown = 0;
    MusicOutput *music = nullptr;
    uint64_t start_tick = 0;
    bool heard = false;

    static void run(void *context) {
        auto &f = *static_cast<FilmPlayer *>(context);
        while (f.running) {
            const uint32_t at = f.written;
            if (at - f.used + kPiece > kRing || at >= f.offsets[f.info.frames]) {
                if (at >= f.offsets[f.info.frames]) return;
                LightEvent_Wait(&f.wake);
                continue;
            }
            const size_t want = std::min<size_t>(kPiece, f.offsets[f.info.frames] - at);
            if (std::fread(f.ring.data() + at % kRing, 1, want, f.file) != want) { f.broken = true; return; }
            f.written = at + static_cast<uint32_t>(want);
        }
    }

public:
    uint32_t next = 0, late = 0;
    float worst_ms = 0.0f;

    bool start(const char *name, MusicOutput &output, bool sound) {
        stop();
        char path[64];
        std::snprintf(path, sizeof(path), "romfs:/film/%s.sf2", name);
        if (!index.load(path, "FILM", SF2_FILM_VERSION)) return false;
        if (index.size >= sizeof(info)) std::memcpy(&info, index.payload, sizeof(info));
        offsets = reinterpret_cast<const uint32_t *>(index.payload + sizeof(info));
        const bool right = info.frames && info.frames < 100000u && index.size == sizeof(info) + 4u * (info.frames + 1u) && info.largest < kRing / 2u &&
            info.texture_width == 512u && info.texture_height == 256u && info.width <= 512u && info.height <= 256u && info.rate && info.rate_scale;
        if (!right) { GameFiles::fail(path, "the film is damaged"); return false; }
        for (uint32_t i = 0; i < info.frames; ++i)
            if (offsets[i + 1u] < offsets[i] || offsets[i + 1u] - offsets[i] > info.largest) { GameFiles::fail(path, "the film is damaged"); return false; }
        for (auto &t : textures) {
            if (!C3D_TexInit(&t, 512, 256, GPU_ETC1)) { GameFiles::fail(path, "there is no memory for it"); stop(); return false; }
            ++made;
            std::memset(t.data, 0, t.size);
            C3D_TexFlush(&t);
            C3D_TexSetFilter(&t, GPU_LINEAR, GPU_LINEAR);
            C3D_TexSetWrap(&t, GPU_CLAMP_TO_EDGE, GPU_CLAMP_TO_EDGE);
        }
        std::snprintf(path, sizeof(path), "romfs:/film/%s.bin", name);
        file = GameFiles::open(path);
        if (!file) { stop(); return false; }
        ring.resize(kRing);
        frame.resize(info.largest);
        blocks.assign(textures[0].size / 8u, 0u);
        written = used = 0u;
        next = late = 0u;
        worst_ms = 0.0f;
        broken = false;
        running = true;
        LightEvent_Init(&wake, RESET_ONESHOT);
        /* The first second is here before the film begins. */
        while (written < std::min<uint32_t>(kRing - kPiece, offsets[std::min<uint32_t>(info.frames, 25u)])) {
            const uint32_t at = written;
            const size_t want = std::min<size_t>(kPiece, offsets[info.frames] - at);
            if (std::fread(ring.data() + at % kRing, 1, want, file) != want) break;
            written = at + static_cast<uint32_t>(want);
        }
        s32 priority = 0x30;
        svcGetThreadPriority(&priority, CUR_THREAD_HANDLE);
        thread = threadCreate(run, this, 16 * 1024, priority + 1, -2, false);      /* it unpacks the file too */
        music = &output;
        if (std::strcmp(name, "intro")) std::snprintf(path, sizeof(path), "romfs:/film/%s_sound.sf2", name);
        else std::snprintf(path, sizeof(path), "romfs:/film/sound.sf2");
        heard = sound && output.start(path, false);
        start_tick = svcGetSystemTick();
        return thread != nullptr;
    }

    float seconds() const {
        const float by_clock = static_cast<float>(static_cast<double>(svcGetSystemTick() - start_tick) / SYSCLOCK_ARM11);
        if (!heard || !music->playing()) return by_clock;
        return static_cast<float>(music->position()) / static_cast<float>(info.sound_rate);
    }

    /* false: the film is over, or it cannot go on. */
    bool update() {
        if (!running || broken) return false;
        const uint32_t due = static_cast<uint32_t>(seconds() * static_cast<float>(info.rate) / static_cast<float>(info.rate_scale));
        const uint64_t began = svcGetSystemTick();
        unsigned done = 0;
        while (next < info.frames && next <= due && done < 4u) {
            const uint32_t from = offsets[next], size = offsets[next + 1u] - from;
            if (written - from < size) { ++late; break; }                     /* not read yet */
            const size_t at = from % kRing, first = std::min<size_t>(size, kRing - at);
            std::memcpy(frame.data(), ring.data() + at, first);
            std::memcpy(frame.data() + first, ring.data(), size - first);
            if (sf2_film_frame(&info, frame.data(), size, blocks.data())) return false;
            used = from + size;
            ++next;
            ++done;
        }
        if (done) {
            LightEvent_Signal(&wake);
            shown ^= 1u;
            std::memcpy(textures[shown].data, blocks.data(), info.texture_width * info.height / 2u);
            C3D_TexFlush(&textures[shown]);
            worst_ms = std::max(worst_ms, static_cast<float>(static_cast<double>(svcGetSystemTick() - began) / CPU_TICKS_PER_MSEC));
        }
        return next < info.frames || due < info.frames;
    }

    void draw() const {
        if (!made) return;
        const Tex3DS_SubTexture sub = {static_cast<u16>(info.width), static_cast<u16>(info.height), 0.0f, 1.0f, float(info.width) / 512.0f, 1.0f - float(info.height) / 256.0f};
        const C2D_Image image = {const_cast<C3D_Tex *>(&textures[shown]), &sub};
        C2D_DrawImageAt(image, 0.0f, (240.0f - float(info.height)) * 0.5f, 0.0f, nullptr, 1.0f, 1.0f);
    }

    void stop() {
        running = false;
        if (thread) {
            LightEvent_Signal(&wake);
            threadJoin(thread, U64_MAX);
            threadFree(thread);
        }
        thread = nullptr;
        if (file) std::fclose(file);
        file = nullptr;
        for (unsigned i = 0; i < made; ++i) C3D_TexDelete(&textures[i]);
        made = 0;
        if (heard) music->destroy();
        heard = false;
        std::vector<uint8_t>().swap(ring);
        std::vector<uint8_t>().swap(frame);
        std::vector<uint64_t>().swap(blocks);
        index.unload();
    }
};
