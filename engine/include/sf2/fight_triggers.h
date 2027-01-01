#ifndef SF2_FIGHT_TRIGGERS_H
#define SF2_FIGHT_TRIGGERS_H

#include "sf2/data_tree.h"
#include "sf2/fight_session.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Perks with Triggers in the frame of a fight (docs/FIGHT_TRIGGERS.md).
 *
 * The PerkManager, the modifiers and the string interpreter are perk_*.h;
 * this module reads the definitions of perks.xml from a TREE file
 * (tools/sf2_fight_triggers.py), gives the predicates the live fields of the
 * fight and calls the manager where the original does:
 *
 *   0x4a7011a0  before the models of a frame
 *   code 2      0x4a40eff8, after the update of each model
 *   codes 5, 6, 7   0x4a40ed54 inside a hit; the emitter is who was hit
 *   code 1      0x4a409e4c, for each model before its event RoundStageStart
 *   codes 9, 10 0x4a40e964, 0x4a40ebe4: a Move has started or ended, before the MoveManager hears of it
 *   0x4a6fd048  after the MoveManager
 *   0x4a701338  before the next round
 *   code 11     inside of those; 0x4a407634 posts event 15 of the Moves
 *
 * A Perk is refused as a whole (SF2_ANIM_UNSUPPORTED) when one of its
 * Triggers needs something this frame does not give: another Event (styles,
 * combos, magic), another Condition, Action or query.
 * All memory belongs to the caller; nothing is allocated in a frame. Without
 * perks the fight only tests one pointer at each of those places. */

/* A Perk of a fighter. upgrade: the step <UpgradeLevel Value> of
 * CharacterProgress.xml, 0 for the definition itself. set: more values in
 * place of those of <Set>, as a Warrior of stages.xml gives them; may be
 * NULL. name and set are read by _give only. */
typedef struct {
    const char *name;
    uint32_t upgrade;
    const Sf2PerkParameter *set;
    uint32_t set_count;
} Sf2FightPerk;

typedef struct {
    const Sf2Tree *definitions;         /* kept until the session is destroyed */
    const Sf2FightPerk *perks[SF2_FIGHT_SESSION_FIGHTERS];
    uint32_t counts[SF2_FIGHT_SESSION_FIGHTERS];
    const struct Sf2FightTacticName *tactics;   /* what SetTactic may give a fighter with a brain; kept until _destroy */
    uint32_t tactic_count;
} Sf2FightPerks;

typedef struct Sf2FightTacticName {
    const char *name;
    const Sf2Tactic *tactic;
} Sf2FightTacticName;

/* For the verifier: where the live attributes and variables (Sf2PerkActorQueries of both fighters) lie behind the PerkManager of the fight. */
uint32_t sf2_fight_triggers_queries_offset(void);

/* 1 when the file has this Perk and the frame can run all of it, 0 when not. A Perk without Triggers (it opens a Move) is 1. */
uint32_t sf2_fight_perk_known(const Sf2Tree *definitions, const char *name);

/* Bytes for _give; 0 bytes for fighters without Perks. */
Sf2AnimResult sf2_fight_perks_size(const Sf2FightSession *session, const Sf2FightPerks *perks, size_t *size);

/* For a session built with hits that has not played a frame; before or after
 * sf2_fight_session_set_attributes. memory: aligned to 8, kept until
 * _destroy. Every new fight needs a new call. Nothing to give: OK, and the
 * fight stays as it was. */
Sf2AnimResult sf2_fight_session_give_perks(Sf2FightSession *session, const Sf2FightPerks *perks, void *memory, size_t size);

/* An icon of the fighter it stands at, oldest first (0x4a3f7a20). */
typedef struct {
    const char *image;                  /* <ModIcon Image>, or the Image of the Perk; without image/skills/ and .png */
    const char *perk;
    const char *stack;                  /* <ModIcon Stack>, "" without one; icons with one Stack lie on each other */
    int32_t frames;                     /* how long it stays, 0: until a Trigger takes it away */
    float elapsed;                      /* frames it has stood; both 0 once it is gone */
    uint32_t show_expiration;           /* the clock over the picture */
    uint32_t pulses;                    /* 1, and one more for every ApplyModEffect Pulse */
    uint32_t gone;                      /* frames since it was taken away; 0: it is there */
} Sf2FightIcon;

/* Icons of one fighter for the HUD, also those that are fading (gone up to SF2_FIGHT_ICON_FADE). Returns how many were written. */
#define SF2_FIGHT_ICON_FADE 30u
uint32_t sf2_fight_session_icons(const Sf2FightSession *session, uint32_t fighter, Sf2FightIcon *out, uint32_t capacity);

/* 0 while ModInvisibility hides the fighter (0x4a40b17c), else 1. */
uint32_t sf2_fight_session_visible(const Sf2FightSession *session, uint32_t fighter);

/* SetCooldown of a Perk on a button (13 Punch, 14 Kick, 15 Ranged, 17 RaidCharge): 0 without one; part goes from 0 to 1, and until 1 the key is
 * not heard. */
uint32_t sf2_fight_session_cooldown(const Sf2FightSession *session, uint32_t fighter, uint32_t key, float *part);

/* ---- for the modules of the fight ---- */
typedef struct Sf2FightTriggers Sf2FightTriggers;

/* The PerkManager of Sf2Fight.perks is the first member of a Sf2FightTriggers exactly when its first observer says so. */
#define SF2_FIGHT_TRIGGERS_ID 0x54524746u
static inline Sf2FightTriggers *sf2_fight_triggers_of(const Sf2PerkManager *manager)
{
    return manager && manager->observer_count && manager->observers[0].identity == SF2_FIGHT_TRIGGERS_ID ?
        (Sf2FightTriggers *)(uintptr_t)manager : NULL;
}

Sf2AnimResult sf2_fight_triggers_update(Sf2FightTriggers *triggers);
Sf2AnimResult sf2_fight_triggers_every_frame(Sf2FightTriggers *triggers, const Sf2FightModel *model);
/* model->current has started, or ended. */
Sf2AnimResult sf2_fight_triggers_animation(Sf2FightTriggers *triggers, const Sf2FightModel *model, uint32_t ended);
/* 0x4a4955b8, the last call of 0x4a49b21c: <Regeneration Attribute="RegenerationRate">, poison when it is negative. */
void sf2_fight_triggers_regenerate(Sf2FightTriggers *triggers, const Sf2FightModel *model);
void sf2_fight_triggers_step(Sf2FightTriggers *triggers);          /* 4a416680: +0x828 */
Sf2AnimResult sf2_fight_triggers_end_frame(Sf2FightTriggers *triggers);
Sf2AnimResult sf2_fight_triggers_stage(Sf2FightTriggers *triggers, uint32_t fighter);
/* Event 8, MagicCharged: 0x4a40fab0 after both charges of a hit, to the one whose charge became whole (a child of his does not tell it). */
Sf2AnimResult sf2_fight_triggers_charged(Sf2FightTriggers *triggers, uint32_t fighter);
/* Codes 12 and 13, 0x4a40a814: this fighter has come into the area of a rule or left it (battle_rules.h). */
Sf2AnimResult sf2_fight_triggers_area(Sf2FightTriggers *triggers, uint32_t fighter, uint32_t inside);
Sf2AnimResult sf2_fight_triggers_reset(Sf2FightTriggers *triggers);
/* code 5, 6 or 7 for the record of models[target] struck by models[attacker]. */
void sf2_fight_triggers_hit_begins(Sf2FightTriggers *triggers, uint32_t attacker, uint32_t target);
Sf2AnimResult sf2_fight_triggers_hit(Sf2FightTriggers *triggers, uint32_t code);

#ifdef __cplusplus
}
#endif

#endif
