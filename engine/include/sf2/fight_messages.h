#ifndef SF2_FIGHT_MESSAGES_H
#define SF2_FIGHT_MESSAGES_H
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
/* The messages of one fighter about hits: the list 4a3fab28 with its messages
 * 4a3f9f00, shown under the health bar. A message slides in from the side of its
 * fighter by 20 units a frame, stays, and slides out; the ones below move up by 10
 * a frame. COMBO also shows the number of hits.
 *
 * The list is at (0, -260) from the top centre of the screen, units of the 768
 * assets, Y up. The caller supplies the storage; nothing is allocated. */
enum {
    SF2_MESSAGE_FIRST_STRIKE = 0,       /* First_Strike.png */
    SF2_MESSAGE_HEAD_HIT = 1,           /* Head_Hit.png */
    SF2_MESSAGE_CRITICAL = 2,           /* Critical.png */
    SF2_MESSAGE_COMBO = 3,              /* Combo.png and the number */
    SF2_MESSAGE_HOT_GROUND = 4,         /* hot_ground.png and the seconds left */
    SF2_MESSAGE_SHOCK = 5               /* shock.png */
};
enum { SF2_FIGHT_MESSAGES_MAX = 24 };

typedef struct {
    float x, y;                 /* position of the message node in the list */
    float number_scale;         /* scale Y of the number, it shrinks and grows on a change */
    int32_t frames;             /* +0x8: frames left to stay */
    uint32_t type;              /* +0x10 */
    uint32_t number;            /* +0x148: the number to show */
    uint32_t shown;             /* the number in the text node, 0 before the first one */
    int32_t change;             /* +0x144: -1 shrinks, 1 grows */
    uint8_t arrived;            /* +0xc */
    uint8_t changing;           /* +0x140 */
    uint8_t pad[2];
} Sf2FightMessage;

typedef struct {
    float rest;                 /* +0x1f4 + +0x1f8: |x| of a message that stays */
    float start;                /* +0x1fc: x where a message appears and leaves */
    int32_t side;               /* +0x204: -1 left, 1 right */
    int32_t announcement_time;  /* 4a6aecbc: Announcements Time */
    int32_t combo_time;         /* 4a6aec94: Combo Time */
    int32_t combo_hits;         /* 4a6aeca8: Combo MinHits */
    int32_t combo_limit;        /* +0x208 */
    int32_t combo_age;          /* +0x20c */
    int32_t combo;              /* +0x210 */
    int32_t best_combo;         /* +0x14c */
    uint32_t finished_combo;    /* combo told to the listener (reason 2) by the last update, or 0 */
    uint32_t count;
    Sf2FightMessage items[SF2_FIGHT_MESSAGES_MAX];
} Sf2FightMessages;

/* 4a3fab28 with the arguments of 4a40309c. width: of the screen in HUD units. */
int sf2_fight_messages_init(Sf2FightMessages *list, uint32_t side, float width, int32_t announcement_time,
                            int32_t combo_time, int32_t combo_hits);
/* 4a402310, 4a4022f0, 4a4022f8, 4a402300: one more message (not for COMBO, HOT_GROUND). Returns 1 when refused. */
int sf2_fight_messages_add(Sf2FightMessages *list, uint32_t type);
/* The messages of 4a405e40 for one hit, in its order: shock, critical, then first strike and head hit
 * unless the hit was blocked. */
int sf2_fight_messages_hit(Sf2FightMessages *list, uint32_t shock, uint32_t critical, uint32_t blocked,
                           uint32_t first, uint32_t head);
/* 4a3fbe30: the combo counter of the fighter changed; extra is Combo.Time of the Attack. */
int sf2_fight_messages_combo(Sf2FightMessages *list, int32_t hits, int32_t extra);
/* 4a402318: the seconds of a HotGround have changed; the message comes, or begins to stay anew for time frames (4a6aecd0: HotGroundTimer).
 * Its number changes as the one of a combo (4a3f8350). Its picture stands 4 higher (4a3fa380). */
int sf2_fight_messages_hot_ground(Sf2FightMessages *list, int32_t seconds, int32_t time);
/* 4a403bcc at the start of a round: the messages stay. */
void sf2_fight_messages_round(Sf2FightMessages *list);
/* 4a3f8c28, once per frame after the fight. */
void sf2_fight_messages_update(Sf2FightMessages *list);

/* Centre of the picture from the top centre of the screen (4a3f81c0, 4a3f82b4); number_x, number_y: the
 * end of the number next to the picture, the number grows away from it. picture_width: of the picture. */
typedef struct { float picture_x, picture_y, number_x, number_y; } Sf2FightMessagePlace;
void sf2_fight_message_place(const Sf2FightMessages *list, uint32_t index, float picture_width, Sf2FightMessagePlace *out);
#ifdef __cplusplus
}
#endif
#endif
