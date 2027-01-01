#ifndef SF2_PERK_TREE_H
#define SF2_PERK_TREE_H
#include "sf2/account.h"
#ifdef __cplusplus
extern "C" {
#endif
/* <PerkTree> of CharacterProgress.xml for a player (docs/SHOP_LAYOUT.md, 6.2; 0x4a6f8468, 0x4a6f8924): one choice for a level, and the rows
 * open one after another. A <Perk> is new, an <Upgrade> makes one that is known stronger by a step. */
enum { SF2_PERK_OPEN = 0, SF2_PERK_PASSED = 1, SF2_PERK_LEARNED = 2, SF2_PERK_CLOSED = 3 };     /* PASSED: its neighbour was taken */
enum { SF2_PERK_OPTIONS = 4 };
typedef struct {
    uint32_t level, count;
    struct { const char *name; uint32_t upgrade, state, step; } options[SF2_PERK_OPTIONS];      /* step: the one it has or would get, from 1 */
} Sf2PerkRow;
uint32_t sf2_perk_rows(const Sf2Tree *progress, const Sf2Account *account, Sf2PerkRow *rows, uint32_t capacity);
/* Takes an open option. 0: it is not open. */
int sf2_perk_learn(const Sf2Tree *progress, Sf2Account *account, uint32_t level, const char *name);
uint32_t sf2_perk_step(const Sf2Account *account, const char *name);        /* 0: not learned */
uint32_t sf2_perk_waiting(const Sf2Tree *progress, const Sf2Account *account);     /* rows the player may choose in now, one after another */
/* KEY{a}{b} of a step from <Perks><Perk><UpgradeLevel Value Description>; NULL for a Move. */
const char *sf2_perk_description(const Sf2Tree *progress, const char *name, uint32_t step);
#ifdef __cplusplus
}
#endif
#endif
