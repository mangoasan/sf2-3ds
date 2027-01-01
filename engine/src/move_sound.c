#include "sf2/move_sound.h"

#include "sf2/random.h"

/* SF2 1.9.38 Voice test 0x4a455fa8/0x4a4548dc and the sound Action bodies
 * 0x4a4965b0, 0x4a49661c, 0x4a496604 up to the audio call. Freestanding. */

uint32_t sf2_move_sound_voice(const Sf2MoveSoundAction *action, const Sf2MoveText *voice)
{
    if (action->any_voice) return 1u;                     /* 4a455fb0 */
    if (voice->length != action->voice.length) return 0u; /* 4a455fd0 */
    for (uint32_t i = 0u; i < voice->length; ++i)         /* 0x4a7a8dc0 */
        if (voice->data[i] != action->voice.data[i]) return 0u;
    return 1u;
}

static int text_ok(const Sf2MoveText *t)
{
    return t->data || !t->length;
}

Sf2AnimResult sf2_move_sound_resolve(const Sf2MoveSoundAction *action, const Sf2MoveText *voice,
    uint32_t *random_state, Sf2MoveSoundCall *call, uint32_t *audible)
{
    if (!action || !call || !audible || (!action->names && action->name_count)) return SF2_ANIM_ARGUMENT;
    uint32_t method = action->action.method;
    if (method == SF2_MOVE_ACTION_STOP_SOUND) {           /* 4a496604: no Voice */
        if (!action->name_count) return SF2_ANIM_ARGUMENT;
        *call = (Sf2MoveSoundCall){action->names, 0.0f, SF2_MOVE_SOUND_STOP, 0u, {0u, 0u}};
        *audible = 1u;
        return SF2_ANIM_OK;
    }
    if (method != SF2_MOVE_ACTION_SOUND && method != SF2_MOVE_ACTION_RANDOM_SOUND) return SF2_ANIM_UNSUPPORTED;
    if (!voice || !text_ok(voice) || !text_ok(&action->voice)) return SF2_ANIM_ARGUMENT;
    uint32_t heard = sf2_move_sound_voice(action, voice);
    if (heard && method == SF2_MOVE_ACTION_SOUND) {
        if (!action->name_count) return SF2_ANIM_ARGUMENT;
        *call = (Sf2MoveSoundCall){action->names, action->volume, SF2_MOVE_SOUND_PLAY, action->looped, {0u, 0u}};
    } else if (heard) {                                   /* 4a49663c */
        if (!random_state) return SF2_ANIM_ARGUMENT;
        if (!action->name_count) return SF2_ANIM_UNSUPPORTED;
        uint32_t state = *random_state;
        uint32_t index = sf2_random_scaled(&state, action->name_count);
        if (index >= action->name_count) return SF2_ANIM_RANGE;
        *random_state = state;
        *call = (Sf2MoveSoundCall){&action->names[index], 1.0f, SF2_MOVE_SOUND_PLAY, 0u, {0u, 0u}};
    }
    *audible = heard;
    return SF2_ANIM_OK;
}

_Static_assert(offsetof(Sf2MoveSoundAction, action) == 0, "action first");
_Static_assert(offsetof(Sf2MoveVoicedModel, model) == 0, "model first");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveSoundAction) == 48, "SoundAction ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveVoicedModel) == 292, "VoicedModel ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveSoundCall) == 12, "SoundCall ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveAudio) == 8, "MoveAudio ARM32");
