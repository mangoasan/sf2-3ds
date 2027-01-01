#pragma once
#include "asset_tables.h"
#include "fight_scene.h"
#include "sf2/fight_sparks.h"

/* The flash and the drops of a hit over the fighters. The state is sf2_fight_spark_* and sf2_fight_drops_*
 * (4a4aa12c, 4a4aa2e8); the pictures are the original atlases. A flash covers about 130 x 35 pixels. */
class HitSparks {
    static constexpr unsigned kMaxClips = 8;
    HudTexture clips[kMaxClips], drop;
    unsigned clip_count = 0;

public:
    /* The flashes are drawn at 0.47 of their size or smaller: without the first level they take 1.5 MB. */
    bool load() {
        if (!g_assets || g_assets->spark_clip_count > kMaxClips) return false;
        clip_count = g_assets->spark_clip_count;
        for (unsigned i = 0; i < clip_count; ++i)
            if (!clips[i].load(g_assets->spark_clips[i].texture, true, 1, false)) return false;
        return drop.load(g_assets->drop_texture);
    }
    void destroy() { for (unsigned i = 0; i < clip_count; ++i) clips[i].destroy(); clip_count = 0; drop.destroy(); }

    /* The clip of a HitEffect Action, or -1. The numbers of the Actions belong to a pack: those of the act are in moves/shown.sf2. */
    static int clip_of(const SparkAction *rows, unsigned count, uint32_t action) {
        for (unsigned i = 0; i < count; ++i) if (rows[i].id == action) return static_cast<int>(rows[i].clip);
        return -1;
    }
    /* The clip with the picture romfs:/fight/spark_<name>.rgba8, or -1. */
    static int clip_named(const char *name) {
        if (!g_assets) return -1;
        char file[64];
        std::snprintf(file, sizeof(file), "romfs:/fight/spark_%s.rgba8", name);
        for (unsigned i = 0; i < g_assets->spark_clip_count; ++i)
            if (!std::strcmp(g_assets->spark_clips[i].texture.file, file)) return static_cast<int>(i);
        return -1;
    }

    /* 4a4aa2e8 adds the drops after the fighters, on their layer. */
    void draw_drops(const Sf2FightDrops &drops, const FightScene::View &v) const {
        if (!drops.count || !g_assets) return;
        C2D_ImageTint tint;
        C2D_PlainImageTint(&tint, v.spec->colour, 1.0f);
        for (uint32_t i = 0; i < drops.count; ++i) {
            const Sf2FightDrop &d = drops.drops[i];
            const float size = 13.0f * g_assets->drop_scale * v.scale, angle = -d.angle * (float(M_PI) / 180.0f);
            drop.draw_turned(1, 1, 13, 13, false, v.model_x(d.x), v.model_y(d.y), size, -size, angle == angle ? angle : 0.0f, &tint);
        }
    }

    /* The flash stands on the last layer of the original (4a4a9bd0), over the whole location. */
    void draw_flash(const Sf2FightSpark &s, const FightScene::View &v) const {
        if (!g_assets || !s.visible || !s.frame || s.angle != s.angle || s.clip >= clip_count) return;       /* the clip of a Trigger: MoveEffects::draw_flash */
        const SparkPart &p = g_assets->spark_parts[g_assets->spark_clips[s.clip].first + s.frame - 1u];
        float at[2];
        sf2_fight_spark_place(&s, p.across, p.up, at);
        const float scale = s.scale * v.scale;
        clips[s.clip].draw_turned(p.x, p.y, p.width, p.height, p.rotated, v.model_x(at[0]), v.model_y(at[1]), p.width * scale, -p.height * scale,
                                  -s.angle * (float(M_PI) / 180.0f));
    }
};
