#pragma once
#include <cmath>
#include "hit_sparks.h"
#include "sf2/fight_camera.h"
#include "sf2/fight_child.h"

/* Pictures of the Action Effect (tools/sf2_move_effects.py): smoke of the invisibility, a magic that flies, lightning. The engine tells of every
 * Action when it runs (channels 7, 8, 9 of its listener), so nothing here guesses frames. As in 0x4a4a6618, 0x4a4a6c10 and 0x4a4a69b8:
 *   - an effect belongs to the model whose Action it was; with Follow it takes the place and the side of that model in every frame of the fight,
 *     through all its Moves, until a StopEffect of its Name, a StopFollowEffect (it stays where it is) or the end of the model;
 *   - a picture stays TimeScale / 60 seconds of the fight: the pause of a hit holds it, slow motion slows it;
 *   - OnBackground: behind the fighters, else over them; both under the front layers of the location;
 *   - size: Scale * 0x4a8fa43c, which 0x4a1ca228 sets to 2 for the 768 set of pictures (1 for the 1536 set). These are the pictures here.
 * The atlases are here only while a fighter of this fight, or what he throws, has such an Action. */
class MoveEffects {
    static constexpr float kAssetScale = 2.0f;
    enum class On : uint8_t { Move, Called, Hit };          /* Called: of a Trigger; Hit: the flash of its HitEffect */
    struct Effect { const char *move, *node, *name; unsigned clip, number; float scale, seconds, shift_x, shift_y; On on; bool follow, looped; char whose; bool behind; };       /* whose: Me, Enemy or Parent, the first letter */
    struct Clip { HudTexture texture; std::vector<SparkPart> parts; };
    /* owner: 1 and 2 the fighters, then the missiles by their serial. free: it follows nobody any more. */
    struct Run { bool on, free, fresh; unsigned effect; float x, y, side, time; uint32_t owner; };
    struct Action { uint32_t id; int32_t effect; const char *leave; };      /* effect -1: a StopFollowEffect of the Name leave */
    static constexpr unsigned kRuns = 48u;
    TreeFile file;
    const Sf2Tree *told = nullptr;                          /* moves/shown.sf2: the numbers of the Actions of this pack */
    std::vector<Effect> effects;
    std::vector<Action> actions;
    std::vector<Clip> clips;
    Run runs[kRuns]{};

    static float number(const Sf2Tree &t, uint32_t n, const char *name) { return std::strtof(sf2_tree_attribute_or(&t, n, name, "0"), nullptr); }
    static unsigned whole(const Sf2Tree &t, uint32_t n, const char *name) { return static_cast<unsigned>(std::strtoul(sf2_tree_attribute_or(&t, n, name, "0"), nullptr, 10)); }

public:
    uint32_t shown = 0;                                     /* how many have begun in this fight */

    void unload() {
        for (auto &c : clips) c.texture.destroy();
        clips.clear();
        effects.clear();
        actions.clear();
        file.unload();
        reset();
    }
    void reset() { clear(); shown = 0; }
    void clear() { for (auto &r : runs) r.on = false; }     /* the next round, 0x4a4a6cf8 */
    uint32_t why = 0;                                       /* where load stopped */
    /* Those of the Moves both fighters own. */
    /* unit: pixels of the screen for one of the location (240 / its height); the camera only moves away, so a clip is drawn at most at
     * Scale * unit. One that stays under 3/4 of its size there leaves out its first level, as the pictures of the location do (FightScene::load):
     * a quarter of the memory, 340 KB instead of 1.3 MB for 512 x 512, which a boss with children needs (ZONE_3 BOSS_BUTCHER 6). */
    bool load(const Sf2FightSession &session, float unit, const Sf2Tree *shown) {
        unload();
        told = shown && shown->nodes ? shown : nullptr;
        why = 1u;                                           /* 1 no file, 2 a Clip the file has not, 3 the picture of a Clip (memory) */
        if (!file.load("romfs:/moves/effects.sf2")) return false;
        const Sf2Tree &t = file.tree;
        std::vector<const char *> names;
        for (uint32_t n = sf2_tree_child(&t, 0, "Effect"); n != SF2_TREE_NONE; n = sf2_tree_next(&t, n, "Effect")) {
            const char *move = sf2_tree_attribute_or(&t, n, "Move", "");
            bool owned = false;
            for (const auto &f : session.fighters)
                for (uint32_t k = 0; k < f.set.moves.count && !owned; ++k) {
                    const auto &list = f.set.moves.items[k]->move->names;
                    owned = list.count && list.items[0].length == std::strlen(move) && !std::memcmp(list.items[0].data, move, list.items[0].length);
                }
            /* Of a missile: the Moves of the pack whose animation is here. A fight loads only those of its own loadouts (move_pack.h). */
            for (uint32_t k = 0; k < session.pack->move_count && !owned && has_children(session); ++k) owned = of_missile(session, k, move);
            for (uint32_t c = told && !owned ? sf2_tree_child(told, 0, "Call") : SF2_TREE_NONE; c != SF2_TREE_NONE && !owned; c = sf2_tree_next(told, c, "Call"))
                owned = !std::strcmp(sf2_tree_attribute_or(told, c, "Trigger", ""), move) && triggered(session, whole(*told, c, "Id"));
            if (!owned) continue;
            const char *clip = sf2_tree_attribute_or(&t, n, "Clip", "");
            unsigned c = 0;
            while (c < names.size() && std::strcmp(names[c], clip)) ++c;
            if (c == names.size()) names.push_back(clip);
            effects.push_back({move, sf2_tree_attribute_or(&t, n, "Node", ""), sf2_tree_attribute_or(&t, n, "Name", ""), c, whole(t, n, "Number"), number(t, n, "Scale"), number(t, n, "TimeScale") / 60.0f, number(t, n, "ShiftX"), number(t, n, "ShiftY"),
                               when(sf2_tree_attribute_or(&t, n, "On", "")), whole(t, n, "Follow") != 0u, whole(t, n, "Looped") != 0u,
                               *sf2_tree_attribute_or(&t, n, "Player", "Me"), whole(t, n, "OnBackground") != 0u});
        }
        tie(session, t);
        clips.resize(names.size());
        for (size_t c = 0; c < names.size(); ++c) {
            const uint32_t n = sf2_tree_find(&t, 0, "Clip", "Name", names[c]);
            why = 2u;
            if (n == SF2_TREE_NONE) return false;
            const HudTextureSpec spec = {sf2_tree_attribute_or(&t, n, "File", ""), static_cast<uint16_t>(whole(t, n, "Width")), static_cast<uint16_t>(whole(t, n, "Height")), whole(t, n, "Bytes"), whole(t, n, "Crc")};
            why = 3u;
            float most = 0.0f;
            for (const Effect &e : effects) if (e.clip == c && e.scale > most) most = e.scale;
            /* The first level needs four times the memory. Without room for it and for the rest of the fight the second one is stretched. */
            const bool room = linearSpaceFree() > spec.bytes * 3u + kSpare;
            if (!clips[c].texture.load(spec, true, most * kAssetScale * unit < 0.75f || !room ? 1 : 0, false)) return false;
            for (uint32_t p = sf2_tree_child(&t, n, "P"); p != SF2_TREE_NONE; p = sf2_tree_next(&t, p, "P"))
                clips[c].parts.push_back({static_cast<uint16_t>(whole(t, p, "X")), static_cast<uint16_t>(whole(t, p, "Y")), static_cast<uint16_t>(whole(t, p, "W")), static_cast<uint16_t>(whole(t, p, "H")),
                                          static_cast<uint16_t>(whole(t, p, "R")), static_cast<int16_t>(sf2_tree_integer(&t, p, "A", 0)), static_cast<int16_t>(sf2_tree_integer(&t, p, "U", 0))});
        }
        return true;
    }
    /* The Trigger an Action of this pack belongs to, or NULL: a Move has it. */
    const char *trigger_of(uint32_t action) const {
        for (uint32_t c = told ? sf2_tree_child(told, 0, "Call") : SF2_TREE_NONE; c != SF2_TREE_NONE; c = sf2_tree_next(told, c, "Call"))
            if (whole(*told, c, "Id") == action) return sf2_tree_attribute_or(told, c, "Trigger", "");
        return nullptr;
    }
    /* Channel 7. who: the model of the Action, a fighter or a missile. */
    void call(const Sf2FightSession &session, uint32_t action, const Sf2FightModel *who) {
        for (const Action &a : actions) {
            if (a.id != action || a.effect < 0) continue;
            Owner o;
            if (!owner(session, who, o)) return;
            unsigned slot = 0;
            while (slot < kRuns && runs[slot].on) ++slot;
            if (slot == kRuns) { ++lost; return; }
            Run r{true, false, true, static_cast<unsigned>(a.effect), 0.0f, 0.0f, o.side, 0.0f, o.serial};
            if (!place(session, o, effects[r.effect], r)) return;
            runs[slot] = r;
            ++shown;
            return;
        }
    }
    /* Channel 8: StopEffect takes away the first effect of this model with its Name, one before and one behind the fighters. Without a Name: any. */
    void stop(const Sf2FightSession &session, uint32_t action, const Sf2FightModel *who) {
        Owner o;
        for (uint32_t c = told ? sf2_tree_child(told, 0, "Stop") : SF2_TREE_NONE; c != SF2_TREE_NONE; c = sf2_tree_next(told, c, "Stop"))
            if (whole(*told, c, "Id") == action) {
                if (owner(session, who, o))
                    for (const bool behind : {false, true}) if (Run *r = named(o.serial, sf2_tree_attribute_or(told, c, "Name", ""), behind)) r->on = false;
                return;
            }
    }
    /* Channel 9: StopFollowEffect. */
    void leave(const Sf2FightSession &session, uint32_t action, const Sf2FightModel *who) {
        Owner o;
        for (const Action &a : actions)
            if (a.id == action && a.effect < 0) {
                if (owner(session, who, o))
                    for (const bool behind : {false, true}) if (Run *r = named(o.serial, a.leave, behind)) r->free = true;
                return;
            }
    }
    /* The flash of a HitEffect of such a Trigger: its pictures as a clip of sf2_fight_spark_start, 0: not here. */
    static constexpr uint32_t kFlash = 0x100u;
    uint32_t flash_frames() const { const Clip *c = flash(); return c ? static_cast<uint32_t>(c->parts.size()) : 0u; }
    void draw_flash(const Sf2FightSpark &s, const FightScene::View &v) const {
        const Clip *c = flash();
        if (!c || s.clip != kFlash || !s.visible || !s.frame || s.frame > c->parts.size() || s.angle != s.angle) return;
        const SparkPart &p = c->parts[s.frame - 1u];
        float at[2];
        sf2_fight_spark_place(&s, p.across, p.up, at);
        const float scale = s.scale * v.scale;
        c->texture.draw_turned(p.x, p.y, p.width, p.height, p.rotated, v.model_x(at[0]), v.model_y(at[1]), p.width * scale, -p.height * scale, -s.angle * (float(M_PI) / 180.0f));
    }
    /* <ShakeScreen> of a Move or of a Trigger: the numbers of the Action the engine has just told of. */
    bool shake(const Sf2MoveText &move, uint32_t frame, Sf2FightHitShake &out) const {
        const Sf2Tree &t = file.tree;
        for (uint32_t n = t.nodes ? sf2_tree_child(&t, 0, "Shake") : SF2_TREE_NONE; n != SF2_TREE_NONE; n = sf2_tree_next(&t, n, "Shake")) {
            if (!same(move, sf2_tree_attribute_or(&t, n, "Move", "")) || whole(t, n, "Frame") != frame) continue;
            out = {number(t, n, "AmplitudeX"), number(t, n, "AmplitudeY"), number(t, n, "FrequencyX"), number(t, n, "FrequencyY"),
                   static_cast<int32_t>(whole(t, n, "PauseTime")), static_cast<int32_t>(whole(t, n, "EffectTime"))};
            return true;
        }
        return false;
    }
    /* 0x4a4a6c10, behind the Moves in a frame of the fight (not in the pause of a hit). factor: of the slow motion, 1 at full speed. */
    void step(const Sf2FightSession &session, uint32_t factor) {
        const float seconds = 1.0f / (60.0f * static_cast<float>(factor ? factor : 1u));
        bool any = false;
        for (const auto &r : runs) any = any || r.on;
        if (!any) return;
        Sf2FightChildView views[SF2_FIGHT_CHILDREN];
        const uint32_t alive = has_children(session) ? sf2_fight_session_children(&session, views, SF2_FIGHT_CHILDREN) : 0u;
        for (auto &r : runs) {
            if (!r.on) continue;
            const Effect &e = effects[r.effect];
            if (e.follow && !r.free) {
                Owner o;
                bool here = false;
                if (r.owner <= 2u) here = owner(session, session.live[r.owner - 1u], o);
                for (uint32_t k = 0; k < alive && !here; ++k)
                    if (views[k].serial + 2u == r.owner) { o = of(views[k]); here = true; }
                if (!here || !place(session, o, e, r)) { r.on = false; continue; }
            }
            if (r.fresh) { r.fresh = false; continue; }     /* the first step of an action of cocos2d counts from nothing */
            const float all = e.seconds * static_cast<float>(clips[e.clip].parts.size());
            if ((r.time += seconds) < all) continue;
            if (e.looped) r.time = std::fmod(r.time, all);
            else r.on = false;
        }
    }
    uint32_t lost = 0;                                      /* effects without a place: never seen, a mistake of kRuns */

private:
    static constexpr uint32_t kSpare = 3u << 19;            /* linear memory that is left for the rest of the fight */
    struct Owner { uint32_t serial = 0, fighter = 0; float side = 1.0f; const Sf2ModelRuntime *runtime = nullptr; };
    static float side_of(const Sf2FightModel &m) { return m.animation.loop.wall.facing < 0 ? -1.0f : 1.0f; }       /* +0x54, 0x4a44efb0 */
    static Owner of(const Sf2FightChildView &v) { return {v.serial + 2u, v.fighter, side_of(*v.model), v.runtime}; }
    static bool owner(const Sf2FightSession &session, const Sf2FightModel *who, Owner &out) {
        for (uint32_t i = 0; i < 2u; ++i)
            if (who == session.live[i]) { out = {i + 1u, i, side_of(*who), &session.fighters[i].runtime}; return true; }
        Sf2FightChildView views[SF2_FIGHT_CHILDREN];
        const uint32_t alive = has_children(session) ? sf2_fight_session_children(&session, views, SF2_FIGHT_CHILDREN) : 0u;
        for (uint32_t k = 0; k < alive; ++k) if (views[k].model == who) { out = of(views[k]); return true; }
        return false;
    }
    static bool place(const Sf2FightSession &session, const Owner &o, const Effect &e, Run &r) {
        r.side = o.side;
        return find(e.whose == 'M' ? *o.runtime : session.fighters[o.fighter ^ (e.whose == 'E')].runtime, e, o.side, r.x, r.y);
    }
    Run *named(uint32_t owner, const char *name, bool behind) {
        for (auto &r : runs)
            if (r.on && r.owner == owner && effects[r.effect].behind == behind && (!*name || !std::strcmp(effects[r.effect].name, name))) return &r;
        return nullptr;
    }
    /* The numbers of the Actions of this pack: the k-th Effect of a Move in the file is the k-th in the pack, both in the order of moves.xml. */
    void tie(const Sf2FightSession &session, const Sf2Tree &t) {
        for (uint32_t k = 0; k < session.pack->move_count; ++k) {
            const auto &names = session.pack->moves[k].names;
            if (!names.count) continue;
            const auto *const m = session.pack->moves[k].update;
            unsigned of_kind[2] = {0, 0};
            for (uint32_t a = 0; a < m->action_count; ++a) {
                const uint32_t method = m->actions[a]->method;
                if (method != SF2_MOVE_ACTION_EFFECT && method != SF2_MOVE_ACTION_STOP_FOLLOW_EFFECT) continue;
                const bool stops = method == SF2_MOVE_ACTION_STOP_FOLLOW_EFFECT;
                const unsigned n = of_kind[stops]++;
                if (!stops) {
                    for (unsigned e = 0; e < effects.size(); ++e)
                        if (effects[e].on == On::Move && effects[e].number == n && same(names.items[0], effects[e].move)) actions.push_back({m->actions[a]->id, static_cast<int32_t>(e), nullptr});
                    continue;
                }
                for (uint32_t c = sf2_tree_child(&t, 0, "Leave"); c != SF2_TREE_NONE; c = sf2_tree_next(&t, c, "Leave"))
                    if (whole(t, c, "Number") == n && same(names.items[0], sf2_tree_attribute_or(&t, c, "Move", "")))
                        actions.push_back({m->actions[a]->id, -1, sf2_tree_attribute_or(&t, c, "Name", "")});
            }
        }
        for (unsigned e = 0; told && e < effects.size(); ++e) {
            unsigned n = 0;
            for (uint32_t c = effects[e].on == On::Called ? sf2_tree_child(told, 0, "Call") : SF2_TREE_NONE; c != SF2_TREE_NONE; c = sf2_tree_next(told, c, "Call"))
                if (*sf2_tree_attribute_or(told, c, "Name", "") && !std::strcmp(sf2_tree_attribute_or(told, c, "Trigger", ""), effects[e].move) && n++ == effects[e].number)
                    actions.push_back({whole(*told, c, "Id"), static_cast<int32_t>(e), nullptr});
        }
    }
    const Clip *flash() const {
        for (const Effect &e : effects) if (e.on == On::Hit) return &clips[e.clip];
        return nullptr;
    }
    /* A fighter has the Trigger this Action belongs to: its Locks are open. */
    static bool triggered(const Sf2FightSession &session, uint32_t action) {
        for (const auto &f : session.fighters)
            for (uint32_t k = 0; k < f.set.triggers.count; ++k) {
                const auto *const t = reinterpret_cast<const Sf2MoveUpdateTrigger *>(f.set.triggers.items[k]->trigger);
                for (uint32_t a = 0; a < t->action_count; ++a) if (t->actions[a]->id == action) return true;
            }
        return false;
    }
    static On when(const char *on) { return !std::strcmp(on, "Called") ? On::Called : !std::strcmp(on, "Hit") ? On::Hit : On::Move; }
    static bool has_children(const Sf2FightSession &session) { return session.fight.children != nullptr; }
    static bool same(const Sf2MoveText &text, const char *name) { return text.length == std::strlen(name) && !std::memcmp(text.data, name, text.length); }
    static bool of_missile(const Sf2FightSession &session, uint32_t k, const char *move) {
        const auto &names = session.pack->moves[k].names;
        return names.count && same(names.items[0], move) && session.pack->moves[k].update->select.play->fields->animation->data;
    }
    static bool find(const Sf2ModelRuntime &runtime, const Effect &e, float side, float &x, float &y) {
        for (uint32_t k = 0; k < runtime.node_count; ++k) {
            const char *text = nullptr;
            size_t length = 0;
            if (sf2_model_scene_text(runtime.asset, runtime.nodes[k].name, &text, &length) != SF2_SCENE_OK || length != std::strlen(e.node) || std::memcmp(text, e.node, length)) continue;
            x = runtime.nodes[k].position.x + side * e.shift_x;
            y = runtime.nodes[k].position.y - e.shift_y;
            return true;
        }
        return false;
    }
public:
    void draw(const FightScene::View &v, bool behind) const {
        for (const auto &r : runs) {
            if (!r.on || effects[r.effect].behind != behind) continue;
            const Effect &e = effects[r.effect];
            const Clip &c = clips[e.clip];
            const SparkPart &p = c.parts[std::min(static_cast<size_t>(r.time / e.seconds), c.parts.size() - 1u)];
            const float scale = e.scale * kAssetScale * v.scale;
            /* One pixel less on every side: a sheet has two between its pictures, and in its second level the GPU mixed a line of the next one in. */
            const uint16_t edge = p.width > 4u && p.height > 4u ? 1u : 0u;
            const uint16_t width = static_cast<uint16_t>(p.width - 2u * edge), height = static_cast<uint16_t>(p.height - 2u * edge);
            c.texture.draw_turned(static_cast<uint16_t>(p.x + edge), static_cast<uint16_t>(p.y + edge), width, height, p.rotated,
                                  v.model_x(r.x) + r.side * static_cast<float>(p.across) * scale, v.model_y(r.y) - static_cast<float>(p.up) * scale,
                                  r.side * width * scale, height * scale, 0.0f);
        }
    }
};
