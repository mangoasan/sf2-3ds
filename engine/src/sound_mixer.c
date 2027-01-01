#include "sf2/sound_mixer.h"

_Static_assert(sizeof(Sf2SoundEntry) == 8, "entry layout");
_Static_assert(sizeof(Sf2SoundMixer) == 8 + 8 * (SF2_SOUND_RECENT + SF2_SOUND_LOOPS), "mixer layout");

static int complete(const Sf2SoundOutput *o) { return o && o->free_channel && o->play && o->stop; }

int32_t sf2_sound_play(Sf2SoundMixer *mixer, const Sf2SoundOutput *output, uint32_t sound, float volume, uint32_t looped) {
    if (!mixer || !complete(output) || (looped && mixer->loop_count >= SF2_SOUND_LOOPS)) return -2;
    const int32_t channel = output->free_channel(output->context);                          /* 4a00311c */
    output->play(output->context, channel, sound, (int32_t)(volume * 256.0f), looped ? 1u : 0u);
    if (mixer->recent_count == SF2_SOUND_RECENT) {                                          /* 4a22f624 */
        for (uint32_t i = 1; i < SF2_SOUND_RECENT; ++i) mixer->recent[i - 1u] = mixer->recent[i];
        --mixer->recent_count;
    }
    mixer->recent[mixer->recent_count++] = (Sf2SoundEntry){sound, channel};
    if (looped) mixer->loops[mixer->loop_count++] = (Sf2SoundEntry){sound, channel};        /* 4a22fdc8 */
    return channel;
}

void sf2_sound_stop(Sf2SoundMixer *mixer, const Sf2SoundOutput *output, uint32_t sound) {
    if (!mixer || !complete(output)) return;
    for (uint32_t i = 0; i < mixer->loop_count; ++i) {
        if (mixer->loops[i].sound != sound) continue;                                       /* 4a22dcc0, 4a22d9f0 */
        const int32_t channel = mixer->loops[i].channel;
        for (uint32_t k = i + 1u; k < mixer->loop_count; ++k) mixer->loops[k - 1u] = mixer->loops[k];
        --mixer->loop_count;
        output->stop(output->context, channel);
        return;
    }
    for (uint32_t i = 0; i < mixer->recent_count; ++i)
        if (mixer->recent[i].sound == sound) output->stop(output->context, mixer->recent[i].channel);
}

void sf2_sound_stop_loops(Sf2SoundMixer *mixer, const Sf2SoundOutput *output) {
    if (!mixer || !complete(output)) return;
    for (uint32_t i = 0; i < mixer->loop_count; ++i) output->stop(output->context, mixer->loops[i].channel);
    mixer->loop_count = 0u;
}
