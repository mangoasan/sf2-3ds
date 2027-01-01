#ifndef SF2_FIGHT_ROUND_H
#define SF2_FIGHT_ROUND_H

#include "sf2/fight_hit.h"
#include "sf2/input_dispatch.h"

#ifdef __cplusplus
extern "C" {
#endif

/* SF2 1.9.38: the rounds of a fight between two fighters.
 *
 *   label "ROUND n" (the scene is hidden, the fighters stand at their places)
 *     0x4a416204 -> stage 1, RoundStageStart: StartStance Moves; both start in
 *     one frame and 0x4a40b66c moves the pair under the camera
 *   both stances ended (0x4a40ebe4) -> label "FIGHT"
 *     0x4a40a010 -> stage 2: controls on, the key pressed before is played,
 *     the round timer runs
 *   0x4a4162c4: no health left, or less than one second left
 *     -> 0x4a409f04: winner by health (equal: the enemy; the time is over: the
 *     enemy always), one win more, stage 3: Win and Loss Moves; no hits and no contexts from now on
 *   both ended -> results 0x4a408b9c -> next frame: enough wins end the fight
 *     (0x4a40ba9c), else 0x4a40c948 / 0x4a409154 / 0x4a415f98 the next round:
 *     pose of the model file, full health, label again
 *
 * Slow motion (0x4a407f34, 0x4a40a1d0, 0x4a40a0e4): when an Attack begins
 * whose open damage is not less than the enemy's health, the next frame sets
 * the factor 0x4a8f414c to SlowMode until any hit (0x4a40fe34), the end of an
 * Attack or of the round. Once per round and fighter.
 *
 * Absent: rules of the battle (+0x750), a gauntlet of enemies, results screen,
 * equipment put on again between rounds (0x4a414e54; the same here), training
 * and raid battles (types 0 and 0x15), forced falls (0x4a409b08). Freestanding,
 * no allocation. */

/* Fight +0x134. */
enum { SF2_ROUND_STAGE_WAIT = 0, SF2_ROUND_STAGE_START = 1, SF2_ROUND_STAGE_FIGHT = 2, SF2_ROUND_STAGE_END = 3 };

/* Label state +0x144, under the numbers of the original. */
enum {
    SF2_ROUND_LABEL_NONE = 0, SF2_ROUND_LABEL_ROUND = 2, SF2_ROUND_LABEL_FIGHT = 5, SF2_ROUND_LABEL_PERFECT = 6,
    SF2_ROUND_LABEL_GREAT = 7, SF2_ROUND_LABEL_TIME = 9
};

/* Battle, arena and settings. ARM32/native: 60 bytes. */
typedef struct {
    uint32_t rounds;        /* Rounds: wins that end the fight */
    int32_t seconds;        /* RoundTime */
    float recovery;         /* HealthRecovery: health given back before a round */
    uint32_t slow_factor;   /* internalSettings <SlowMode Value>, at least 1 */
    float great;            /* internalSettings <Great MaxHealth> */
    Sf2Vec3 start[2];       /* place of NPivot of the player and the enemy */
    uint32_t round_frames;  /* label ROUND, 0x4a400268: 100 */
    uint32_t label_frames;  /* every other label: 70 */
    float memory[2];        /* *(Tactic + 4) of each AI, 0 without one: 0x4a49ff54 */
} Sf2FightRules;

/* label: SF2_ROUND_LABEL_*, round: number for ROUND. A fight that is over is
 * told with label NONE and the number of the winner in Sf2Fight.models. */
typedef void (*Sf2FightRoundNotify)(void *context, uint32_t label, uint32_t value);

/* Everything up to context is borrowed and set by the caller; the rest
 * belongs to this module. models[0] is the player (+0x6f8, +0x500). */
typedef struct Sf2FightRound Sf2FightRound;
struct Sf2FightRound {
    const Sf2FightRules *rules;
    Sf2Fight *fight;                    /* round_stage and factor are written here */
    const Sf2FightEnemies *enemies;
    Sf2FightHits *hits;
    Sf2InputFight *keys;                /* mode is written here */
    Sf2InputObject *input;              /* one per model, in the same order */
    uint32_t input_count;
    Sf2FightRoundNotify notify;         /* may be NULL */
    void *context;

    uint32_t number;                    /* +0x274 */
    uint32_t wins[2];                   /* attributes +0x110 */
    uint32_t reason;                    /* +0x754: 3 when the time was over */
    uint32_t winner;                    /* +0x7a0 as a model number */
    uint32_t played;                    /* +0x228: frames with the timer on */
    int32_t ticks, seconds;             /* panel +0x128, +0x130 */
    uint32_t label, label_frames;       /* +0x144, +0x128 */
    int32_t label_time;                 /* +0x12c */
    Sf2Vec3 center;                     /* camera target, 0x4a4959c8 */
    uint8_t running;                    /* +0x27c */
    uint8_t clock;                      /* panel +0x158 */
    uint8_t ended;                      /* +0x4ea: both end stances played */
    uint8_t scored;                     /* +0x799 */
    uint8_t over;                       /* +0x4e9: the fight has a winner */
    uint8_t announced;                  /* +0x82c */
    uint8_t recovered;                  /* +0x82e */
    uint8_t slow, slow_next;            /* +0x82d, +0x830 */
    uint8_t slow_left[2];               /* +0x67c of each model */
    uint8_t label_shown;                /* visible byte of the label */
    uint8_t controls;                   /* rules +0x12c */
    uint8_t reserved[3];                /* 0: why a rule of the battle ends the round (2, 4), 1: who wins it then */
};

/* The fight before its first frame: both fighters at their places, label
 * "ROUND 1". The models must be built, linked and armed (fight_hit.h) with no
 * Move pending. */
Sf2AnimResult sf2_fight_round_begin(Sf2FightRound *round);

/* One picture: 0x4a4165f4 from entry to return, the camera target, the label
 * timer. results and stats as in sf2_fight_frame_hits, which runs inside. A
 * refused frame is lost. */
Sf2AnimResult sf2_fight_round_frame(Sf2FightRound *round, Sf2MoveUpdateResult *results, Sf2MoveUpdateStats *stats);

/* The same picture with brains (fight_ai.h); ai NULL is the call above. */
struct Sf2FightAi;
Sf2AnimResult sf2_fight_round_frame_ai(Sf2FightRound *round, struct Sf2FightAi *ai, Sf2MoveUpdateResult *results,
    Sf2MoveUpdateStats *stats);

/* The same picture with weapons (fight_weapon.h): a shock takes one away, the next round gives it back. NULL is the call above. */
struct Sf2FightWeapons;
Sf2AnimResult sf2_fight_round_frame_armed(Sf2FightRound *round, struct Sf2FightAi *ai, struct Sf2FightWeapons *weapons,
    Sf2MoveUpdateResult *results, Sf2MoveUpdateStats *stats);

/* ---- for fight_cycle.c: the Fight listeners of a model and the steps of the
 * Fight update between its models and the MoveManager. ---- */
Sf2AnimResult sf2_fight_round_interval(Sf2FightRound *round, uint32_t model, uint32_t interval, uint32_t begins);
Sf2AnimResult sf2_fight_round_interval_model(Sf2FightRound *round, const Sf2FightModel *model, uint32_t interval, uint32_t begins);
void sf2_fight_round_move_started(Sf2FightRound *round);                        /* 0x4a40e964 */
Sf2AnimResult sf2_fight_round_move_ended(Sf2FightRound *round, uint32_t model); /* 0x4a40ebe4 */
Sf2AnimResult sf2_fight_round_move_ended_model(Sf2FightRound *round, const Sf2FightModel *model);
Sf2AnimResult sf2_fight_round_recenter(Sf2FightRound *round);                   /* 0x4a40b66c */
void sf2_fight_round_slow(Sf2FightRound *round, uint32_t on);                   /* 0x4a40a0e4 */

#ifdef __cplusplus
}
#endif

#endif
