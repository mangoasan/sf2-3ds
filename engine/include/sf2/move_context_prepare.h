#ifndef SF2_MOVE_CONTEXT_PREPARE_H
#define SF2_MOVE_CONTEXT_PREPARE_H
#include "sf2/move_context.h"
#include "sf2/input_history.h"

/* Concrete borrowed fields, not getter replies. Only the base ModelObject
 * vtable (class_kind=1, +8 -> 4a494070) and non-NULL ModelAnimation are
 * supported. Parent and the LAST child may be present; enemy must be NULL.
 * intervals models ModelAnimation+8; names follows move_context.h.
 * health_words is the actual two-word ObfuscatedFloat at attributes+1a8;
 * key is the initialized process key (cold initialization is unsupported).
 * model_storage/variables reference embedded model+170/attributes+160.
 * Input history belongs to this model and must not alias the destination. */
typedef struct Sf2MoveContextModel Sf2MoveContextModel;
/* class_kind of a child, class 0x4a8d16d0: +8 is 0x4a4a0f00 and answers 1. */
#define SF2_MOVE_CONTEXT_WEAPON 0x4a4a0f00u
struct Sf2MoveContextModel {
    Sf2MoveContextAnimationModel names;
    const Sf2MoveLiveInterval *intervals;
    uint32_t interval_count;
    Sf2InputHistory *input;
    const Sf2MoveContextModel *enemy;
    const Sf2MoveContextModel *parent;
    const Sf2MoveContextModel *const *children;
    uint32_t child_count;
    const void *model_storage;
    const void *variables;
    Sf2MoveText ranged_name; /* attributes+e4 item's name+7c; present below */
    uint32_t ranged_present;
    uint32_t health_words[2];
    uint32_t health_key;
    uint32_t health_key_initialized;
    uint32_t class_kind;
    int32_t sign;           /* signed byte ModelAnimation+54, sign-extended */
    uint32_t animation_latch; /* byte +50 */
    uint32_t animation_frame; /* word +5c, used only with nonzero latch */
    int32_t physics_frame;  /* physics+34 */
    int32_t round_stage;    /* model+210 */
    int32_t bullets[2];     /* model+6f0/+6f4 */
    int32_t round_end;      /* attributes+100 */
    float max_health;      /* attributes+fc */
    float remaining;       /* model+188, vcvt.s32.f32 */
    uint8_t player_one;    /* attributes+8d, raw byte */
    uint8_t keys_check;    /* model+214, raw byte */
    uint8_t round_over;    /* attributes+105, raw byte */
    uint8_t round_won;     /* attributes+104, raw byte */
};

/* Complete fields written by 4853d0 on the no-Fight/no-enemy base-model
 * path. Unwritten fields of condition retain their values, including mods,
 * Move names, direction and model_name. Existing condition layout unchanged.
 * Lists and references stay borrowed as in move_context.h. keys points into
 * the destination's own key_view, borrowing the model's published input. Do
 * not copy/move the destination while any consumer holds its key_view. */
typedef struct {
    Sf2MoveConditionContext condition;
    Sf2KeyInfo key_view;
    const Sf2MoveLiveInterval *related_intervals[2]; /* Enemy, Parent */
    uint32_t related_interval_counts[2];
    int32_t signs[4];       /* Me, Enemy, Parent, Child */
    uint32_t frames[4];     /* Me, Enemy, Parent, Child */
    Sf2MoveContextAnimationData data[4]; /* Me, Enemy, Parent, Child */
    const void *model_storage;
    const void *variables[2]; /* Me, Enemy */
    int32_t ranged_status;
    int32_t remaining;
    uint8_t has_enemy;
    uint8_t model_kind;
    uint8_t reserved[2];
} Sf2MoveContextPrepared;

#ifdef __cplusplus
extern "C" {
#endif
/* 4a4853d0 from its entry through normal return with Fight=NULL and no
 * enemy. Active Fight, enemy, other virtual classes or cold key return
 * UNSUPPORTED before writes; invalid borrowed fields/checksum return
 * ARGUMENT before writes (the original aborts on bad checksum).
 * This is not 486d88, the candidate producer, or fighter integration. */
Sf2AnimResult sf2_move_context_prepare_detached(Sf2MoveContextPrepared *out,
    const Sf2MoveContextModel *model, const void *fight);
/* The same with model->enemy read (NULL included), Fight=NULL: has_enemy,
 * Enemy variables, sign, interval list, physics byte, live pivot and names.
 * The enemy's lists stay borrowed and are read live, as in the original. */
Sf2AnimResult sf2_move_context_prepare_detached_enemy(Sf2MoveContextPrepared *out,
    const Sf2MoveContextModel *model);
#ifdef __cplusplus
}
#endif
#endif
