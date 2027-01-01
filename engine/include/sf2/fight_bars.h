#ifndef SF2_FIGHT_BARS_H
#define SF2_FIGHT_BARS_H
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
/* The health bar of one fighter: HealthBar 4a3fd8bc / update 4a3fddf0 (slot 0x288).
 *
 * The bar is a ProgressBarSkewed of type 1. Its first two progress children are
 * HealthBar_Hit.png (index 0, the trail of the damage) and HealthBar_Full.png
 * (index 1, the health). Both are 1 pixel wide columns, anchored at (1, 0.5)
 * and stretched in X; the skew 4a1576e4 keeps their slanted edge at the slope
 * of the bar (+0x16c, tan 25 degrees), so it is not stored here.
 *
 * Only a bar of one section: the raid counts of the fighter (+0x1b0, +0x1b8)
 * must be 0. Bars of several sections (and their tint actions 4a021df0 /
 * 4a029970) are not ported: the caller must not use these functions for them.
 * The caller supplies the storage; nothing is allocated. Field comments give the original offset. */
typedef struct {
    float scale_x;          /* child +0x1c, written by slot 0x30 */
    float position_x;       /* child +0x28, written by slot 0x5c */
    uint8_t visible;        /* child +0xdc, slot 0x90 */
    uint8_t pad[3];
} Sf2FightBarChild;

typedef struct {
    float speed;            /* +0x144: 1 / time factor 0x4a8f414c (4a155854) */
    float width;            /* +0x48: content width of the bar (slot 0x8c) */
    float length;           /* +0x160: 4a157468 */
    float offset;           /* +0x164: 4a157740 */
    float delay;            /* +0x178: frames until the trail follows */
    uint8_t frozen;         /* +0x17c: the bar does not read the fighter */
    uint8_t pad[3];
    float per_bar;          /* +0x180: health of one section */
    float target;           /* +0x184 */
    float shown;            /* +0x188 */
    int32_t frames;         /* +0x18c */
    float trail_target;     /* +0x190 */
    float trail_shown;      /* +0x194 */
    int32_t trail_frames;   /* +0x198 */
    Sf2FightBarChild trail; /* progress child 0: HealthBar_Hit.png */
    Sf2FightBarChild full;  /* progress child 1: HealthBar_Full.png */
} Sf2FightBar;

enum { SF2_FIGHT_BAR_OK = 0, SF2_FIGHT_BAR_INVALID = 1 };

/* A new bar of one section before its first reset: per_bar is the health when
 * it was made, at least 1 (4a3fd8bc); width/length/offset are those of the HUD
 * that made it (4a4011a8: length 275, offset -3). Only the fields the reset
 * does not write come from the constructor; it is not run by the ARM check.
 * Refuses a health that is not finite. */
int sf2_fight_bar_init(Sf2FightBar *bar, float health, float width, float length, float offset);
/* 4a3fd520 then 4a3fd8a8 with 0 frames, as 4a403bcc does at a round start. */
int sf2_fight_bar_reset(Sf2FightBar *bar, float health);
/* 4a3fddf0. health is what 4a6d540c returns, minimum is LifeBarMin
 * (0x4a90bebc, internalSettings.xml), factor is 0x4a8f414c. */
int sf2_fight_bar_update(Sf2FightBar *bar, float health, float minimum, uint32_t factor);
/* The corners of a child in the space of the bar (Y up): left-bottom, right-bottom,
 * left-top, right-top, as x,y pairs. The child is width 1 and height `height`,
 * anchored at (1, 0.5), position Y 0; slope is the bar +0x16c. This is the
 * transform 4a02855c with the skew sx * tan(atan(slope / sx)) taken as slope:
 * the ARM check bounds the difference, it is not claimed bit-exact. */
void sf2_fight_bar_corners(const Sf2FightBarChild *child, float slope, float height, float out[8]);
/* Bits of tanf(25 * 0.017453292f) returned by the original tanf 0x4a79dd08. */
#define SF2_FIGHT_BAR_SLOPE_BITS 0x3eeebfe1u
#ifdef __cplusplus
}
#endif
#endif
