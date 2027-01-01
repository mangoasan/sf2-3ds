#ifndef SF2_FORGE_H
#define SF2_FORGE_H
#include "sf2/account.h"
#ifdef __cplusplus
extern "C" {
#endif
/* The forge: forge.xml, the materials of the rewards and the enchantment of a thing. No waiting (docs/PORT_RULES.md): DeliveryTime and
 * BonusDeliveryPrice are not read. docs/FORGE.md. */
enum { SF2_FORGE_MATERIALS = 3, SF2_FORGE_RECIPES = 3, SF2_FORGE_CHOICES = 32 };        /* green, red, purple; Simple, Medium, Complex */
enum { SF2_DROP_TICKET = SF2_FORGE_MATERIALS, SF2_DROPS };       /* what a fight can drop: the shadow energy and the tickets of the Ascension */
enum { SF2_FORGE_DONE = 0, SF2_FORGE_NOTHING, SF2_FORGE_POOR };

/* 1: the quest ShowForge... has opened it (0x4a285a10 of _ForgeEnabled). */
int sf2_forge_open(const Sf2Account *account);
/* <Currencies ForgeMaterial1..3> of the player; kept in the variables Currency_ForgeMaterial1..3, where GiveCurrency writes too. */
int64_t sf2_forge_material(const Sf2Account *account, unsigned which);
void sf2_forge_add(Sf2Account *account, unsigned which, int64_t by);
/* The builds before the forge kept them in PortForgeMaterial1, 2: they go to the others once. */
void sf2_forge_old_materials(Sf2Account *account);

/* 0x4a280adc: how much of a <Currency ExpectedValue DeviationCoefficient DecayCoefficient> is given. first, second: the two draws of
 * 0x4a20ef08, from 0 to 1. Never less than 1; more than two digits are rounded to 5 of the second one. */
int32_t sf2_forge_amount(float expected, float deviation, float decay, float first, float second);
/* 0x4a709568, 0x4a708e0c: every <Currency> of the forge and of the tickets in a <Reward>, in its <NormalModeReward> (in the eclipse <EclipseModeReward>) and in
 * their <Level> rows that fit. A Currency with a ValueMultiplier: of the CurrencyBaseValues of CharacterProgress.xml (0x4a7063b8). */
void sf2_forge_drops(const Sf2Tree *stages, const Sf2Tree *progress, uint32_t fight, uint32_t number, uint32_t level, int eclipse, uint32_t *random,
    int64_t out[SF2_DROPS]);
/* One such <Currency>. */
int64_t sf2_forge_currency(const Sf2Tree *stages, const Sf2Tree *progress, uint32_t currency, uint32_t level, uint32_t *random);

/* The <Recipe> with this number, or NONE. */
uint32_t sf2_forge_recipe(const Sf2Tree *forge, uint32_t number);
/* 0x4a698604: the <Price> of the level of the player for a thing of this Type. 0: there is none. */
int sf2_forge_price(const Sf2Tree *forge, uint32_t recipe, const char *type, uint32_t level, int64_t price[SF2_FORGE_MATERIALS]);
/* 0x4a69876c */
int sf2_forge_pays(const Sf2Account *account, const int64_t price[SF2_FORGE_MATERIALS]);
/* 0x4a69b624 through 0x4a70657c: the enchantment of a set (ItemSet of the <Perk>, tools/sf2_game_files.py puts it there) can be chosen by a player who has
 * every thing of that <ItemSet>, worn or not. An empty set: always. */
int sf2_forge_has_set(const Sf2Tree *items, const Sf2Account *account, const char *set);
/* 0x4a6993d0: the enchantments a recipe can give a thing of this Type, in the order of the file. None: the recipe is locked. */
uint32_t sf2_forge_choices(const Sf2Tree *forge, const Sf2Tree *items, const Sf2Account *account, uint32_t recipe, const char *type, const char *names[SF2_FORGE_CHOICES]);
/* 0x4a697738 through 0x4a698a10 and 0x4a70c864: pays, draws one of the choices the thing does not have, and puts it in the place of all it
 * had of the same kind (an ordinary one leaves that of a set, one of a set leaves the ordinary one: 0x4a70479c, 0x4a7046d8), with the Aspect of 0x4a6de92c: <AspectScale> of the level of the player and a whole number of ?RandomAspect[from,to].
 * SF2_FORGE_NOTHING: not his thing, no price or no choice. */
int sf2_forge_enchant(const Sf2Tree *forge, const Sf2Tree *items, Sf2Account *account, uint32_t item, uint32_t recipe, uint32_t *random);

/* The enchantments of a thing: his own of the forge or of a reward, else <Enchantments> of list.xml; that of a set behind them. */
typedef struct { const char *name; uint32_t node; int32_t aspect; } Sf2ItemEnchantment;    /* node: <Perk> of list.xml, or NONE: then aspect counts */
uint32_t sf2_item_enchantments(const Sf2Tree *items, const Sf2Account *account, const char *item, Sf2ItemEnchantment *out, uint32_t capacity);
/* 0x4a6b4b58: the perk of a set works when each thing he wears as Weapon, Armor, Helm, Ranged or Magic has it. worn: the names for the slots of
 * sf2/account.h, or NULL for those of the account; an empty slot does not count. 0 without any thing. */
int sf2_item_set_works(const Sf2Tree *items, const Sf2Account *account, const char (*worn)[SF2_NAME], const char *perk);
#ifdef __cplusplus
}
#endif
#endif
