#ifndef SF2_ASCENSION_H
#define SF2_ASCENSION_H
#include "sf2/account.h"
#ifdef __cplusplus
extern "C" {
#endif
/* The Ascension (docs/ASCENSION_PLAN.md): the tickets, the resistance, the run of five fights and the wheel of its rewards. */

/* ---- currencies beside money, rubies and the shadow energy: <Currencies>, kept in the variables Currency_<Name> as GiveCurrency writes them */
#define SF2_TICKET "AscensionTicket"
int64_t sf2_currency(const Sf2Account *account, const char *name);
void sf2_currency_add(Sf2Account *account, const char *name, int64_t by);
/* <CurrencyCost Name="AscensionTicket"> in the <Rules> of a fight; 0: none. */
int32_t sf2_ascension_cost(const Sf2Tree *stages, uint32_t fight);

/* ---- the resistance: <Resistances> of the save, from 0 to the MaxValue 1000 of internalSettings.xml (0x4a28a7fc) */
#define SF2_RESISTANCE "Resistance_2"
#define SF2_RESISTANCE_MOST 1000
int32_t sf2_resistance(const Sf2Account *account, const char *name);
void sf2_resistance_add(Sf2Account *account, const char *name, int32_t by);
/* The <Resistance> rows of the rules of a fight (kind 0x24): the largest Value any of them asks for, or -1. */
int32_t sf2_resistance_asked(const Sf2Tree *stages, uint32_t battle, uint32_t fight);
/* 0x4a4c07a8: what the damage of the player and of his opponent is multiplied with (0x4a496a88, +0x678): for each rule that asks for more than he has
 * 2^((has - asked) / 500) and 2^((asked - has) / 500). What a fighter has thrown or called later stands at 1, as in the original. */
void sf2_resistance_factors(const Sf2Tree *stages, uint32_t battle, uint32_t fight, const Sf2Account *account, float out[2]);
/* <Resistance> of the <Reward> with this number (sf2/reward.h), or 0. */
int32_t sf2_resistance_reward(const Sf2Tree *stages, uint32_t fight, uint32_t number);

/* ---- the wheel: RewardLottery, <Lottery Type="Bronze|Silver|Gold"> of a <Reward> */
enum { SF2_LOTTERY_SLOTS = 32 };
typedef struct {
    const Sf2Tree *stages, *items, *progress;
    uint32_t node;                          /* <Lottery> */
    uint32_t slots[SF2_LOTTERY_SLOTS], count;
    int64_t amounts[SF2_LOTTERY_SLOTS];     /* money or energy of the slot, drawn when the wheel opens: the reward keeps it (0x4a2837d4, 0x4a280adc) and the cell shows it */
    uint32_t all[SF2_LOTTERY_SLOTS], all_count;
    int64_t drawn[SF2_LOTTERY_SLOTS];
    uint32_t spins;                         /* so far */
} Sf2Lottery;
enum { SF2_PRIZE_NOTHING = 0, SF2_PRIZE_ITEM, SF2_PRIZE_MONEY, SF2_PRIZE_CURRENCY };
typedef struct { uint32_t kind, slot; const char *name; int64_t amount; } Sf2LotteryPrize;     /* slot: its place in the list the draw was made from; name: the Item or the Currency */

/* 0: this reward has no wheel. */
int sf2_lottery_open(Sf2Lottery *lottery, const Sf2Tree *stages, const Sf2Tree *items, const Sf2Tree *progress, const Sf2Account *account, uint32_t fight, uint32_t number,
    uint32_t *random);
/* 0x4a383c8c, before every spin: the slots whose <Level Min Max> fits and whose CancellingItem he does not have. */
void sf2_lottery_slots(Sf2Lottery *lottery, const Sf2Account *account);
/* 0x4a3840e0 with <LotteryRerollPrices>: 0 for the first spin, then 5, 10 ... 55 and 55 for all others. */
int32_t sf2_lottery_price(uint32_t spins);
/* 0x4a385ff4: takes the rubies, draws one of the slots (each alike: the Weight is not read there), and 0x4a3874f0: gives what is on it.
 * 0: nothing happened, he has too few rubies or there is no slot. */
int sf2_lottery_spin(Sf2Lottery *lottery, Sf2Account *account, uint32_t *random, Sf2LotteryPrize *prize);
/* 0x4a2837d4: money of a slot, the whole of base * multiplier with two digits, the second a 0 or a 5; never 0. */
int64_t sf2_lottery_money(int64_t base, double multiplier);
#ifdef __cplusplus
}
#endif
#endif
