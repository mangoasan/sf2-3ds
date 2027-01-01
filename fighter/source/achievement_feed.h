#pragma once
#include "sf2/achievements.h"
#include "sf2/fight_session.h"

/* What a fight tells the counters of the achievements (sf2/achievements.h). It only reads: the callbacks and the frames of the fight pass
 * here, and nothing goes back. feats is null where nothing counts: the dojo, the shop, the test. */
struct FeatFeed {
    Sf2Feats *feats = nullptr;
    bool popup = false;                                     /* one is on the screen: FeatPopup says so */
    bool gives_cap = false;                                 /* the victory lifts the player to the last level */

    void begin(Sf2Feats *f, bool cap) { *this = FeatFeed{}; feats = f; gives_cap = cap; }
    /* 0x4a408258, 0x4a40be94, the end of 0x4a40fab0. style: of the player after this hit. */
    void hit(const Sf2FightSession &s, uint32_t target, const Sf2HitRecord &r, int32_t style) {
        if (!feats) return;
        const uint32_t attacker = target ^ 1u;
        if (!attacker && !r.block && s.hurt[0].combo.shown) sf2_feats_combo(feats, s.hurt[0].combo.shown);
        if (style != level) { level = style; sf2_feats_style(feats, style); }
        Sf2FeatName names[kNames];
        Sf2FeatHit h{};
        if (const auto *move = s.live[attacker]->current)
            for (uint32_t i = 0; i < move->names.count && i < kNames; ++i) names[h.name_count++] = {move->names.items[i].data, static_cast<uint32_t>(move->names.items[i].length)};
        h.by_player = !attacker;
        h.first = r.first;
        h.head = r.head;
        h.block = r.block;
        h.shock = r.shock;
        h.disarm = r.disarm;
        h.fatal = s.hurt[target].health <= 0.0f;
        h.names = names;
        sf2_feats_hit(feats, &h);
    }
    /* After every frame of the fight: 0x4a4162c4 sees the end of a round once. */
    void frame(const Sf2FightSession &s) {
        const bool now = s.round.scored;
        if (feats && now && !scored) {
            const bool won = !s.round.winner;
            fallen += won;
            sf2_feats_round(feats, won, s.hurt[0].untouched, s.hurt[0].health, s.round.rules->seconds - s.round.seconds);
            level = 0;                                      /* the style begins anew with the next round */
        }
        scored = now;
    }
    /* 0x4a40b8ec: the fight is over and nobody else comes. */
    void end(const Sf2FightSession &s) {
        if (!feats || ended) return;
        ended = true;
        sf2_feats_end(feats, !s.round.winner, fallen, s.round.rules->rounds, gives_cap && !s.round.winner);
    }
    /* Fight +0x79b: the results wait until the last popup is gone. */
    bool waits() const { return feats && (popup || feats->queued); }

private:
    static constexpr uint32_t kNames = 48;
    int32_t level = 0;
    uint32_t fallen = 0;
    bool scored = false, ended = false;
};
