#include "sf2/sound_mixer.h"
#include <assert.h>
#include <stdio.h>
static int32_t next = 0, stopped = 0, last_stop = -9, last_volume = 0;
static uint32_t last_loop = 9u;
static int32_t free_channel(void *c) { (void)c; return next++ % 4; }
static void play(void *c, int32_t channel, uint32_t sound, int32_t volume, uint32_t looped) {
    (void)c; (void)channel; (void)sound; last_volume = volume; last_loop = looped;
}
static void stop(void *c, int32_t channel) { (void)c; ++stopped; last_stop = channel; }
int main(void) {
    const Sf2SoundOutput out = {free_channel, play, stop, 0};
    const Sf2SoundOutput broken = {free_channel, 0, stop, 0};
    Sf2SoundMixer mixer = {0};
    assert(sf2_sound_play(0, &out, 1u, 1.0f, 0u) == -2 && sf2_sound_play(&mixer, &broken, 1u, 1.0f, 0u) == -2);
    assert(sf2_sound_play(&mixer, &out, 7u, 0.5f, 0u) == 0 && last_volume == 128 && last_loop == 0u);
    assert(sf2_sound_play(&mixer, &out, 8u, 1.0f, 1u) == 1 && last_loop == 1u);
    assert(sf2_sound_play(&mixer, &out, 7u, 1.0f, 0u) == 2);
    sf2_sound_stop(&mixer, &out, 7u);
    assert(stopped == 2 && last_stop == 2);
    sf2_sound_stop(&mixer, &out, 8u);
    assert(stopped == 3 && last_stop == 1 && mixer.loop_count == 0u);
    sf2_sound_stop(&mixer, &out, 8u);       /* now from the last ten */
    assert(stopped == 4);
    for (uint32_t i = 0; i < 25u; ++i) (void)sf2_sound_play(&mixer, &out, i, 1.0f, 0u);
    assert(mixer.recent_count == SF2_SOUND_RECENT && mixer.recent[0].sound == 15u);
    for (uint32_t i = 0; i < SF2_SOUND_LOOPS; ++i) assert(sf2_sound_play(&mixer, &out, i, 1.0f, 1u) >= 0);
    assert(sf2_sound_play(&mixer, &out, 1u, 1.0f, 1u) == -2);
    stopped = 0;
    sf2_sound_stop_loops(&mixer, &out);
    sf2_sound_stop_loops(0, &out);
    sf2_sound_stop(0, &out, 1u);
    assert(stopped == SF2_SOUND_LOOPS && mixer.loop_count == 0u);
    puts("test_sound_mixer: PASS");
}
