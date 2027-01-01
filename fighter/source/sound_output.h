#pragma once
#include <3ds.h>
#include <algorithm>
#include <cstdio>
#include <cstring>
#include <vector>
#include "asset_tables.h"
#include "data_file.h"
#include "sf2/fight_pack.h"
#include "sf2/move_sound.h"
#include "sf2/sound_mixer.h"

/* The channels of the 3DS behind sf2_sound_*: the DSP (NDSP) when the console has its
 * firmware dump sdmc:/3ds/dspfirm.cdc, else the sound chip itself (CSND). Both play the
 * 16-bit samples from linear memory without any mixing on the CPU. Which channel is free
 * and how channels are mixed belongs to the platform, as it belonged to s3eSound.
 *
 * All sounds of the seven acts are 6.3 MB, too many for the linear memory of an Old 3DS beside a large fight: kPool bytes of them are here,
 * those of the menus always, and a fight brings what its Moves can ask for before it begins (need). */
class SoundOutput {
public:
    enum Backend : uint32_t { kNone = 0, kDsp = 1, kCsnd = 2 };

private:
    static constexpr int kDspChannels = 23;     /* the last one is for MusicOutput */
    Backend backend = kNone;
    static constexpr uint32_t kMaxPool = 4269472u, kAway = UINT32_MAX;
    static constexpr const char *kMenu[] = {"gong", "buy", "upgrade", "armor", "learn", "swish1", "win", "spin1"};
    uint32_t pool = 0;
    uint8_t *samples = nullptr;
    std::vector<uint32_t> place;                /* in samples, or kAway */

    static uint32_t bytes_of(uint32_t i) { return (g_assets->sounds[i].samples * 2u + 31u) & ~31u; }
    static bool of_menu(uint32_t i) {
        for (const char *name : kMenu) if (!std::strcmp(g_assets->sounds[i].name, name)) return true;
        return false;
    }
    /* The sounds of want that are away come in; for them the largest of the others leave. false: something could not be read. */
    bool bring(std::vector<uint8_t> &want) {
        if (!g_assets) return false;
        const uint32_t sound_count = g_assets->sound_count;
        const SoundSpec *const sounds = g_assets->sounds;
        uint32_t used = 0, more = 0;
        for (uint32_t i = 0; i < sound_count; ++i) {
            if (place[i] != kAway) used += bytes_of(i);
            else if (want[i] && sounds[i].samples) more += bytes_of(i);
        }
        if (!more) return true;
        stop_all();
        while (used + more > pool) {
            uint32_t largest = kAway;
            for (uint32_t i = 0; i < sound_count; ++i)
                if (place[i] != kAway && !want[i] && !of_menu(i) && (largest == kAway || bytes_of(i) > bytes_of(largest))) largest = i;
            if (largest != kAway) { place[largest] = kAway; used -= bytes_of(largest); continue; }
            for (uint32_t i = 0; i < sound_count; ++i)      /* more than there is room for: the longest one stays silent */
                if (place[i] == kAway && want[i] && sounds[i].samples && (largest == kAway || bytes_of(i) > bytes_of(largest))) largest = i;
            if (largest == kAway) return false;
            want[largest] = 0u;
            more -= bytes_of(largest);
            GameFiles::note(sounds[largest].name, "no room for the sound");
        }
        uint32_t end = 0;
        for (uint32_t from = 0;;) {                         /* those that stay move together, in their order */
            uint32_t next = kAway;
            for (uint32_t i = 0; i < sound_count; ++i)
                if (place[i] != kAway && place[i] >= from && sounds[i].samples && (next == kAway || place[i] < place[next])) next = i;
            if (next == kAway) break;
            from = place[next] + bytes_of(next);
            if (place[next] != end) std::memmove(samples + end, samples + place[next], bytes_of(next));
            place[next] = end;
            end += bytes_of(next);
        }
        FILE *f = GameFiles::open(g_assets->sound_file);
        if (!f) return false;
        bool ok = true;
        for (uint32_t i = 0; i < sound_count; ++i) {        /* in the order of the file: its blocks are packed */
            const SoundSpec &s = sounds[i];
            if (place[i] != kAway || !want[i] || !s.samples) continue;
            const uint32_t size = s.samples * 2u;
            if (std::fseek(f, static_cast<long>(s.offset), SEEK_SET) || std::fread(samples + end, 1, size, f) != size ||
                sf2_data_crc32(0u, samples + end, size) != s.crc) { ok = false; continue; }
            place[i] = end;
            end += bytes_of(i);
            ++brought;
        }
        std::fclose(f);
        if (backend == kDsp) DSP_FlushDataCache(samples, pool);
        else if (backend == kCsnd) GSPGPU_FlushDataCache(samples, pool);
        return ok;
    }
    ndspWaveBuf waves[kDspChannels]{};
    Sf2SoundMixer mixer{};
    Sf2SoundOutput output{free_channel, play, stop, this};

    static SoundOutput &self(void *context) { return *static_cast<SoundOutput *>(context); }

    static int32_t free_channel(void *context) {
        if (self(context).backend == kDsp) {
            for (int i = 0; i < kDspChannels; ++i) if (!ndspChnIsPlaying(i)) return i;
        } else if (R_SUCCEEDED(CSND_UpdateInfo(true))) {
            for (int i = 0; i < CSND_NUM_CHANNELS; ++i)
                if ((csndChannels & BIT(i)) && !csndGetChnInfo(static_cast<u32>(i))->active) return i;
        }
        return -1;
    }

    static void play(void *context, int32_t channel, uint32_t sound, int32_t volume, uint32_t looped) {
        SoundOutput &o = self(context);
        if (!g_assets || sound >= g_assets->sound_count) return;
        const SoundSpec &s = g_assets->sounds[sound];
        if (channel < 0 || !s.samples) return;
        if (o.place[sound] == kAway) return;
        void *data = o.samples + o.place[sound];
        const float level = std::min(1.0f, static_cast<float>(volume) / 256.0f);
        if (o.backend == kDsp) {
            ndspChnReset(channel);
            ndspChnSetInterp(channel, NDSP_INTERP_LINEAR);
            ndspChnSetRate(channel, static_cast<float>(g_assets->sound_rate));
            ndspChnSetFormat(channel, NDSP_FORMAT_MONO_PCM16);
            float mix[12] = {level, level};
            ndspChnSetMix(channel, mix);
            ndspWaveBuf &wave = o.waves[channel];
            wave = ndspWaveBuf{};
            wave.data_vaddr = data;
            wave.nsamples = s.samples;
            wave.looping = looped != 0u;
            ndspChnWaveBufAdd(channel, &wave);
        } else {
            csndPlaySound(channel, SOUND_FORMAT_16BIT | (looped ? SOUND_REPEAT : SOUND_ONE_SHOT), g_assets->sound_rate, level, 0.0f, data, data,
                          s.samples * 2u);
        }
    }

    static void stop(void *context, int32_t channel) {
        SoundOutput &o = self(context);
        if (channel < 0) return;
        if (o.backend == kDsp) ndspChnWaveBufClear(channel);
        else {
            CSND_SetPlayState(static_cast<u32>(channel), 0);
            csndExecCmds(false);
        }
    }

public:
    uint32_t played = 0, missing = 0, brought = 0, wanted = 0;    /* missing: asked for and not here; wanted: bytes of the last fight */
    char silent[40] = "";                       /* the last one that was missing */
    uint32_t cries[2] = {0, 0};                 /* of men and of women, for the check of the voices */

    /* false: the file is damaged. Without any sound service the game goes on silently. service: false for the check of a fight without a console. */
    bool load(bool service = true) {
        if (!g_assets || !g_assets->sound_count) return false;
        const uint32_t sound_count = g_assets->sound_count;
        const SoundSpec *const sounds = g_assets->sounds;
        pool = std::min<uint32_t>(g_assets->sound_bytes, kMaxPool);
        samples = static_cast<uint8_t *>(linearAlloc(pool));
        if (!samples) return false;
        place.assign(sound_count, kAway);
        /* Those of the menus and as many of the others as there is room for, the short ones first: the long ones are cries of a few bosses and magic. */
        std::vector<uint8_t> want(sound_count, 0u);
        uint32_t used = 0;
        for (uint32_t i = 0; i < sound_count; ++i) if ((want[i] = of_menu(i) ? 1u : 0u)) used += bytes_of(i);
        for (;;) {
            uint32_t next = kAway;
            for (uint32_t i = 0; i < sound_count; ++i) if (!want[i] && sounds[i].samples && (next == kAway || sounds[i].samples < sounds[next].samples)) next = i;
            if (next == kAway || used + bytes_of(next) > pool) break;
            want[next] = 1u;
            used += bytes_of(next);
        }
        if (!bring(want)) return false;
        if (!service) return true;
        if (R_SUCCEEDED(ndspInit())) {
            backend = kDsp;
            ndspSetOutputMode(NDSP_OUTPUT_STEREO);
            DSP_FlushDataCache(samples, pool);
        } else if (R_SUCCEEDED(csndInit())) {
            backend = kCsnd;
            GSPGPU_FlushDataCache(samples, pool);
        }
        return true;
    }

    /* Before a fight: every sound its Moves can ask for. The pack knows the Moves of all acts; one whose animation is not here cannot be
     * played in this fight. The Actions of no Move are those of the Triggers: all of them. */
    void need(const Sf2FightPack &pack) {
        if (!samples || !g_assets) return;
        const uint32_t sound_count = g_assets->sound_count;
        const SoundSpec *const sounds = g_assets->sounds;
        std::vector<bool> silent(pack.action_count);
        for (uint32_t k = 0; k < pack.move_count; ++k) {
            const auto *const m = pack.moves[k].update;
            const auto *const play = m->select.play;
            if (!play || !play->fields->animation || play->fields->animation->data) continue;
            for (uint32_t a = 0; a < m->action_count; ++a)
                if (const auto *s = reinterpret_cast<const Sf2MoveSoundAction *>(m->actions[a]); s >= pack.actions && s < pack.actions + pack.action_count) silent[s - pack.actions] = true;
        }
        std::vector<uint8_t> want(sound_count, 0u);
        for (uint32_t a = 0; a < pack.action_count; ++a) {
            const auto &s = pack.actions[a];
            const bool one = s.action.method == SF2_MOVE_ACTION_SOUND;
            if (silent[a] || (!one && s.action.method != SF2_MOVE_ACTION_RANDOM_SOUND)) continue;
            for (uint32_t n = 0; n < (one ? 1u : s.name_count); ++n)
                for (uint32_t i = 0; i < sound_count; ++i)
                    if (std::strlen(sounds[i].name) == s.names[n].length && !std::memcmp(sounds[i].name, s.names[n].data, s.names[n].length)) { want[i] = 1u; break; }
        }
        wanted = 0;
        for (uint32_t i = 0; i < sound_count; ++i) if (want[i] || of_menu(i)) wanted += bytes_of(i);
        if (!bring(want)) { GameFiles::note(g_assets->sound_file, "a sound of the fight could not be read"); GameFiles::forgive(); }
    }

    void destroy() {
        stop_all();
        if (backend == kDsp) ndspExit();
        if (backend == kCsnd) csndExit();
        if (samples) linearFree(samples);
        samples = nullptr;
        place.clear();
        backend = kNone;
    }

    Backend kind() const { return backend; }
    const char *name() const { return backend == kDsp ? "DSP" : backend == kCsnd ? "CSND" : "none"; }

    /* 0x4a2302e8 and 0x4a22e110 for one Action. */
    void act(const Sf2MoveSoundCall &call) {
        if (!g_assets) return;
        const uint32_t sound_count = g_assets->sound_count;
        const SoundSpec *const sounds = g_assets->sounds;
        for (uint32_t i = 0; i < sound_count; ++i) {
            if (std::strlen(sounds[i].name) != call.name->length || std::memcmp(sounds[i].name, call.name->data, call.name->length)) continue;
            if (call.kind == SF2_MOVE_SOUND_PLAY) {
                if (sounds[i].samples && place[i] == kAway) { ++missing; std::snprintf(silent, sizeof(silent), "%s", sounds[i].name); }
                if (backend == kNone) return;
                if (sounds[i].name[1] == '_') cries[sounds[i].name[0] == 'f'] += 1u;
                if (sf2_sound_play(&mixer, &output, i, call.volume, call.looped) >= 0) ++played;
            } else if (backend != kNone) {
                sf2_sound_stop(&mixer, &output, i);
            }
            return;
        }
        ++missing;
    }

    /* 0x4a2302e8 with a name that is in the code of the original, at full volume. */
    void play(uint32_t number) {
        if (backend != kNone && sf2_sound_play(&mixer, &output, number, 1.0f, 0u) >= 0) ++played;
    }

    void play_name(const char *name) {
        if (!g_assets) return;
        for (uint32_t i = 0; i < g_assets->sound_count; ++i) if (!std::strcmp(g_assets->sounds[i].name, name) && g_assets->sounds[i].samples) { play(i); return; }
    }

    /* 0x4a22e068: the next round (0x4a415f98) and the end of the fight. */
    void stop_loops() { if (backend != kNone) sf2_sound_stop_loops(&mixer, &output); }

    void stop_all() {
        if (backend == kDsp) for (int i = 0; i < kDspChannels; ++i) ndspChnWaveBufClear(i);
        if (backend == kCsnd) for (int i = 0; i < CSND_NUM_CHANNELS; ++i) if (csndChannels & BIT(i)) stop(this, i);
        mixer = Sf2SoundMixer{};
    }

    /* s3eSoundPauseAllChannels / s3eSoundResumeAllChannels. CSND can only go on from the start: it is stopped. */
    void pause(bool paused) {
        if (backend == kDsp) for (int i = 0; i < kDspChannels; ++i) ndspChnSetPaused(i, paused);
        else if (paused) stop_all();
    }

    uint32_t active() const {
        uint32_t n = 0;
        if (backend == kDsp) for (int i = 0; i < kDspChannels; ++i) n += ndspChnIsPlaying(i);
        return n;
    }
};
