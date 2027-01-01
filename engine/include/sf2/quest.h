#ifndef SF2_QUEST_H
#define SF2_QUEST_H

#include "sf2/account.h"

#ifdef __cplusplus
extern "C" {
#endif

/* The quests of SF2 1.9.38 on prepared trees of quests.xml (docs/QUESTS.md, where the addresses are):
 *
 *   an event 0x4a2f82fc looks at its quests in the order of the files; the conditions 0x4a30b160 count at once and only then;
 *     every quest that fits goes into the queue, unless its Name is there already
 *   the queue 0x4a2f4a9c: the running one, then the larger Priority, then the older
 *   one quest runs at a time; its Actions follow each other until one waits; the next quest begins in the next frame
 *
 * The program calls _event and friends, then _step in every frame, does what ask says and answers it. */
typedef enum {
    SF2_ASK_NOTHING = 0,
    SF2_ASK_DIALOG,         /* node: <Dialog>; answer: SF2_BUTTON_* */
    SF2_ASK_ACT,            /* node: <ActScreen> */
    SF2_ASK_SCENE,          /* text: Dojo, Map, Shop, Profile */
    SF2_ASK_SHOP,           /* text: the Tab, more: the Item or "" */
    SF2_ASK_FRAMES,         /* Wait: _step counts them itself */
    SF2_ASK_FORGE,          /* OpenForge (0x4a801e98): text: the Recipe; ShowForgeTutorial (0x4a801e34): text "": the lesson at the forge */
    SF2_ASK_TICKETS,        /* DialogCheckTickets (0x4a2b7540): node: Title and Image; answer: SF2_BUTTON_RIGHT when he pays, its <Success> follows */
    SF2_ASK_SET,            /* ShowSetTutorial: the window of the set of things, text: the thing he has won */
    SF2_ASK_VIDEO,          /* ShowVideo 0x32 (0x4a2ebec0): text: the file of assets/video; the program answers when the film is over */
    SF2_ASK_BUTTON,         /* ShowEclipseModeTutorial, ...SwitchBackTutorial (0x4a2c67a0): text: the map button the player is shown;
                               the program answers when it is pressed (and sends MapButtonPress), or at once if there is no such button */
    SF2_ASK_CREDITS         /* ShowCredits (CreditsScreen, 0x4a319b68): the program answers when they have gone by */
} Sf2QuestAsk;
enum { SF2_BUTTON_LEFT = 0, SF2_BUTTON_RIGHT = 1, SF2_BUTTON_MIDDLE = 2 };
/* quests.xml and two files of each of seven zones: they all stay open while the game runs (AttachQuestFile never closes one). */
enum { SF2_QUEST_FILES = 16, SF2_QUEST_QUEUE = 24, SF2_QUEST_DEPTH = 8, SF2_QUEST_TEXT = 160 };

/* What the quests know about the game and tell it at once. Every function may be NULL. */
typedef struct {
    void *context;
    const Sf2Tree *(*attach)(void *context, const char *path);             /* AttachQuestFile; NULL: not in the port */
    double (*difficulty)(void *context, const char *fight);                /* ?Fight().Difficulty */
    void (*show_battle)(void *context, const char *battle, int instant);   /* ShowBattle, HideBattle, ToggleBattle */
    void (*map_focus)(void *context, const char *battle, uint32_t frames);
    void (*given)(void *context, const char *item, int32_t count);         /* GiveItem */
    void (*save)(void *context);                                           /* Checkpoint */
    void (*unknown)(void *context, const char *what, const char *name);    /* an Action, function or property the port lacks */
    void (*sound)(void *context, const char *name);                        /* Sound="..." of any Action, before it runs (0x4a2fb534) */
    /* ShowMapButton 0x38 (image: the picture, x and y in units of the map 768 high) and HideMapButton 0x39 (image NULL). */
    void (*map_button)(void *context, const char *name, const char *image, float x, float y);
    void (*map_mask)(void *context, uint32_t colour);                       /* SetMapMask 0x41: 0xRRGGBBAA, alpha 0: none */
    void (*eclipse)(void *context, int on);                                 /* ToggleEclipseMode 0x3a (0x4a2c216c) */
} Sf2QuestHost;

typedef struct { uint32_t file, node; int32_t priority; uint32_t order; } Sf2QuestEntry;
typedef struct { uint32_t file, next; } Sf2QuestLevel;                     /* the next Action of a list, or NONE */

typedef struct {
    Sf2Account *account;
    const Sf2Tree *stages, *items;                                          /* stages.xml, list.xml */
    Sf2QuestHost host;
    const Sf2Tree *files[SF2_QUEST_FILES];
    char paths[SF2_QUEST_FILES][72];
    uint32_t file_count;
    Sf2QuestEntry queue[SF2_QUEST_QUEUE];
    uint32_t queued, running, orders;
    Sf2QuestLevel levels[SF2_QUEST_DEPTH];
    uint32_t depth;
    /* the context 0x4a30742c: one for all */
    char fight[SF2_NAME], result[16], scene_from[16], scene_to[16], tab_from[16], tab_to[16], action_id[SF2_NAME], purchase[SF2_NAME], button[SF2_NAME], iterator[SF2_NAME], set_item[SF2_NAME], enchantment[SF2_NAME + 16];      /* enchantment: item|recipe|0 */
    uint32_t level_up;
    /* for the program */
    Sf2QuestAsk ask;
    uint32_t ask_file, ask_node, frames;
    char ask_text[SF2_NAME], ask_more[SF2_NAME];
    char pending_fight[SF2_NAME];                                           /* a fight to start now; the program empties it */
    int (*enchantable)(void *context, const char *item, const char *recipe);        /* ?Enchantment(item|recipe|0).Available (0x4a69876c); the program sets it after init */
    uint32_t rule_seed;                                                     /* of the RandomRules of the next fight: sf2_stage_description */
    uint32_t started, finished, refused;
} Sf2Quests;

void sf2_quests_init(Sf2Quests *quests, Sf2Account *account, const Sf2Tree *stages, const Sf2Tree *items, const Sf2QuestHost *host);
int sf2_quests_attach(Sf2Quests *quests, const char *path, const Sf2Tree *tree);
/* 1: at least one quest fits. The name of the event as in the XML. */
int sf2_quests_event(Sf2Quests *quests, const char *event);
/* FightEnter for a fight "zone|battle|number". 1: it starts now (pending_fight), 0: a quest takes over. */
int sf2_quests_enter(Sf2Quests *quests, const char *fight);
/* Labels of the shop a quest would turn on after downloading a pack (<Download><Success><ToggleItems>), when its other Conditions hold. */
void sf2_quests_packs(Sf2Quests *quests);
void sf2_quests_fight_end(Sf2Quests *quests, const char *fight, const char *result, uint32_t level_up);
/* ChangeTab. 1: the scene may change, 0: a quest takes over. */
int sf2_quests_change(Sf2Quests *quests, const char *from, const char *to);
/* One frame. fighting: a real fight is open, nothing begins. */
void sf2_quests_step(Sf2Quests *quests, int fighting);
void sf2_quests_answer(Sf2Quests *quests, int button);                     /* of a dialog, else 0 */
int sf2_quests_busy(const Sf2Quests *quests);
/* MapButtonPress (0x4a4e2b0c): _$ButtonName is the button. 1: a quest fits. */
int sf2_quests_map_button(Sf2Quests *quests, const char *button);
/* The mode of the eclipse: the string EclipseMode of the profile (0x4a28f998, saved), kept in the variable PortEclipseMode. 1: "On". */
int sf2_quests_eclipse(const Sf2Account *account);
/* A save from before the port had the battles *_ECLIPSEMODE: their own quests open them only at the end of the fight that wins the boss.
 * Runs the quests Unlock*_EclipseMode_Update, with which the updates of the original (UpdateTo1'9'0'0) did the same, for every such battle
 * of stages.xml. A battle that is open already stays as it is. */
void sf2_quests_eclipse_battles(Sf2Quests *quests);
/* The mask of the map of SetMapMask (variable PortMapMask), 0: none. */
uint32_t sf2_quests_map_mask(const Sf2Account *account);
/* The queue in the save, and back: without conditions and from the first Action; Unresumable quests stay out. */
void sf2_quests_keep(Sf2Quests *quests);
void sf2_quests_resume(Sf2Quests *quests);

/* 0x4a208318: a number, a word, _Variable, _$Context or ?Function(arguments).Property. */
typedef struct { char text[SF2_QUEST_TEXT]; double number; int is_text; } Sf2QuestValue;
void sf2_quest_value(Sf2Quests *quests, const char *expression, Sf2QuestValue *out);
void sf2_quest_string(Sf2Quests *quests, const char *expression, char *out, size_t size);
/* 0x4a304670: two numbers without their fractions; with a word only equality. relation: Equal, Greater, GreaterEqual, Less, LessEqual. */
int sf2_quest_compare(const char *relation, const Sf2QuestValue *a, const Sf2QuestValue *b);

/* <Fight> of stages.xml for "zone|battle|number", its <Battle> for "zone|battle|". SF2_TREE_NONE: there is none. */
uint32_t sf2_stage_fight(const Sf2Tree *stages, const char *name, uint32_t *battle);
uint32_t sf2_stage_battle(const Sf2Tree *stages, const char *name);
/* 0x4a29898c: the first fight of a battle that may still be won; NONE: the battle is completed. */
uint32_t sf2_stage_next(const Sf2Tree *stages, Sf2Account *account, uint32_t battle, const char *battle_name);
/* Seconds until a fight with a ReplayInterval (type PERIODIC) may be fought again: from the last victory, now in the same clock. 0: now. */
int64_t sf2_stage_wait(const Sf2Tree *stages, Sf2Account *account, uint32_t fight, const char *fight_name, int64_t now);
/* 0x4a2a1ed4: the Description of a fight: the <Description Alias> of the rule it has drawn, else its own word, else "". seed: what
 * sf2_fight_player_equip and sf2_battle_rules_begin start with, so that the words tell the rules the fight will have. */
const char *sf2_stage_description(const Sf2Tree *stages, uint32_t battle, uint32_t fight, uint32_t seed);
/* The same in a mode (eclipse 1: the mode of the eclipse, sf2_tree_rule_in_mode). */
const char *sf2_stage_description_mode(const Sf2Tree *stages, uint32_t battle, uint32_t fight, uint32_t seed, uint32_t eclipse);
/* 0x4a27822c: the things of a <Reward> (number as in sf2/reward.h): what the stranger loses. Such a thing has the level of the player, as an
 * upgrade of level * 100 (read from the rows of the Ascension, which say so themselves; its enchantment is not given yet). A seal is left
 * to the quest behind the fight, which gives it too. Returns how many were given. To call before the experience counts. */
uint32_t sf2_stage_give_items(const Sf2Tree *stages, const Sf2Tree *items, Sf2Account *account, uint32_t fight, uint32_t number);
/* The same in the mode of the eclipse: the <Item> of the <EclipseModeReward> instead of the <NormalModeReward>, such as the weapon of a
 * boss (WEAPON_LYNX_CLAWS of BOSS_LYNX_ECLIPSEMODE|6, Level="?Player[].Level": the level of the player, as above). */
uint32_t sf2_stage_give_items_mode(const Sf2Tree *stages, const Sf2Tree *items, Sf2Account *account, uint32_t fight, uint32_t number, int eclipse);
/* ---- the run: the number of the next fight of a battle of the Type ASCENSION (Fight of its row in the save, 0x4a30f544) */
uint32_t sf2_ascension_next(const Sf2Account *account, const char *battle);
/* 0x4a6c48e0: a victory moves it on (0x4a29c5c0), behind the last fight it begins anew; anything else begins anew and is told to the quests.
 * 1: the event AscensionReset. */
int sf2_ascension_end(const Sf2Tree *stages, Sf2Account *account, const char *fight, int won);
/* 0x4a708be4 with 0x4a70c864: the <Item> node of a reward becomes his, with the level of the player and its <Enchantments>: the ordinary one with
 * the Aspect it says, that of a set beside it. 1: given. */
int sf2_stage_give_thing(const Sf2Tree *stages, uint32_t node, const Sf2Tree *items, Sf2Account *account);
uint32_t sf2_item_row(const Sf2Tree *items, const char *name);             /* <Item> of list.xml */

#ifdef __cplusplus
}
#endif
#endif
