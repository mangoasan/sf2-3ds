#ifndef SF2_MOVE_SOUND_H
#define SF2_MOVE_SOUND_H

#include "sf2/move_manager_update.h"

#ifdef __cplusplus
extern "C" {
#endif

/* SF2 1.9.38 sound Actions: the bodies behind Action vtable+8.
 *
 *   Sound 0x4a455f44 -> 0x4a4965b0(model, action):
 *       if (!0x4a455fa8(action, *(model+0x1f4)+0xc0)) return;      Voice
 *       0x4a2302e8(name +0x1c, looped byte +0x38, volume +0x3c);
 *   RandomSound 0x4a4547c4 -> 0x4a49661c(model, action):
 *       if (!0x4a4548dc(action, *(model+0x1f4)+0xc0)) return;      Voice
 *       i = 0x4a20ef80(0x4a8faea0, count);     two steps of the generator the
 *                                              Move selector draws from
 *       0x4a2302e8(names[i], 0, 1.0f);
 *   StopSound 0x4a45765c -> 0x4a496604(model, action): 0x4a22e110(name +0x1c)
 *
 * A Voice that does not match leaves the generator untouched. Sounds nested
 * in a RandomSound give only their Name: their other attributes are not read.
 *
 * The boundary is the call of 0x4a2302e8 / 0x4a22e110 (file name, channel,
 * platform mixer): it becomes one Sf2MoveSoundCall. Nothing above it is
 * replaced. The handle 0x4a2302e8 returns is not used by the Actions. */

/* Required for every SOUND, RANDOM_SOUND and STOP_SOUND Action of a call that
 * takes an Sf2MoveAudio: action must be the first member of one of these.
 * ARM32: 48 bytes. */
typedef struct {
    Sf2MoveUpdateAction action;
    Sf2MoveText voice;          /* +0x2c (Sound, RandomSound) */
    const Sf2MoveText *names;   /* +0x1c: one name, or the RandomSound list */
    uint32_t name_count;
    float volume;               /* +0x3c (Sound) */
    uint8_t any_voice;          /* +0x28: the Voice attribute is absent */
    uint8_t looped;             /* +0x38 (Sound); AddBullets: 1, name_count is its Value (int32). 0: a pack from before magic, nothing happens */
    uint8_t reserved[2];
} Sf2MoveSoundAction;

/* Required for every model of a call that takes an Sf2MoveAudio.
 * ARM32: 292 bytes. */
typedef struct {
    Sf2MoveUpdateModel model;
    Sf2MoveText voice;          /* attributes +0xc0: "Male", "Female", "" */
} Sf2MoveVoicedModel;

enum { SF2_MOVE_SOUND_PLAY = 0, SF2_MOVE_SOUND_STOP = 1 };

/* Arguments of 0x4a2302e8 (PLAY) or 0x4a22e110 (STOP: name only).
 * ARM32: 12 bytes. */
typedef struct {
    const Sf2MoveText *name;    /* borrowed from the Action */
    float volume;
    uint8_t kind;               /* SF2_MOVE_SOUND_* */
    uint8_t looped;
    uint8_t reserved[2];
} Sf2MoveSoundCall;

/* Same rules as Sf2MoveUpdateNotify. Its position among the other
 * notifications is the original order. May be NULL: the Voice test and the
 * draws still happen. */
typedef struct {
    void (*notify)(void *context, const Sf2MoveSoundCall *call);
    void *context;
} Sf2MoveAudio;

/* 0x4a455fa8 = 0x4a4548dc: any_voice, or equal bytes and length. */
uint32_t sf2_move_sound_voice(const Sf2MoveSoundAction *action, const Sf2MoveText *voice);

/* One body up to its final call. *audible = 0 when the Voice refuses; call is
 * then unchanged. SF2_ANIM_UNSUPPORTED for a RandomSound without names (the
 * original reads a NULL vector), SF2_ANIM_RANGE for a draw equal to the count
 * (it reads past the vector); no writes then, the generator included. */
Sf2AnimResult sf2_move_sound_resolve(const Sf2MoveSoundAction *action, const Sf2MoveText *voice,
    uint32_t *random_state, Sf2MoveSoundCall *call, uint32_t *audible);

/* sf2_move_manager_update with the three sound bodies. Every model must be an
 * Sf2MoveVoicedModel and every sound Action an Sf2MoveSoundAction. Sounds
 * draw from manager->random_state before the selection of the same update, so
 * they change which Move is chosen. With a NULL audio this is
 * sf2_move_manager_update: sound Actions are refused. */
Sf2AnimResult sf2_move_manager_update_audio(Sf2MoveManager *manager,
    const Sf2PerkManager *perks, const Sf2MoveAudio *audio,
    Sf2MoveUpdateResult *results, Sf2MoveUpdateStats *stats);

/* Model listener 0x4a49446c: vtable+8(action, model) of every selected
 * Action, in order. actions/indices are the list and the selection that
 * sf2_actions_dispatch (0x4a44eff8, frame Actions) notifies; NULL indices run
 * the whole list. The whole selection is checked first: a refusal
 * (UNSUPPORTED method, RANGE index or draw) writes nothing. ran is optional. */
Sf2AnimResult sf2_move_manager_run_actions(Sf2MoveManager *manager, Sf2MoveUpdateModel *model,
    Sf2MoveUpdateAction *const *actions, uint32_t action_count,
    const uint32_t *indices, uint32_t count, const Sf2MoveAudio *audio, uint32_t *ran);

/* Both calls for models with the enemy relation: contexts, producers and
 * Delete (its target, and the enemy's tracker folded before the own one).
 * enemies NULL is the call above, which refuses them. The inner selector of
 * a chained list consults the AI when there is an enemy: refused. */
Sf2AnimResult sf2_move_manager_update_enemies(Sf2MoveManager *manager,
    const Sf2PerkManager *perks, const Sf2MoveAudio *audio, const Sf2MoveEnemies *enemies,
    Sf2MoveUpdateResult *results, Sf2MoveUpdateStats *stats);
Sf2AnimResult sf2_move_manager_run_actions_enemies(Sf2MoveManager *manager, Sf2MoveUpdateModel *model,
    Sf2MoveUpdateAction *const *actions, uint32_t action_count,
    const uint32_t *indices, uint32_t count, const Sf2MoveAudio *audio, const Sf2MoveEnemies *enemies,
    uint32_t *ran);

/* HitEffect 0x4a4540a8 -> 0x4a496444(model, action) of an event Action or a
 * Trigger: the callee reads the hit of the model (fight_hit.h). Same rules as
 * Sf2MoveUpdateNotify. create_player: CreatePlayer 0x4a45281c of a Trigger
 * (BombStart) or of an event Action; it may register a model, which takes no
 * part in the rest of this update; NULL refuses it as before. ARM32: 12 bytes. */
typedef struct {
    void (*hit_effect)(void *context, Sf2MoveUpdateModel *model, const Sf2MoveUpdateAction *action);
    void *context;
    Sf2AnimResult (*create_player)(void *context, Sf2MoveUpdateModel *model, const Sf2MoveUpdateAction *action);
} Sf2MoveEffects;

/* The update above; effects NULL refuses HitEffect as before. */
Sf2AnimResult sf2_move_manager_update_effects(Sf2MoveManager *manager,
    const Sf2PerkManager *perks, const Sf2MoveAudio *audio, const Sf2MoveEnemies *enemies,
    const Sf2MoveEffects *effects, Sf2MoveUpdateResult *results, Sf2MoveUpdateStats *stats);

/* The update above with a brain for chained lists (move_inner.h); minds NULL is
 * the call above. The safety pass before the first Action payload cannot look
 * behind the draws of a brain: it stops at the first chained list, and a
 * refusal after that point loses the frame in the selection. The chosen index
 * of a result is the one in the model's candidate list. */
Sf2AnimResult sf2_move_manager_update_minds(Sf2MoveManager *manager,
    const Sf2PerkManager *perks, const Sf2MoveAudio *audio, const Sf2MoveEnemies *enemies,
    const Sf2MoveEffects *effects, const Sf2MoveMinds *minds,
    Sf2MoveUpdateResult *results, Sf2MoveUpdateStats *stats);

#ifdef __cplusplus
}
#endif

#endif
