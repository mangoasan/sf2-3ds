#include "sf2/achievements.h"

#include <stdlib.h>
#include <string.h>

/* Type of a <Counter>, or its Name where the original looks for that (0x4a3f42bc BlockedRound; HeadKick by its Type HeadHit is never asked
 * for: 0x4a3f460c wants a Type HeadKick). */
static const char *const kKinds[SF2_FEAT_KINDS] = {
    "PerfectRound", "Enchantments", "FirstHits", "ComboCount", "Style", "HeadHitRound", "Disarm", "BlockedRound", "Losses", "HealthRemained", "RoundQuicker",
    "RoundLonger", "BodyguardsWin", "BossWin", "BossNoLose", "TournamentsBeaten", "ChallangesBeaten", "DailyBeaten", "SurvivalRounds", "RestrictedAnimation", "HeadHit",
    "FightBeaten", "WinBattle", "DifficultyWin", "MaximumLevel", "ShockWin"};

static int same(const char *a, const char *b) { return !strcmp(a, b); }
static void copy(char *out, size_t size, const char *text) {
    const size_t n = strlen(text), kept = n < size ? n : size - 1u;
    memcpy(out, text, kept);
    memset(out + kept, 0, size - kept);
}
static const char *word(const Sf2Feats *f, uint32_t node, const char *name) { return sf2_tree_attribute_or(f->tree, node, name, ""); }
static int32_t need(const Sf2Feats *f, uint32_t node) { return sf2_tree_integer(f->tree, node, "CounterValue", 0); }

/* ------------------------------------------------------------ the account */

static Sf2AccountCounter *counter_of(Sf2Account *a, const char *name, int make) {
    for (uint32_t i = 0; i < a->counter_count; ++i) if (same(a->counters[i].name, name)) return &a->counters[i];
    if (!make) return NULL;
    if (a->counter_count == SF2_ACCOUNT_COUNTERS || strlen(name) >= SF2_NAME) { ++a->lost; return NULL; }
    Sf2AccountCounter *row = &a->counters[a->counter_count++];
    memset(row, 0, sizeof(*row));
    copy(row->name, SF2_NAME, name);
    return row;
}
static int32_t stored(const Sf2Feats *f, uint32_t node) {
    const Sf2AccountCounter *row = counter_of(f->account, word(f, node, "Name"), 0);
    return row ? row->value : 0;
}
static Sf2AccountFeat *feat_of(Sf2Account *a, const char *name) {
    for (uint32_t i = 0; i < a->feat_count; ++i) if (same(a->feats[i].name, name)) return &a->feats[i];
    return NULL;
}
/* 0x4a289478. */
static int give(Sf2Feats *f, uint32_t node) {
    Sf2Account *a = f->account;
    const char *name = word(f, node, "Name");
    if (feat_of(a, name)) return 0;
    if (a->feat_count == SF2_ACCOUNT_FEATS || strlen(name) >= SF2_NAME) { ++a->lost; return 0; }
    Sf2AccountFeat *row = &a->feats[a->feat_count++];
    memset(row, 0, sizeof(*row));
    copy(row->name, SF2_NAME, name);
    return 1;
}
/* 0x4a6b8188, 0x4a6b9f48: what the counter has reached. */
static uint32_t give_reached(Sf2Feats *f, const Sf2FeatCounter *c) {
    uint32_t n = 0;
    if (c->list == SF2_TREE_NONE) return 0;
    const int32_t value = stored(f, c->node);
    for (uint32_t i = sf2_tree_child(f->tree, c->list, "Achievement"); i != SF2_TREE_NONE && need(f, i) <= value; i = sf2_tree_next(f->tree, i, "Achievement")) n += (uint32_t)give(f, i);
    return n;
}

/* ------------------------------------------------------------ the file */

int sf2_feats_open(Sf2Feats *f, const Sf2Tree *t, Sf2Account *account) {
    memset(f, 0, sizeof(*f));
    f->tree = t;
    f->account = account;
    f->lists = sf2_tree_child(t, 0, "Achievements");
    const uint32_t all = sf2_tree_child(t, 0, "AchievementCounter");
    if (f->lists == SF2_TREE_NONE || all == SF2_TREE_NONE) return 0;
    for (uint32_t i = sf2_tree_child(t, all, "Counter"); i != SF2_TREE_NONE; i = sf2_tree_next(t, i, "Counter")) {
        if (f->count == SF2_FEATS_COUNTERS) return 0;
        Sf2FeatCounter *c = &f->counters[f->count++];
        const char *name = word(f, i, "Name"), *type = word(f, i, "Type"), *span = word(f, i, "CounterSpan"), *value = word(f, i, "Value");
        c->node = i;
        c->list = sf2_tree_find(t, f->lists, "Counter", "Name", name);
        c->value = strtof(value, NULL);
        c->span = same(span, "Round") ? 1u : same(span, "Fight") ? 2u : 0u;         /* 0x4a24a1f0 */
        const char *key = *type ? type : name;
        while (c->kind < SF2_FEAT_KINDS && !same(kKinds[c->kind], key)) ++c->kind;
        if (c->kind == SF2_FEAT_KINDS) ++f->unknown;
        for (uint32_t n = sf2_tree_child(t, i, NULL); n != SF2_TREE_NONE; n = sf2_tree_next(t, n, NULL))
            if (!same(sf2_tree_tag(t, n), "Battle") && !same(sf2_tree_tag(t, n), "WinBattle")) ++f->unknown;
    }
    return !f->unknown;
}

/* ------------------------------------------------------------ counting */

/* 0x4a24bde8 with the Operator And of every counter: <Battle Type Not>. */
static int fits(const Sf2Feats *f, const Sf2FeatCounter *c) {
    for (uint32_t n = sf2_tree_child(f->tree, c->node, "Battle"); n != SF2_TREE_NONE; n = sf2_tree_next(f->tree, n, "Battle"))
        if (same(word(f, n, "Type"), f->type) == (sf2_tree_integer(f->tree, n, "Not", 0) != 0)) return 0;
    return 1;
}
static int told(const Sf2Feats *f, uint32_t node) {
    for (uint32_t i = 0; i < f->told_count; ++i) if (f->told[i] == node) return 1;
    return feat_of(f->account, word(f, node, "Name")) != NULL;
}
/* 0x4a40cf0c: the last achievement the sum has reached joins the popups, all of them are marked (0x4a6b7ee0). */
static void tell(Sf2Feats *f, const Sf2FeatCounter *c) {
    if (c->list == SF2_TREE_NONE) return;
    const int32_t before = stored(f, c->node);
    uint32_t found = SF2_TREE_NONE;
    for (uint32_t i = sf2_tree_child(f->tree, c->list, "Achievement"); i != SF2_TREE_NONE; i = sf2_tree_next(f->tree, i, "Achievement")) {
        const int32_t limit = need(f, i);
        if (before > limit) continue;
        if (before + c->count < limit) break;
        if (!told(f, i)) {
            found = i;
            if (f->told_count < SF2_FEATS_ROWS) f->told[f->told_count++] = i;
        } else if (before + c->count <= limit) break;
    }
    if (found == SF2_TREE_NONE) return;
    if (f->queued == SF2_FEATS_QUEUE) { ++f->refused; return; }
    f->queue[f->queued++] = found;
}
/* 0x4a3f1bac: the condition, MinDifficulty < difficulty < MaxDifficulty, one more. */
static void count(Sf2Feats *f, Sf2FeatCounter *c) {
    if (!c->here || !fits(f, c)) return;
    const char *low = sf2_tree_attribute(f->tree, c->node, "MinDifficulty"), *high = sf2_tree_attribute(f->tree, c->node, "MaxDifficulty");
    if ((low && !(strtof(low, NULL) < f->difficulty)) || (high && !(f->difficulty < strtof(high, NULL)))) return;
    ++c->count;
    if (c->span != 2u) tell(f, c);
}
static void count_all(Sf2Feats *f, uint32_t kind) {
    for (uint32_t i = 0; i < f->count; ++i) if (f->counters[i].kind == kind) count(f, &f->counters[i]);
}
/* Value <= number. */
static void count_from(Sf2Feats *f, uint32_t kind, float number) {
    for (uint32_t i = 0; i < f->count; ++i) if (f->counters[i].kind == kind && f->counters[i].value <= number) count(f, &f->counters[i]);
}

void sf2_feats_fight(Sf2Feats *f, const Sf2FeatFight *fight) {
    f->open = 1u;
    copy(f->name, sizeof(f->name), fight->name);
    copy(f->type, sizeof(f->type), fight->type);
    copy(f->weapon, sizeof(f->weapon), fight->weapon && *fight->weapon ? fight->weapon : "Fists");
    f->last = fight->last;
    f->eclipse = fight->eclipse;
    f->difficulty = fight->difficulty;
    f->struck = f->shocked = f->lost_round = f->queued = f->told_count = 0u;
    for (uint32_t i = 0; i < f->count; ++i) {
        Sf2FeatCounter *c = &f->counters[i];
        const char *eclipse = word(f, c->node, "EclipseMode");                  /* 0x4a24a280 */
        c->here = same(eclipse, "1") ? fight->eclipse != 0u : same(eclipse, "0") ? fight->eclipse == 0u : 1u;
        c->count = 0;
        c->broken = 0u;
    }
}

static int struck_with(const Sf2FeatHit *hit, const char *name) {                /* 0x4a46bd34 */
    const size_t n = strlen(name);
    for (uint32_t i = 0; i < hit->name_count; ++i) if (hit->names[i].length == n && !memcmp(hit->names[i].data, name, n)) return 1;
    return 0;
}

void sf2_feats_hit(Sf2Feats *f, const Sf2FeatHit *hit) {
    if (!f->open) return;
    if (!hit->by_player) {                                  /* 0x4a3f452c */
        f->struck = 1u;
        if (hit->shock) f->shocked = 1u;
        if (!hit->block) for (uint32_t i = 0; i < f->count; ++i) if (f->counters[i].kind == SF2_FEAT_BLOCKED_ROUND) f->counters[i].broken = 1u;
        return;
    }
    if (hit->first && !hit->block) count_all(f, SF2_FEAT_FIRST_HITS);
    if (hit->disarm) count_all(f, SF2_FEAT_DISARM);
    for (uint32_t i = 0; i < f->count; ++i) {
        Sf2FeatCounter *c = &f->counters[i];
        if (c->kind != SF2_FEAT_RESTRICTED) continue;
        const char *weapon = word(f, c->node, "Weapon");
        if (!struck_with(hit, word(f, c->node, "Animation")) || (*weapon && !same(weapon, f->weapon))) c->broken = 1u;
        if (hit->fatal && !c->broken) count(f, c);
    }
    if (!hit->fatal) return;
    if (hit->head) count_all(f, SF2_FEAT_HEAD_HIT_ROUND);
    for (uint32_t i = 0; i < f->count; ++i)
        if (f->counters[i].kind == SF2_FEAT_BLOCKED_ROUND && !f->counters[i].broken && f->struck) count(f, &f->counters[i]);
}

void sf2_feats_combo(Sf2Feats *f, uint32_t hits) { if (f->open) count_from(f, SF2_FEAT_COMBO, (float)hits); }
void sf2_feats_style(Sf2Feats *f, int32_t level) { if (f->open) count_from(f, SF2_FEAT_STYLE, (float)level); }

void sf2_feats_round(Sf2Feats *f, uint32_t won, uint32_t perfect, float health, int32_t seconds) {
    if (!f->open) return;
    if (won) {
        const float passed = (float)seconds;
        for (uint32_t i = 0; i < f->count; ++i) if (f->counters[i].kind == SF2_FEAT_ROUND_QUICKER && !(f->counters[i].value < passed)) count(f, &f->counters[i]);
        count_from(f, SF2_FEAT_ROUND_LONGER, passed);
        for (uint32_t i = 0; i < f->count; ++i) if (f->counters[i].kind == SF2_FEAT_HEALTH_REMAINED && !(f->counters[i].value < health)) count(f, &f->counters[i]);
        if (perfect) count_all(f, SF2_FEAT_PERFECT_ROUND);
        if (f->shocked) count_all(f, SF2_FEAT_SHOCK_WIN);
    } else f->lost_round = 1u;
    f->struck = f->shocked = 0u;                            /* 0x4a3f13ac; +0x86c with the next round */
    for (uint32_t i = 0; i < f->count; ++i) if (f->counters[i].span == 1u) f->counters[i].broken = 0u;
}

void sf2_feats_end(Sf2Feats *f, uint32_t won, uint32_t beaten, uint32_t rounds, uint32_t level_cap) {
    if (!f->open) return;
    if (!won) count_all(f, SF2_FEAT_LOSSES);
    else {
        if (same(f->type, "BOSSES") || same(f->type, "BOSSES_REPLAYABLE") || same(f->type, "FINAL_BATTLE_TITAN")) {      /* 2, 0xb, 0x16 of 0x4a26195c */
            count_all(f, f->last ? SF2_FEAT_BOSS : SF2_FEAT_BODYGUARDS);
            if (f->last && !f->lost_round) count_all(f, SF2_FEAT_BOSS_NO_LOSE);
        } else if (f->last && same(f->type, "TOURNAMENT")) count_all(f, SF2_FEAT_TOURNAMENTS);
        else if (f->last && same(f->type, "CHALLENGE")) count_all(f, SF2_FEAT_CHALLENGES);
        for (uint32_t i = 0; i < f->count; ++i) {
            Sf2FeatCounter *c = &f->counters[i];
            if (c->kind == SF2_FEAT_FIGHT_BEATEN && (same(word(f, c->node, "Fight"), f->name) || same(word(f, c->node, "Fight2"), f->name))) count(f, c);
        }
        for (uint32_t i = 0; i < f->count; ++i) {           /* 0x4a24a414: every <WinBattle> has to be this fight */
            Sf2FeatCounter *c = &f->counters[i];
            if (c->kind != SF2_FEAT_WIN_BATTLE) continue;
            int all = 1;
            for (uint32_t n = sf2_tree_child(f->tree, c->node, "WinBattle"); n != SF2_TREE_NONE; n = sf2_tree_next(f->tree, n, "WinBattle")) {
                const char *name = word(f, n, "Name");
                const Sf2AccountFight *row = sf2_account_fight(f->account, name, 0);
                if (!same(name, f->name) && !(row && row->wins)) all = 0;
            }
            if (all) count(f, c);
        }
        count_all(f, SF2_FEAT_DIFFICULTY);
    }
    if (level_cap) count_all(f, SF2_FEAT_MAXIMUM_LEVEL);
    if (same(f->type, "SURVIVE") || same(f->type, "SURVIVAL")) count_from(f, SF2_FEAT_SURVIVAL_ROUNDS, (float)beaten);
    for (uint32_t i = 0; i < f->count; ++i) {               /* 0x4a3f357c: every round of the fight, or nothing */
        Sf2FeatCounter *c = &f->counters[i];
        if (c->span != 2u || !c->here || !fits(f, c)) continue;
        c->count = c->count == (int32_t)rounds;
        tell(f, c);
    }
}

uint32_t sf2_feats_close(Sf2Feats *f) {
    uint32_t n = 0;
    if (!f->open) return 0;
    for (uint32_t i = 0; i < f->count; ++i) {
        Sf2FeatCounter *c = &f->counters[i];
        if (!c->here || c->count <= 0) continue;
        Sf2AccountCounter *row = counter_of(f->account, word(f, c->node, "Name"), 1);
        if (row) {
            row->value = row->value > INT32_MAX - c->count ? INT32_MAX : row->value + c->count;
            if (c->kind == SF2_FEAT_WIN_BATTLE) row->value = 1;                 /* 0x4a28bed8 */
            n += give_reached(f, c);
        }
        c->count = 0;
    }
    f->open = 0u;
    return n;
}

uint32_t sf2_feats_enchanted(Sf2Feats *f) {
    uint32_t n = 0;
    for (uint32_t i = 0; i < f->count; ++i) {
        if (f->counters[i].kind != SF2_FEAT_ENCHANTMENTS) continue;
        Sf2AccountCounter *row = counter_of(f->account, word(f, f->counters[i].node, "Name"), 1);
        if (!row) continue;
        if (row->value < INT32_MAX) ++row->value;
        n += give_reached(f, &f->counters[i]);
    }
    return n;
}

void sf2_feats_drop(Sf2Feats *f) { f->open = f->queued = 0u; }

uint32_t sf2_feats_next(Sf2Feats *f) {
    if (!f->queued) return SF2_TREE_NONE;
    uint32_t best = 0;
    for (uint32_t i = 1; i < f->queued; ++i)
        if (sf2_tree_integer(f->tree, f->queue[i], "Priority", 0) >= sf2_tree_integer(f->tree, f->queue[best], "Priority", 0)) best = i;
    const uint32_t node = f->queue[best];
    --f->queued;
    memmove(f->queue + best, f->queue + best + 1u, (f->queued - best) * sizeof(f->queue[0]));
    return node;
}

int sf2_feats_level_cap(const Sf2Account *a, const Sf2Tree *progress, int64_t gain) {
    const uint32_t all = sf2_tree_child(progress, 0, "Thresholds");
    int32_t last = 0;
    if (all != SF2_TREE_NONE) for (uint32_t i = sf2_tree_child(progress, all, "Threshold"); i != SF2_TREE_NONE; i = sf2_tree_next(progress, i, "Threshold")) last = sf2_tree_integer(progress, i, "Level", 0);
    const int64_t limit = sf2_account_threshold(progress, a->level);
    return limit > 0 && a->experience + gain >= limit && (int32_t)a->level + 1 == last;
}

/* ------------------------------------------------------------ a save from before */

uint32_t sf2_feats_adopt(Sf2Feats *f, const Sf2Tree *stages) {
    Sf2Account *a = f->account;
    uint32_t given = 0, defeats = 0, battles[2] = {0, 0};
    if (a->counter_count || a->feat_count) return 0;
    for (uint32_t i = 0; i < a->fight_count; ++i) defeats += a->fights[i].losses;
    const uint32_t zones = sf2_tree_child(stages, 0, "Zones");
    for (uint32_t z = zones == SF2_TREE_NONE ? zones : sf2_tree_child(stages, zones, "Zone"); z != SF2_TREE_NONE; z = sf2_tree_next(stages, z, "Zone"))
        for (uint32_t b = sf2_tree_child(stages, z, "Battle"); b != SF2_TREE_NONE; b = sf2_tree_next(stages, b, "Battle")) {
            const char *type = sf2_tree_attribute_or(stages, b, "Type", "");
            const int challenge = same(type, "CHALLENGE");
            uint32_t last = SF2_TREE_NONE;
            if (!challenge && !same(type, "TOURNAMENT")) continue;
            for (uint32_t n = sf2_tree_child(stages, b, "Fight"); n != SF2_TREE_NONE; n = sf2_tree_next(stages, n, "Fight")) last = n;
            if (last == SF2_TREE_NONE) continue;
            char name[3u * SF2_NAME];
            const char *const parts[3] = {sf2_tree_attribute_or(stages, z, "Name", ""), sf2_tree_attribute_or(stages, b, "Name", ""), sf2_tree_attribute_or(stages, last, "Name", "")};
            size_t at = 0;
            for (uint32_t i = 0; i < 3u; ++i) {
                const size_t n = strlen(parts[i]);
                if (at + n + 2u > sizeof(name)) { at = 0; break; }
                memcpy(name + at, parts[i], n);
                at += n;
                name[at++] = '|';
            }
            if (!at) continue;
            name[at - 1u] = 0;
            const Sf2AccountFight *row = sf2_account_fight(a, name, 0);
            battles[challenge] += row && row->wins;
        }
    for (uint32_t i = 0; i < f->count; ++i) {
        const Sf2FeatCounter *c = &f->counters[i];
        if (same(word(f, c->node, "EclipseMode"), "1")) continue;
        uint32_t value = 0;
        if (c->kind == SF2_FEAT_LOSSES) value = defeats;
        else if (c->kind == SF2_FEAT_TOURNAMENTS) value = battles[0];
        else if (c->kind == SF2_FEAT_CHALLENGES) value = battles[1];
        else if (c->kind == SF2_FEAT_FIGHT_BEATEN) {
            const Sf2AccountFight *row = sf2_account_fight(a, word(f, c->node, "Fight"), 0);
            value = row ? row->wins : 0u;
        }
        if (!value) continue;
        Sf2AccountCounter *row = counter_of(a, word(f, c->node, "Name"), 1);
        if (!row) continue;
        row->value = value > INT32_MAX ? INT32_MAX : (int32_t)value;
        given += give_reached(f, c);
    }
    return given;
}

/* ------------------------------------------------------------ the page */

uint32_t sf2_feats_rows(const Sf2Feats *f, Sf2FeatRow *rows, uint32_t capacity) {
    uint32_t n = 0;
    for (uint32_t c = sf2_tree_child(f->tree, f->lists, "Counter"); c != SF2_TREE_NONE; c = sf2_tree_next(f->tree, c, "Counter")) {
        const int32_t value = stored(f, c);
        for (uint32_t i = sf2_tree_child(f->tree, c, "Achievement"); i != SF2_TREE_NONE; i = sf2_tree_next(f->tree, i, "Achievement")) {
            const Sf2AccountFeat *mine = feat_of(f->account, word(f, i, "Name"));
            if (!mine && sf2_tree_integer(f->tree, i, "Hidden", 0)) continue;
            if (n == capacity) return n;
            Sf2FeatRow *r = &rows[n++];
            r->node = i;
            r->need = need(f, i);
            r->value = mine || value > r->need ? r->need : value;
            r->reached = mine != NULL;
            r->taken = mine && mine->taken;
            if (!mine && value < r->need) break;
        }
    }
    return n;
}

uint32_t sf2_feats_waiting(const Sf2Feats *f) {
    uint32_t n = 0;
    for (uint32_t i = 0; i < f->account->feat_count; ++i) n += !f->account->feats[i].taken;
    return n;
}

int sf2_feats_take(Sf2Feats *f, uint32_t node) {
    Sf2AccountFeat *row = feat_of(f->account, word(f, node, "Name"));
    if (!row || row->taken) return 0;
    row->taken = 1u;
    f->account->money += sf2_tree_integer(f->tree, node, "MoneyPrize", 0);
    f->account->bonus += sf2_tree_integer(f->tree, node, "BonusPrize", 0);
    return 1;
}
