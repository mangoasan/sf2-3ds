#ifndef SF2_FIGHT_AI_H
#define SF2_FIGHT_AI_H

#include "sf2/fight_hit.h"

#ifdef __cplusplus
extern "C" {
#endif

/* SF2 1.9.38: a fighter that decides by itself, for a Tactic of Type "Random"
 * (Beginner), which weighs the Moves it could start now.
 *
 *   0x4a4954dc(model) in every Fight update, behind hits and contexts
 *     attributes +0x8e, round stage 2, Tactic +0x14 == 1;
 *     the delay +0x664 counts down; at 0 it becomes -1 and
 *     KeyPressed with the chained byte is posted for the same frame
 *       -> candidates with every Keys condition open (0x4a4884f0), without
 *          strikes while the BeginnerCheat spares the enemy (0x4a488984)
 *       -> 0x4a4872c0: Tactics conditions, the weighted draw 0x4a435a14, then
 *          the best Move of the same keys
 *   the delay: 0 when the fight begins (0x4a495138) and whenever the enemy
 *     starts a Move (0x4a494548), drawn when an interval of <Random> ends
 *
 *   0x4a494548 tells the brains of a started Move:
 *     the enemy's   0x4a442580: the Move, 6 + 2 draws 0x4a442428, 0x4a435d78
 *     its own       0x4a4422f0
 *   only tables (Type "Tabular", 0x4a449898) read those draws, but they move the
 *   generator the Move selector uses.
 *
 * Absent: Tabular Tactics (fight_tactic_table.h); AnimationFactors and the lists +0x48, +0x54 of a
 * number (the compiler of a Tactic refuses them); IgnoredEnemyAnimations, empty
 * in the shipped file; brain +0x48, only counted by tables; children of the
 * enemy. Freestanding, no allocation. */

/* 0x4a4399d8: base drawn towards limit (the sum is positive) or antilimit. The
 * words +0x0..+0x38 of the original. ARM32/native: 60 bytes. */
typedef struct {
    float base;
    float counter, hit;                     /* CounterFactor, HitFactor of the enemy's Move */
    float health, enemy_health;             /* of what is missing from 1 */
    float enemy_frame, magic, ranged;
    float damage, child_frame, distance;
    float limit, antilimit, shift;
    uint32_t linear;                        /* 1 within -1..1, 0 by powers of two, others give 0 */
} Sf2TacticValue;

/* The 0x38 bytes 0x4a44218c fills; Moves as numbers, 0 for none.
 * ARM32/native: 52 bytes. */
typedef struct {
    float counter, hit;                     /* damage memory of the enemy's last Move */
    float health, enemy_health;
    int32_t enemy_frame;                    /* ModelAnimation +0x74 while it plays */
    int32_t ranged;                         /* 1 for "NoRanged", else -1 */
    int32_t magic;                          /* +0x6f0 */
    uint32_t reserved;
    float damage;
    int32_t child_frame;
    float distance;                         /* between the DistanceNodes along X */
    uint32_t own_move, enemy_move;          /* playing now */
} Sf2TacticState;

/* <AnimationWeights><Animation>. ARM32: 68 bytes. */
typedef struct {
    Sf2MoveText animation;                  /* a name of the Move, empty: any */
    Sf2TacticValue value;
} Sf2TacticWeight;

/* ARM32: 376 bytes. */
typedef struct {
    float half_life, memory;                /* <Memory Strikes RoundFactor> */
    const Sf2TacticWeight *weights;
    uint32_t weight_count;
    Sf2TacticValue distance_error[2], frame_error[2], response_delay[2];    /* Min, Max */
} Sf2Tactic;

/* Longest list a brain weighs: every Move of a loadout offered at once, plus
 * the one drawn by priority, which stands in it twice. */
#define SF2_FIGHT_AI_CANDIDATES 256u

float sf2_tactic_value(const Sf2TacticValue *value, const Sf2TacticState *state);

/* Its two halves; 0x4a4399d8 adds the AnimationFactors between them. */
float sf2_tactic_sum(const Sf2TacticValue *value, const Sf2TacticState *state);
float sf2_tactic_shape(const Sf2TacticValue *value, float sum);

/* vcvt.s32.f32; 0x4a20ee30; low + unit * (high - low) of two numbers. */
int32_t sf2_tactic_int(float value);
float sf2_tactic_unit(uint32_t *random_state);
float sf2_tactic_between(const Sf2TacticValue value[2], const Sf2TacticState *state, uint32_t *random_state);

/* 0x4a435a14 over weights already matched to Moves: row[i] is the number of
 * the weight of candidate i + 1, 0 for none. *picked is SF2_MOVE_SELECT_NONE
 * for -1. Draws only when the weights, cut to integers, add up to more than 0. */
void sf2_tactic_pick(const Sf2Tactic *tactic, const Sf2TacticState *state, const uint8_t *row, uint32_t count,
    uint32_t *random_state, uint32_t *picked);

/* The brain +0x634. tactic, rows, node, ranged and cheat belong to the caller.
 * ARM32: 120 bytes. */
typedef struct {
    const Sf2Tactic *tactic;                /* +0x6c; NULL: no AI (+0x8e is 0) */
    uint8_t *rows;                          /* per Sf2Fight.moves: weight number + 1 */
    uint32_t node;                          /* DistanceNode in the scene of this model */
    int32_t ranged;
    uint32_t cheat;                         /* attributes +0x109 */
    uint32_t enemy_move;                    /* +0x54 */
    uint32_t own_move;                      /* +0x58 */
    float chances[6];                       /* +0xa8..+0xbc */
    float distance_error;                   /* +0x5c */
    int32_t frame_error;                    /* +0x60 */
    int32_t response;                       /* +0x4c */
    Sf2TacticState seen;                    /* the last state, for inspection */
    struct Sf2TableMind *table;             /* fight_tactic_table.h; its tables are NULL for a Random Tactic */
} Sf2FightMind;

/* TacticEquivalent: what a brain remembers instead of a Move. */
typedef struct {
    uint32_t move, instead;                 /* numbers in Sf2Fight.moves, from 1 */
} Sf2TacticEquivalent;

/* Everything is borrowed; one mind per Sf2Fight.models. ARM32: 24 bytes. */
typedef struct Sf2FightAi Sf2FightAi;
struct Sf2FightAi {
    Sf2FightMind *minds;
    const Sf2MoveRegistryMove *const *registry;     /* in Sf2Fight.moves order */
    const Sf2TacticEquivalent *equivalents;
    uint32_t equivalent_count;
    float threshold;                        /* <BeginnerCheat Treshold> */
    uint32_t decisions;                     /* events posted by 0x4a4954dc */
};

/* Finds the node of every model, fills the rows of every mind with a Tactic
 * (move_count bytes each) and clears the rest. Refused: more than 254 weights, a missing node, a
 * Move without names. */
Sf2AnimResult sf2_fight_ai_init(Sf2FightAi *ai, const Sf2Fight *fight, Sf2MoveText node);

/* The rows of one mind for its Tactic. */
Sf2AnimResult sf2_fight_ai_weigh(const Sf2Fight *fight, Sf2FightMind *mind);

/* ---- for fight_cycle.c ---- */

/* 0x4a494548 behind the event: starter has just begun the Move that is current. */
Sf2AnimResult sf2_fight_ai_started(Sf2FightAi *ai, const Sf2Fight *fight, const Sf2FightEnemies *enemies,
    const Sf2FightHits *hits, uint32_t starter);

/* 0x4a4954dc for every model, then the answers of 0x4a488984 for this frame. A
 * model with tables reads its prepared contexts here. */
Sf2AnimResult sf2_fight_ai_think(Sf2FightAi *ai, const Sf2Fight *fight, const Sf2FightEnemies *enemies, const Sf2FightHits *hits);

/* Not original code: the Moves that play now, for a brain put on in the middle of a fight. */
void sf2_fight_ai_recall(const Sf2FightAi *ai, const Sf2Fight *fight, uint32_t i, Sf2FightMind *mind);

/* Some model has tables. */
uint32_t sf2_fight_ai_reads(const Sf2FightAi *ai, uint32_t model_count);

/* 0x4a44218c of model i; whole 0 is the shorter state of 0x4a442428, which _draw
 * runs: the six chances and both errors anew. */
Sf2AnimResult sf2_fight_ai_look(const Sf2FightAi *ai, const Sf2Fight *fight, const Sf2FightEnemies *enemies,
    const Sf2FightHits *hits, uint32_t i, uint32_t whole, Sf2TacticState *state);
Sf2AnimResult sf2_fight_ai_draw(Sf2FightAi *ai, const Sf2Fight *fight, const Sf2FightEnemies *enemies,
    const Sf2FightHits *hits, uint32_t i);

/* What the callbacks of Sf2MoveMinds get. ARM32: 16 bytes. */
typedef struct {
    Sf2FightAi *ai;
    const Sf2Fight *fight;
    const Sf2FightEnemies *enemies;
    const Sf2FightHits *hits;
} Sf2FightAiFrame;

/* The brain of 0x4a4872c0; frame must outlive the result. */
Sf2MoveMinds sf2_fight_ai_minds(Sf2FightAiFrame *frame);

#ifdef __cplusplus
}
#endif

#endif
