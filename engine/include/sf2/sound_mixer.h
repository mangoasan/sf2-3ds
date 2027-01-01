#ifndef SF2_SOUND_MIXER_H
#define SF2_SOUND_MIXER_H
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
/* What stands between the sound Actions and the channels: 4a2302e8 (play, with
 * 4a00311c), 4a22e110 (stop by name) and 4a22e068 (stop what loops).
 *
 * The original remembers the channels of the last ten sounds and of every looped
 * one. Stopping a name that loops stops its first looped channel; any other name
 * stops every remembered channel of that name, even one that plays something else
 * by now. The channels belong to the platform (s3eSound there, NDSP here). */
enum { SF2_SOUND_RECENT = 10, SF2_SOUND_LOOPS = 16 };       /* 0x4a8f3f94 = 10; the loops have no limit there */

typedef struct { uint32_t sound; int32_t channel; } Sf2SoundEntry;

typedef struct {
    uint32_t recent_count, loop_count;
    Sf2SoundEntry recent[SF2_SOUND_RECENT];     /* 0x4a8fb1fc, oldest first */
    Sf2SoundEntry loops[SF2_SOUND_LOOPS];       /* 0x4a8fb1f0 */
} Sf2SoundMixer;

/* All required. sound is the number the caller gave; volume is 0..256 (s3e). */
typedef struct {
    int32_t (*free_channel)(void *context);     /* s3eSoundGetFreeChannel, -1: none */
    void (*play)(void *context, int32_t channel, uint32_t sound, int32_t volume, uint32_t looped);
    void (*stop)(void *context, int32_t channel);
    void *context;
} Sf2SoundOutput;

/* A known sound at volume 0..1. Returns the channel, as the original does, even
 * -1: it plays on no channel but is remembered all the same. A sound whose file
 * is missing is played with no samples there and remembered too. -2: the
 * arguments are missing or there are more than SF2_SOUND_LOOPS looped sounds. */
int32_t sf2_sound_play(Sf2SoundMixer *mixer, const Sf2SoundOutput *output, uint32_t sound, float volume, uint32_t looped);
void sf2_sound_stop(Sf2SoundMixer *mixer, const Sf2SoundOutput *output, uint32_t sound);
void sf2_sound_stop_loops(Sf2SoundMixer *mixer, const Sf2SoundOutput *output);
#ifdef __cplusplus
}
#endif
#endif
