#ifndef SF2_FIGHT_HIT_H
#define SF2_FIGHT_HIT_H

#include "sf2/fight_cycle.h"
#include "sf2/perk_rating.h"

#ifdef __cplusplus
extern "C" {
#endif

/* SF2 1.9.38: what a strike does to the fighter it lands on.
 *
 *   0x4a499d68(attacker, target, Attack)      impulse turned by the facing
 *   0x4a499740(target, ...)                   the record +0x14c..+0x1dc:
 *     +0x71c += 1; Hit name of the frame (0x4a4708b0); IgnoresBlock drops the
 *     live Block intervals (0x4a44e518); block = a live interval of type 5;
 *     Defense of the Attack, of the edge or of the settings; combo
 *     (0x4a48a5fc); critical (0x4a494e44, 0x4a6ad6c4: two draws); damage
 *     0x4a4984f8; shock 0x4a498000; +0x6f8 = 1
 *   0x4a40fab0(Fight, record)                 the same call, before the trackers:
 *     first blood +0x1c0, HitEffect request +0x6b4..+0x6d0, HP 0x4a6d541c,
 *     Lifesteal 0x4a40a34c, magic charge 0x4a4983a4, +0x215/+0x216, events
 *     Hit 6 and Strike 7
 *   0x4a4a04a4 twice, 0x4a4a09d4              damage memory of the AI
 *
 * Every shock test starts the generator of the fight anew from the clock
 * (0x4a20f120 -> s3eTimerGetUTC), so what follows a hit depends on the time
 * of the hit. The clock is an input here.
 *
 * Absent, with the reason in the caller: PerkManager events 5..8 (refused
 * when a Perk is attached), statistics 0x4a3fe61c / 0x4a3fc928 and round
 * rules 0x4a40ac1c / 0x4a3f452c / 0x4a3f460c, the message and camera of a
 * critical or head hit (reported to the listener), raids (type 0x15).
 * Refused: IgnoresBlock with names. Freestanding, no allocation. */

/* An attribute and what one point of it is worth. ARM32: 12 bytes. */
typedef struct {
    Sf2ItemText attribute;
    float base;
} Sf2FightCoefficient;

/* internalSettings.xml as 0x4a6a8028 leaves it. ARM32: 128 bytes. */
typedef struct {
    Sf2FightCoefficient damage_factor;      /* 0x4a6af388, 0x4a6b18f4 */
    Sf2FightCoefficient block_damage;       /* 0x4a6b1694 */
    Sf2FightCoefficient critical_damage;    /* 0x4a6b172c */
    Sf2FightCoefficient critical_chance;    /* 0x4a6b1b88 */
    Sf2FightCoefficient lifesteal;          /* 0x4a6b15fc */
    Sf2FightCoefficient shock_critical;     /* 0x4a6b1db0 +0x8 */
    Sf2FightCoefficient shock_head;         /* +0x18 */
    float shock_threshold;                  /* +0x0 */
    float frame_reduction;                  /* +0x4: Sf2Fight.frame_time_bits */
    int32_t loosening_delay;                /* +0x28 */
    int32_t damage_factor_max;              /* 0x4a6af39c */
    Sf2ItemText block_defense;              /* 0x4a6b198c */
    Sf2ItemText default_defense;            /* 0x4a6b17c4 */
    uint32_t combo_hits, combo_time;        /* 0x4a6aeca8, 0x4a6aec94 */
    uint32_t counter_punches;               /* 0x4a6aec58 */
} Sf2FightHitSettings;

/* ComboCounter +0x690. ARM32/native: 20 bytes. */
typedef struct {
    uint32_t shown;     /* +0x8 */
    uint32_t hits;      /* +0xc */
    uint32_t time;      /* +0x10 */
    uint32_t last;      /* +0x14 */
    uint32_t active;    /* byte +0x18 */
} Sf2HitCombo;

/* 0x4a48a58c and 0x4a48a5fc: 1 when the original notifies its listener. */
uint32_t sf2_hit_combo_tick(Sf2HitCombo *combo, const Sf2FightHitSettings *settings);
uint32_t sf2_hit_combo_add(Sf2HitCombo *combo, const Sf2FightHitSettings *settings);

/* The record of the last hit, ModelObject +0x170..+0x1dc. Edges are scene
 * edge index + 1, 0 for an Attack without parts. ARM32: 92 bytes. */
typedef struct {
    Sf2Vec3 point, nearest;     /* +0x170, +0x17c */
    Sf2Vec3 impulse;            /* +0x188 */
    uint32_t target_edge;       /* +0x194 */
    uint32_t attacking_edge;    /* +0x198 */
    uint32_t move;              /* +0x19c: the attacker's Move, number + 1 */
    float base;                 /* +0x1a0 */
    float damage;               /* +0x1a4: taken from the health */
    float total;                /* +0x1a8: computed */
    Sf2ItemText defense;        /* +0x1ac */
    Sf2MoveText name;           /* +0x158 */
    uint32_t from_player;       /* +0x1b8: the target is not the player */
    uint32_t combo;             /* +0x1dc */
    uint8_t first;              /* +0x1c0: first blood of the fight */
    uint8_t head;               /* +0x1c1 */
    uint8_t block;              /* +0x1c2 */
    uint8_t critical;           /* +0x1c3 */
    uint8_t shock;              /* +0x1c4 */
    uint8_t disarm;             /* +0x1c5 */
    uint8_t fatal;              /* +0x1c6 */
    uint8_t present;            /* a hit has been recorded (+0x1cc) */
} Sf2HitRecord;

/* +0x6b4..+0x6d0, what a HitEffect Action shows. ARM32/native: 32 bytes. */
typedef struct {
    Sf2Vec3 point, direction;
    float speed;                /* 1/120, 1/60 for a critical hit */
    uint32_t present;
} Sf2HitEffectRequest;

/* What 0x4a49b8d8 and the ModelInfo add to a Sf2FightModel. info, half_life
 * and wears_shock_weapon belong to the caller; the rest is set by
 * sf2_fight_hit_model_init. Holds pointers into itself: do not move. */
typedef struct {
    const Sf2PerkRatingModel *info;     /* attributes +0x1d8, align rules +0x30 */
    float half_life;                    /* *(0x4a4430a4(AI)), 0 without a Tactic */
    float health;                       /* attributes +0x1a8, shared with the context */
    Sf2HitRecord record;
    Sf2HitEffectRequest effect;
    Sf2HitCombo combo;
    uint32_t received;                  /* +0x234 */
    uint32_t combo_received;            /* +0x68c */
    uint32_t landed, criticals;         /* tracker +0x1c, +0x20 */
    float magic;                        /* +0x6ec; the count +0x6f0 is bullets[0] of the context */
    float damage_scale, rating_scale;   /* +0x678, +0x6ac */
    float impulse_scale[3];             /* +0x764.. */
    float effect_scale;                 /* +0x770 */
    float extra_damage;                 /* +0x774 */
    uint32_t combo_time;                /* +0x1f8: Combo.Time of my last Attack */
    uint8_t wears_shock_weapon;         /* the weapon is the one a shock leaves */
    uint8_t invulnerable;               /* +0x676 */
    uint8_t loosening;                  /* +0x660 */
    uint8_t shocked;                    /* +0x661 */
    uint8_t dead;                       /* attributes +0x106 */
    uint8_t untouched;                  /* attributes +0x107 */
    uint8_t unhurt;                     /* attributes +0x10a */
    uint8_t perks;                      /* SF2_FIGHT_PERK_*, set by the caller after init */
    Sf2MoveEventHitPart part;           /* name of the hit for the events */
    Sf2MoveEventHitInterval interval;
    Sf2MoveEventHitContext hit, strike;
} Sf2FightHitModel;

/* Caller-owned per Move, in Sf2Fight.moves order. */
#define SF2_FIGHT_MOVE_NO_CHARGE 1u     /* byte +0x148: no magic charge */
/* The rule <DamageFactor> of a battle (0x4a4af2a4 writes +0x28..+0x3c of every Attack of the Move, 0x4a470610 reads them): the blows of this
 * Move take nothing, of the player and of his opponent. Every Factor of stages.xml is 0 or 1. TOLD: a rule has spoken, the later ones do not. */
#define SF2_FIGHT_MOVE_VAIN(player) ((player) ? 2u : 4u)
#define SF2_FIGHT_MOVE_TOLD(player) ((player) ? 8u : 16u)
#define SF2_FIGHT_MOVE_RULED 30u

typedef void (*Sf2FightHitNotify)(void *context, uint32_t target, const Sf2HitRecord *record);
typedef void (*Sf2FightHitEffect)(void *context, uint32_t target, const Sf2HitEffectRequest *effect,
    float scale, const Sf2MoveUpdateAction *action);

/* Everything is borrowed. models has one entry per Sf2Fight.models.
 * ARM32: 52 bytes. */
typedef struct Sf2FightHits Sf2FightHits;
struct Sf2FightHits {
    const Sf2FightHitSettings *settings;
    const Sf2PerkRatingSettings *rating;
    const uint8_t *move_flags;          /* one byte per Sf2Fight.moves */
    Sf2FightHitModel *models;
    uint32_t blood;                     /* byte +0x284: somebody was hurt */
    uint32_t no_damage;                 /* battle type +0x140 is 0 */
    uint32_t drop_weak;                 /* 0x4a51b888() == 0: Weak parts fall after counter_punches hits */
    uint32_t (*clock)(void *context);   /* low word of s3eTimerGetUTC, required */
    Sf2FightHitNotify notify;           /* after the hit, may be NULL */
    Sf2FightHitEffect effect;           /* 0x4a40a31c, may be NULL */
    void *context;
    uint32_t eclipse, raid;             /* Sf2PerkRatingEnv */
};

/* model->move.producer.owner must be set. health is also its maximum (1). */
Sf2AnimResult sf2_fight_hit_model_init(Sf2FightHitModel *hit, Sf2FightModel *model,
    const Sf2PerkRatingModel *info, float health, uint32_t wears_shock_weapon);

/* ObfuscatedFloat 0x4a27ca8c with the key of the context. */
void sf2_fight_set_health(Sf2MoveContextModel *model, float value);
/* 0x4a497298 -> 0x4a6d541c, then 0x4a6d54b8: between 0 and the whole health, dead at 0. */
void sf2_fight_change_health(Sf2FightHitModel *hit, Sf2FightModel *model, float by);
/* 0x4a496f30, only by the rule RechargeMagicEachRound: no charge, then <InitialCharge> of his attributes; a whole one becomes the count. */
void sf2_fight_start_charge(const Sf2FightHits *hits, Sf2FightHitModel *hit, Sf2FightModel *model);

/* 0x4a4984f8. */
Sf2AnimResult sf2_hit_damage(const struct Sf2FightHits *hits, const Sf2FightHitModel *attacker,
    const Sf2FightHitModel *target, const Sf2Attacks *attacks, const Sf2Attack *attack,
    Sf2ItemText defense, uint32_t block, uint32_t critical, float *damage);

/* 0x4a499d68 whole, for models[attacker] striking models[target] with the
 * live Attack at interval contact->interval. A refusal writes nothing. */
Sf2AnimResult sf2_fight_hit(const Sf2Fight *fight, const Sf2FightEnemies *enemies, struct Sf2FightHits *hits,
    const Sf2FightContact *contact);

/* 0x4a49b228 (+0x218: 0x4a4950d4, 0x4a44eeac, 0x4a44efe8) and 0x4a49b3d0
 * (+0x6f8 of a fighter that already falls), before the rest of the update.
 * pending is nonzero when a chosen Move will be loaded in this update. */
Sf2AnimResult sf2_fight_hit_model_enter(const Sf2Fight *fight, Sf2FightModel *model, Sf2FightHitModel *hit,
    uint32_t pending);

#ifdef __cplusplus
}
#endif

#endif
