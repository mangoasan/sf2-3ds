#ifndef SF2_BATTLE_RULES_H
#define SF2_BATTLE_RULES_H

#include "sf2/data_tree.h"
#include "sf2/fight_session.h"

#ifdef __cplusplus
extern "C" {
#endif

/* The <Rules> of a battle that act while it is fought (docs/ACT2_PLAN.md), read from the tree of stages.xml.
 *
 *   0x4a4c0384  the inspector: event 1 every frame of the running round, 4 a Move begins, 5 a hit; 0x4a4c0210 what a rule that fires does
 *   HotGround      0x4a4b05d0  a named node of the fighter lower than its Max: the whole seconds of Frames / 60 run down; all of them
 *                              higher: they begin anew once, until the next Move of the fighter
 *   Ringout        0x4a4bcc80  the node leaves Min..Max, from the middle of the arena
 *   Regeneration   0x4a4bbd50  FramesAfterHit frames without a hit on him: Rate of health every frame
 *   RemoveInterval 0x4a4bc128  his Moves have no interval of this kind (Block here)
 *   NoAnimation    0x4a4c1858  no Move with this name in his set
 *   NoButton       0x4a4c0ffc  a button of the player that does nothing: left to the caller, removed_buttons
 *   LoseFall       0x4a4b6cd0  while a Move with one of the names of its <Animation> runs, the node leaves Min..Max: with Max 30 as soon as
 *                              the fall begins
 *   WinStyle       0x4a4c5344  his style reaches Type (0x4a4be940: Turtle 0 ... Fantastic 5)
 *   WinCombo       0x4a4c4dc0  his combo reaches Value
 *   WinShock       0x4a4c50f0  a hit of his has knocked the weapon out of the other one's hands
 *   DamageFactor   0x4a4af2a4  the blows of his Moves with the name Animation take Factor of their damage: SF2_FIGHT_MOVE_VAIN
 *   TimeOutWin     0x4a4c4b5c  the time is over: the player has won, not the opponent
 *   Points         0x4a4b8b68  every hit that Block, Critical, Shock and Defense let pass is a point; Contest: who has more when the time is
 *                              over, the opponent when both have the same (0x4a4b8b1c); Score: the first who has Max
 *   Invulnerability 0x4a4ac8d0 0x4a4af8b0 turns ApplyTo round and 0x4a4c014c asks for the other one: hits take nothing from the one named
 *   Lifesteal      0x4a4b648c  a hit of his gives him DamagePart of what it took
 *   NoHealthBar    0x4a4bfed0  no_bar, for the HUD
 *   Darkness       0x4a4afc84  darkness, 0..255, for the picture: LightLasting frames of light, DarkOn, DarkLasting, LightOn
 *   ChangeFight    0x4a4ae044  other Rounds, RoundTime
 *   SetTactic      0x4a4c486c  tactic, for the caller: the pack of the Moves has them by name
 *   Attributes     0x4a4ad378  of a rule that was drawn; those that stand in <Rules> itself are in the files of the fight already
 *   RechargeMagicEachRound 0x4a4c083c -> 0x4a40b60c  at the start of every round the magic has its InitialCharge again, and nothing more
 *   InvertJoystick 0x4a4b5864 -> 0x4a40b7d0, 0x4a408088, 0x4a416d8c: every direction of the player is the opposite one: inverted, for the caller
 *   RandomArea     0x4a4bac90, 0x4a4ba320, 0x4a4ba218, 0x4a40a7a4: a strip of the arena that comes and goes, area. The first one stands in the
 *                              middle, every later one where chance puts it; who is in it (0x4a40a814) hears AreaEnter and AreaExit
 * Death of HotGround and Ringout (0x4a4b1580 -> 0x4a40ab00): who has lost by them has no health any more.
 * A rule that fires ends the round (0x4a4c0210). HotGround, Ringout, LoseFall: the fighter they are for has lost it; WinStyle, WinCombo,
 * WinShock, TimeOutWin: he has won it (+0x55, 0x4a4b1470). Who dies of a Regeneration with a Rate below 0 has lost as after any blow.
 * EachRound of a <RandomRule>: another rule for every round, as sf2_fight_player_equip_round draws it (_begin_round).
 *
 * Not here: Sequence of HotGround, WeaponStrike of Regeneration, a Ringout along Y. unknown counts such rules, so that the caller can say what
 * a fight lacks. Compared with the code by reading only, not with the running original. No allocation. */
enum { SF2_BATTLE_RULE_NODES = 8, SF2_BATTLE_RULE_NAMES = 16, SF2_BATTLE_RULE_MOVES = 4, SF2_BATTLE_RULES = 8 };
enum { SF2_BATTLE_BUTTON_PUNCH = 1, SF2_BATTLE_BUTTON_KICK = 2, SF2_BATTLE_BUTTON_RANGED = 4, SF2_BATTLE_BUTTON_MAGIC = 8 };
enum { SF2_BATTLE_RULE_NONE = 0, SF2_BATTLE_RINGOUT = 5, SF2_BATTLE_HOT_GROUND = 7, SF2_BATTLE_LOSE_FALL = 8, SF2_BATTLE_REGENERATION = 9, SF2_BATTLE_LIFESTEAL = 14,
       SF2_BATTLE_TIME_OUT_WIN = 17, SF2_BATTLE_POINTS = 18, SF2_BATTLE_WIN_STYLE = 26, SF2_BATTLE_WIN_COMBO = 27, SF2_BATTLE_WIN_SHOCK = 28 };     /* numbers of 0x4a4be484 */
enum { SF2_BATTLE_CONTEST = 0, SF2_BATTLE_SCORE = 1 };              /* Type of Points */
enum { SF2_BATTLE_POINTS_HEAD = 0, SF2_BATTLE_POINTS_BODY = 1, SF2_BATTLE_POINTS_ANY = 2 };

typedef struct {
    uint32_t kind, fighter;             /* 0 the player, 1 his opponent */
    const Sf2SceneNode *nodes[SF2_BATTLE_RULE_NODES];
    float least[SF2_BATTLE_RULE_NODES], most[SF2_BATTLE_RULE_NODES];    /* Ringout: along X, HotGround: the height */
    uint32_t node_count;
    float frames, rate;
    float counted;                      /* HotGround: frames of this second; Regeneration: frames without a hit */
    int32_t seconds;                    /* HotGround: left, for the HUD */
    uint32_t renewed, ticks;            /* HotGround: +0x86; the frame of the Move it was for */
    const Sf2FightMove *move;
    Sf2MoveText moves[SF2_BATTLE_RULE_MOVES];   /* <Animation>: HotGround begins anew only in these, LoseFall counts only in these */
    uint32_t move_count, listed;        /* listed: move is one of them */
    int32_t value;                      /* WinStyle, WinCombo: from here on */
    uint32_t death;                     /* HotGround, Ringout: +0x54 */
    uint32_t with_center;               /* LoseFall, node COM: the centre of mass of the fighter */
} Sf2BattleRule;

/* RandomArea. The pictures lie in textures/fight/rules/randomarea. */
typedef struct {
    uint32_t present, on;               /* on: +0xa1, it can be entered */
    const char *image, *icon;           /* icon "": none */
    float width, position, alpha;       /* position: its middle from the middle of the arena; alpha 0..255 */
    float least, most;                  /* where chance may put the middle */
    int32_t until[4], frame;            /* +0x9c, +0x90, +0x94, +0x98: the ends of nothing, coming, there, going; +0xa4 */
    float in_step, out_step;
    uint32_t random, inside[2];         /* inside: ModelObject +0x662 */
} Sf2BattleArea;

typedef struct Sf2BattleRules {
    Sf2FightSession *session;
    Sf2BattleRule rows[SF2_BATTLE_RULES];
    uint32_t count, unknown;
    uint32_t removed_buttons;           /* SF2_BATTLE_BUTTON_* of the player */
    uint32_t no_block[2];
    uint32_t recharge[2];               /* RechargeMagicEachRound */
    Sf2MoveText forbidden[2][SF2_BATTLE_RULE_NAMES];
    uint32_t forbidden_count[2];
    float middle;                       /* of the arena along X */
    uint32_t no_bar[2], invulnerable[2];
    uint32_t has_points;
    struct { uint32_t type, defense; int32_t most, block, critical, shock; } point_rule;        /* block ...: -1 any, else 0 or 1 */
    int32_t points[2];
    uint32_t has_dark;
    int32_t dark_until[4], dark_frame;  /* +0x6c, +0x60, +0x64, +0x68: the ends of light, coming dark, dark, coming light */
    float darkness;
    const char *tactic;                 /* of the opponent, NULL: his own */
    uint32_t inverted;                  /* InvertJoystick */
    Sf2BattleArea area;
    uint32_t round;                     /* of the RandomRules with EachRound, 0 the first */
    uint32_t eclipse;                   /* the mode of the rules: sf2_tree_rule_in_mode */
} Sf2BattleRules;

/* Reads the rules of a fight, the nodes <Battle> and <Fight> of stages.xml (sf2_stage_fight finds them by the name), and puts them on a session that has been built and not yet played. drawn: the number that
 * chooses one of a <RandomRule> in the order of the tree, the one sf2_fight_player_equip began with; NULL leaves such rules out. middle: of
 * the arena along X.
 * stages must live as long as the session. SF2_ANIM_FORMAT: a node the model does not have. */
Sf2AnimResult sf2_battle_rules_begin(Sf2BattleRules *rules, Sf2FightSession *session, const Sf2Tree *stages, uint32_t battle, uint32_t fight,
    float middle, const uint32_t *drawn);
/* The same in a mode: eclipse 1 in the mode of the eclipse (the rules with Eclipse="1" count, those with Eclipse="0" do not); the one
 * above is the mode without it. */
Sf2AnimResult sf2_battle_rules_begin_mode(Sf2BattleRules *rules, Sf2FightSession *session, const Sf2Tree *stages, uint32_t battle, uint32_t fight,
    float middle, const uint32_t *drawn, uint32_t eclipse);

/* The same for a later round: a <RandomRule Refresh="EachRound"> draws again, in the order of sf2_fight_player_equip_round. */
Sf2AnimResult sf2_battle_rules_begin_round(Sf2BattleRules *rules, Sf2FightSession *session, const Sf2Tree *stages, uint32_t battle, uint32_t fight,
    float middle, const uint32_t *drawn, uint32_t eclipse, uint32_t round);

/* The <Perk> nodes that the drawn rules of a fight (inside of a <RandomRule>) give fighter side, 0 the player, 1 the opponent: before the fight is built,
 * because a perk may open Moves. The draws are those of _begin_mode with the same number. Perks that stand in <Rules> itself are in moves/warriors.sf2. */
uint32_t sf2_battle_rules_perks(const Sf2Tree *stages, uint32_t battle, uint32_t fight, uint32_t drawn, uint32_t eclipse, uint32_t side, uint32_t *nodes, uint32_t capacity);

uint32_t sf2_battle_rules_perks_round(const Sf2Tree *stages, uint32_t battle, uint32_t fight, uint32_t drawn, uint32_t eclipse, uint32_t round, uint32_t side, uint32_t *nodes, uint32_t capacity);

/* 0x4a40a814 for both fighters, in the frame of the fight before the MoveManager. */
struct Sf2FightTriggers;
Sf2AnimResult sf2_battle_rules_area(Sf2BattleRules *rules, struct Sf2FightTriggers *triggers);
/* Event 1 of the running round, from the round itself. */
void sf2_battle_rules_frame(Sf2BattleRules *rules);
/* 0x4a415f98: a new round. */
void sf2_battle_rules_round(Sf2BattleRules *rules);
/* Events 11, 5 and 6: this fighter was hit by the other one. record: what the hit was, after it has changed the health. */
void sf2_battle_rules_hit(Sf2BattleRules *rules, uint32_t fighter, const Sf2HitRecord *record);
/* Event 8: the style of this fighter has changed. */
void sf2_battle_rules_style(Sf2BattleRules *rules, uint32_t fighter, int32_t style);
/* Event 9, from the round: its time is over. */
void sf2_battle_rules_time_over(Sf2BattleRules *rules);

#ifdef __cplusplus
}
#endif

#endif
