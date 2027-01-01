#pragma once
#include <cstdlib>
#include <cstring>
#include "sf2/account.h"
#include "sf2/data_tree.h"
#include "sf2/quest.h"

/* Settings of the port that the original does not have. They live in the variables of the save (Port*), so an old save reads them as off and
 * the quests never see them: no variable of the original begins with "Port".
 *
 * Special Edition (docs/SPECIAL_EDITION_ECONOMY.md, "Спецификация точного SE-мода"): off, the economy is the one of 1.9.38, untouched. On:
 *  - the rubies of a fight are the ones of Special Edition 3.0.9, in place of the Bonus of stages.xml: a Survival by the number of the beaten
 *    (VictoryPoints), the bodyguards and the boss by the act and the number of the fight, a Duel by the act and the level of the player, the
 *    Gate of Shadows 35; tournaments, trials and strangers none. Other battles (eclipse, ascension) keep the Bonus of 1.9.38;
 *  - the coins of a fight are those of 1.9.38 times the factor of the act (variant 1 of the document: the prices of 1.9.38 stay, the rewards
 *    grow as much as Special Edition made the things cheaper: x1.7 in act 1, x2.5 in acts 2 to 4, x3 from act 5 on), in whole tenths;
 *  - the experience is the one of 1.9.38;
 *  - an achievement gives the rubies of Special Edition where the document has them (feat_rubies), else those of 1.9.38. */
namespace special {
inline bool flag(const Sf2Account &a, const char *name) {
    const char *v = sf2_account_variable(&a, name);
    return v && !std::strcmp(v, "1");
}
inline void set_flag(Sf2Account &a, const char *name, bool on) { sf2_account_set(&a, name, on ? "1" : "0"); }

constexpr const char *kEdition = "PortSpecialEdition", *kImmortal = "PortCheatImmortal", *kWeak = "PortCheatWeakEnemy";
inline bool edition(const Sf2Account &a) { return flag(a, kEdition); }

/* The act of a battle node: the number of its ZONE_n, 1 for anything else. */
inline unsigned act_of_battle(const Sf2Tree &stages, uint32_t battle) {
    for (uint32_t n = battle; n != SF2_TREE_NONE; n = sf2_tree_parent(&stages, n)) {
        const char *name = sf2_tree_attribute_or(&stages, n, "Name", "");
        if (!std::strncmp(name, "ZONE_", 5) && name[5] >= '1' && name[5] <= '9') return static_cast<unsigned>(name[5] - '0');
    }
    return 1u;
}
inline unsigned act_of(const Sf2Tree &stages, const char *fight) {
    uint32_t battle = SF2_TREE_NONE;
    if (sf2_stage_fight(&stages, fight, &battle) == SF2_TREE_NONE || battle == SF2_TREE_NONE) return 1u;
    return act_of_battle(stages, battle);
}
inline const char *battle_type(const Sf2Tree &stages, const char *fight) {
    uint32_t battle = SF2_TREE_NONE;
    if (sf2_stage_fight(&stages, fight, &battle) == SF2_TREE_NONE || battle == SF2_TREE_NONE) return "";
    return sf2_tree_attribute_or(&stages, battle, "Type", "");
}

/* Coins: the money of 1.9.38 times tenths/10, rounded to the nearest coin. */
inline int64_t coin_tenths(unsigned act) { return act <= 1u ? 17 : act <= 4u ? 25 : 30; }
inline int64_t coins(int64_t money, unsigned act) { return money <= 0 ? money : (money * coin_tenths(act) + 5) / 10; }

/* The tables of SPECIAL_EDITION_ECONOMY.md, sections 1 to 3. */
namespace se {
constexpr int32_t kSurvival[6][10] = {          /* acts 1..6, VP 1..10 */
    {2, 4, 6, 8, 10, 12, 14, 16, 18, 20},  {3, 6, 9, 12, 15, 18, 21, 24, 27, 30},  {4, 8, 12, 15, 19, 23, 27, 31, 35, 39},
    {5, 9, 14, 19, 24, 28, 33, 38, 42, 47}, {6, 11, 17, 22, 28, 33, 39, 45, 50, 56}, {7, 13, 19, 26, 32, 39, 45, 51, 58, 64}};
constexpr int32_t kSurvivalInterlude[6][6] = {  /* the Survival_INTERMISSION of zones 1..6, VP 1..6 */
    {10, 15, 20, 25, 35, 45}, {11, 17, 22, 28, 39, 50}, {12, 19, 24, 31, 43, 55}, {13, 21, 26, 34, 47, 61}, {14, 23, 29, 37, 52, 67}, {15, 25, 32, 41, 57, 74}};
constexpr int32_t kSurvival7[6] = {17, 28, 35, 45, 63, 81};
constexpr int32_t kBosses[6][6] = {             /* acts 1..6, fights 1..6 (the 6th is the boss) */
    {0, 5, 8, 11, 14, 20}, {15, 18, 21, 24, 27, 35}, {19, 23, 27, 31, 35, 45}, {24, 28, 33, 38, 42, 55}, {28, 33, 39, 45, 50, 65}, {33, 37, 40, 45, 52, 70}};
constexpr int32_t kBossesInterlude[6] = {3, 6, 9, 12, 15, 85};      /* by VP 1..6 */
constexpr int32_t kHyperion[6] = {5, 8, 12, 15, 20, 50};
/* Duel: the first level of the act's table and its rubies; below the first the first, above the last the last. */
constexpr int32_t kDuelFirst[6] = {2, 7, 13, 19, 25, 31};
constexpr int32_t kDuel[6][5] = {{4, 5, 6, 7, 8}, {10, 11, 12, 13, 14}, {13, 14, 15, 17, 18}, {16, 17, 19, 20, 22}, {19, 20, 22, 24, 26}, {21, 24, 26, 28, 30}};
constexpr int32_t kDuelLast[6] = {8, 15, 19, 24, 28, 32};          /* from the first level + 5 on (act 1: from 6) */
} // namespace se

inline int32_t duel(unsigned act, uint32_t level) {
    const unsigned a = act - 1u;
    const int32_t first = se::kDuelFirst[a], l = static_cast<int32_t>(level);
    if (l <= first) return se::kDuel[a][0];
    const int32_t step = l - first;                 /* act 1: 3..5 are steps 1..3, 6 on is the last; acts 2..6: first+1..first+4, then the last */
    if (a == 0u) return step >= 4 ? se::kDuelLast[a] : se::kDuel[a][step];
    return step >= 5 ? se::kDuelLast[a] : se::kDuel[a][step];
}

/* The rubies of the end of a fight in Special Edition. fight: the <Fight> node; vp: the Reward of the outcome (in a Survival the number of
 * the beaten, otherwise 1 for a win and 0 for a loss); bonus: the Bonus of 1.9.38, kept for the battles the document does not name. */
inline int32_t rubies(const Sf2Tree &stages, uint32_t fight, uint32_t vp, bool won, uint32_t level, int32_t bonus) {
    const uint32_t battle = fight == SF2_TREE_NONE ? SF2_TREE_NONE : sf2_tree_parent(&stages, fight);
    if (battle == SF2_TREE_NONE) return bonus;
    const char *type = sf2_tree_attribute_or(&stages, battle, "Type", ""), *name = sf2_tree_attribute_or(&stages, battle, "Name", "");
    const unsigned act = act_of_battle(stages, battle);
    const bool interlude = std::strstr(name, "_INTERMISSION") != nullptr, seventh = act >= 7u;
    const uint32_t index = static_cast<uint32_t>(std::atoi(sf2_tree_attribute_or(&stages, fight, "Name", "0")));
    const auto cell = [](const int32_t *row, uint32_t n, uint32_t i) { return i == 0u ? 0 : row[(i > n ? n : i) - 1u]; };
    if (!std::strcmp(type, "SURVIVAL")) {
        if (seventh) return cell(se::kSurvival7, 6u, vp);
        if (act > 6u) return bonus;
        return interlude ? cell(se::kSurvivalInterlude[act - 1u], 6u, vp) : cell(se::kSurvival[act - 1u], 10u, vp);
    }
    if (!std::strcmp(type, "TOURNAMENT") || !std::strcmp(type, "CHALLENGE") || !std::strcmp(type, "HIDDEN")) {
        if (seventh && !std::strcmp(name, "MINIBOSS_SHROUD")) return won ? 10 : 0;
        return 0;
    }
    if (!won) return 0;
    if (!std::strcmp(type, "PERIODIC")) return seventh ? 50 : interlude ? 32 : act <= 6u ? duel(act, level) : bonus;
    if (!std::strcmp(type, "FINAL_BATTLE")) return 35;
    if (!std::strcmp(type, "BOSSES")) {
        if (seventh) return !std::strcmp(name, "BOSS_TITAN") ? (index >= 6u ? 100 : 0) : !std::strcmp(name, "C3_FightWithMay") ? 70 : 50;
        return act <= 6u && index >= 1u && index <= 6u ? se::kBosses[act - 1u][index - 1u] : bonus;
    }
    if (!std::strcmp(type, "FINAL_BATTLE_TITAN")) return index >= 6u ? 100 : 50;
    if (!std::strcmp(type, "BOSSES_INTERMISSION")) {
        if (!std::strcmp(name, "MINIBOSS_HYPERION")) return cell(se::kHyperion, 6u, vp);
        if (!std::strcmp(name, "CLIFFHANGER_STONE_FOREST")) return 50;
        return cell(se::kBossesInterlude, 6u, vp);
    }
    return bonus;
}

/* An achievement: the rubies of Special Edition 3.0.9 where SPECIAL_EDITION_ECONOMY.md section 5 gives them, otherwise those of 1.9.38. */
inline int32_t feat_rubies(const char *name, int32_t original) {
    static constexpr struct { const char *name; int32_t rubies; } kKnown[] = {
        {"Achievement_Name_Bodyguards_1", 2}, {"Achievement_Name_Bodyguards_2", 4}, {"Achievement_Name_Bodyguards_3", 6},
        {"Achievement_Name_Bodyguards_4", 8}, {"Achievement_Name_Bodyguards_5", 10}, {"Achievement_Name_Bodyguards_6", 12},
        {"Achievement_Name_Boss_1", 3}, {"Achievement_Name_Boss_2", 3}, {"Achievement_Name_Boss_3", 3},
        {"Achievement_Name_Boss_4", 7}, {"Achievement_Name_Boss_5", 9}, {"Achievement_Name_Boss_6", 12}};
    for (const auto &k : kKnown) if (!std::strcmp(k.name, name)) return k.rubies;
    return original;
}
} // namespace special
