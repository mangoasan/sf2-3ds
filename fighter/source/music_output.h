#pragma once
#include <3ds.h>
#include <cstdio>
#include <cstring>
#include "asset_tables.h"
#include "data_file.h"
#include "mp3_reader.h"

/* A stream: the music of a battle, looped from the start of the fight (0x4a415a34), of the menus, or the sound of the film. It
 * is read from the file in pieces by its own thread, below the priority of the game, into a channel of the DSP that SoundOutput
 * leaves free. CSND has no stereo stream here: no music there. The file (MUSC): header SF2D, rate, channels, frames, bytes; version 1:
 * samples (the film), version 2: the MP3 of the game, byte by byte. It is decoded on the second core, which the fight does not use. */
class MusicOutput {
    static constexpr int kChannel = 23, kBuffers = 6;
    static constexpr u32 kFrames = 4096;            /* 93 ms each */
    FILE *file = nullptr;
    int16_t *samples = nullptr;
    ndspWaveBuf waves[kBuffers]{};
    LightEvent wake{};
    Thread thread = nullptr;
    volatile bool running = false, rewind = false;
    bool looped = true;
    Mp3Reader *mp3 = nullptr;
    u32 frames_read = 0;                            /* since the start, for position() */
    struct Piece { volatile u16 id; volatile u32 first; } pieces[kBuffers]{};
    static constexpr long kSamples = 48;            /* header and the four words */

    bool empty = false;
    bool back() { return mp3 ? mp3->rewind() : !std::fseek(file, kSamples, SEEK_SET); }
    bool fill(ndspWaveBuf &wave) {
        auto *out = reinterpret_cast<uint8_t *>(const_cast<void *>(wave.data_vaddr));
        size_t have = 0;
        const size_t size = kFrames * 4u;
        while (mp3 && have < size) {
            const uint32_t got = mp3->read(reinterpret_cast<int16_t *>(out + have), static_cast<uint32_t>((size - have) / 4u));
            if (!got && (!looped || !mp3->rewind() || (empty = !empty))) break;         /* empty: twice nothing is no music */
            if (got) empty = false;
            have += got * 4u;
        }
        while (!mp3 && have < size) {
            const size_t got = std::fread(out + have, 1, size - have, file);
            if (!got && (!looped || std::fseek(file, kSamples, SEEK_SET) || std::ferror(file))) break;
            have += got;
        }
        if (!have) return false;
        std::memset(out + have, 0, size - have);
        wave.nsamples = static_cast<u32>(have / 4u);
        DSP_FlushDataCache(out, size);
        const u32 first = frames_read;
        frames_read += wave.nsamples;
        ndspChnWaveBufAdd(kChannel, &wave);
        Piece &piece = pieces[&wave - waves];
        piece.first = first;
        piece.id = wave.sequence_id;
        return true;
    }

    static void tick(void *context) { LightEvent_Signal(&static_cast<MusicOutput *>(context)->wake); }

    static void run(void *context) {
        auto &m = *static_cast<MusicOutput *>(context);
        while (m.running) {
            LightEvent_Wait(&m.wake);
            if (m.rewind && m.running) {
                m.rewind = false;
                ndspChnWaveBufClear(kChannel);
                m.frames_read = 0;
                if (!m.back()) { m.running = false; break; }
                for (auto &wave : m.waves) if (!m.fill(wave)) m.running = false;
            }
            unsigned done = 0;
            for (const auto &wave : m.waves) done += wave.status == NDSP_WBUF_DONE;
            if (done == static_cast<unsigned>(kBuffers)) ++m.starved;
            for (auto &wave : m.waves)
                if (m.running && wave.status == NDSP_WBUF_DONE && !m.fill(wave)) m.running = false;
            if (m.mp3 && m.running) (void)m.mp3->load();
        }
    }

public:
    static constexpr float kFull = 1.0f;            /* Music Value 1.0 of usersDefault.xml */
    float level = kFull;                            /* that is heard now */
    volatile uint32_t starved = 0;                  /* times the music had to stop and wait for the card */

    /* loop false: the sound ends with the file. */
    bool start(const char *path, bool loop = true, float volume = kFull) {
        destroy();
        level = volume;
        rewind = false;
        looped = loop;
        frames_read = 0;
        u32 head[4] = {};
        file = GameFiles::open(path);
        samples = static_cast<int16_t *>(linearAlloc(kBuffers * kFrames * 4u));
        Sf2DataHeader h;
        if (!file || !samples) return false;
        if (std::fread(&h, 1, sizeof(h), file) != sizeof(h) || std::memcmp(h.magic, "SF2DMUSC", 8) || !h.version || h.version > 2u ||
            std::fread(head, 1, sizeof(head), file) != sizeof(head) || head[1] != 2u || !head[0]) {
            GameFiles::fail(path, "this is not music of the game");
            return false;
        }
        const u32 rate = head[0];
        empty = false;
        if (h.version == 2u) {
            mp3 = new (std::nothrow) Mp3Reader;
            if (!mp3) return false;
            mp3->open(file);
        }
        LightEvent_Init(&wake, RESET_ONESHOT);
        ndspChnReset(kChannel);
        ndspChnSetInterp(kChannel, NDSP_INTERP_LINEAR);
        ndspChnSetRate(kChannel, static_cast<float>(rate));
        ndspChnSetFormat(kChannel, NDSP_FORMAT_STEREO_PCM16);
        float mix[12] = {volume, volume};
        ndspChnSetMix(kChannel, mix);
        for (int i = 0; i < kBuffers; ++i) {
            waves[i] = ndspWaveBuf{};
            waves[i].data_vaddr = samples + 2u * kFrames * static_cast<u32>(i);
            waves[i].nsamples = kFrames;
            if (!fill(waves[i])) return false;
        }
        running = true;
        ndspSetCallback(tick, this);
        s32 priority = 0x30;
        svcGetThreadPriority(&priority, CUR_THREAD_HANDLE);
        /* Core 1 gives a part of its time to a program that asks for it; without it the thread runs beside the game, below it. */
        if (mp3 && R_SUCCEEDED(APT_SetAppCpuTimeLimit(30))) thread = threadCreate(run, this, 32 * 1024, priority + 1, 1, false);
        if (!thread) thread = threadCreate(run, this, 32 * 1024, priority + 1, -2, false);
        return thread != nullptr;
    }

    /* The next fight starts its music from the beginning; the thread does it. */
    void restart() {
        if (!running) return;
        rewind = true;
        LightEvent_Signal(&wake);
    }

    void volume(float to) {
        level = to;
        float mix[12] = {to, to};
        if (running) ndspChnSetMix(kChannel, mix);
    }
    /* Frames of the stream that were heard. */
    u32 position() const {
        const u16 now = ndspChnGetWaveBufSeq(kChannel);
        for (const Piece &p : pieces) if (p.id == now && now) return p.first + ndspChnGetSamplePos(kChannel);
        return 0;
    }

    void pause(bool paused) { if (running) ndspChnSetPaused(kChannel, paused); }
    bool playing() const { return running; }

    /* Never blocks for ever: the DSP calls no more, the thread is always woken, and one that does not come in a second (its core taken
     * away on the way out from HOME) is left to the end of the program instead of being waited for. */
    void destroy() {
        if (samples) ndspSetCallback(nullptr, nullptr);
        running = false;
        bool joined = true;
        if (thread) {
            LightEvent_Signal(&wake);
            joined = R_SUCCEEDED(threadJoin(thread, 1000000000ull));
            if (joined) threadFree(thread);
        }
        thread = nullptr;
        if (samples) {
            ndspChnWaveBufClear(kChannel);
            if (joined) linearFree(samples);
        }
        if (!joined) { samples = nullptr; mp3 = nullptr; file = nullptr; return; }
        if (mp3) { mp3->close(); delete mp3; }
        mp3 = nullptr;
        if (file) std::fclose(file);
        samples = nullptr;
        file = nullptr;
    }
};
