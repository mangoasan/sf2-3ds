#pragma once
#include <cstdint>
#include "sf2/fight_names.h"
#include "sf2/fight_results.h"
#include "sf2/fight_session.h"
#include "sf2/fight_style.h"
#include "sf2/fight_timer.h"
#include "sf2/scene_effects.h"

/* Pure type definitions for the external versioned table file romfs:/game/assets.sf2 (SF2D, type "ASST", version 1).
 * Contains ZERO game data: all texture coordinates, CRCs, sound tables, fight/style/spark metrics and default test-fight
 * metadata are loaded at runtime via TableFile<AssetTables> from romfs:/ or sdmc:/3ds/sf2/data/. */

struct HudTextureSpec { const char *file; uint16_t width, height; uint32_t bytes, crc; };
struct HudPart { uint16_t x, y, width, height, left, top, source_width, source_height; };
struct BarFrame { const char *name; uint16_t x, y, width, height; };
struct HudFrame { const char *name; uint16_t x, y, width, height; int16_t advance, xoffset, yoffset; };
struct SparkPart { uint16_t x, y, width, height, rotated; int16_t across, up; };
struct SparkClip { HudTextureSpec texture; uint32_t first, frames; };
struct SparkAction { uint32_t id, clip; };
struct SoundSpec { const char *name; uint32_t offset, samples, crc; };
struct FighterSpec { const char *name, *file; uint32_t crc, bytes; };
struct MovePackSpec { const char *file; uint32_t bytes; };
struct FightReward { int64_t money; float prize_base; };

struct SceneLayer { float factor; uint32_t scales, models, first, count, emitter, emitters; };
struct ScenePicture { int32_t texture; uint32_t part; float x, y, scale_x, scale_y; uint8_t red, green, blue; int8_t mover; };
struct SceneMover { struct { uint32_t first, count, at; float time; } tracks[4]; float speed[2], base[2]; Sf2SceneBounds bounds[2]; uint32_t strip, strips; };
struct SceneStrip { uint16_t y, height, left, right; };
struct SceneEmitter { float x, y; union { uint32_t words[75]; float floats[75]; }; };

struct AssetTables {
    /* Health bars */
    HudTextureSpec bar_texture;
    const BarFrame *bar_frames; uint32_t bar_frame_count;

    /* Round / Fight / Perfect / Great / Time's Up labels */
    HudTextureSpec hud_texture;
    const HudFrame *hud_frames; uint32_t hud_frame_count;

    /* HUD panel textures and font metrics */
    HudTextureSpec timer_texture, marks_texture, hits_texture, digits_texture, results_texture;
    const HudPart *marks_parts; uint32_t marks_part_count;
    const HudPart *hits_parts; uint32_t hits_part_count;
    const HudPart *results_parts; uint32_t results_part_count;
    const Sf2FontGlyph *timer_glyphs; uint32_t timer_glyph_count; int32_t timer_line_height;
    const Sf2FontGlyph *number_glyphs; uint32_t number_glyph_count; int32_t number_line_height;
    Sf2FightNameFont name_font;
    Sf2FightPrizeFactors prize_factors; float prize_share;

    /* Style bar and move style weights */
    HudTextureSpec style_texture;
    const HudPart *style_parts; uint32_t style_part_count;
    Sf2FightStyleRules style_rules;
    float style_prizes[SF2_STYLE_LEVELS];
    const float *move_style; uint32_t move_style_count;

    /* Hit sparks and drops */
    const SparkPart *spark_parts; uint32_t spark_part_count;
    const SparkClip *spark_clips; uint32_t spark_clip_count;
    HudTextureSpec drop_texture; float drop_scale;
    const SparkAction *spark_actions; uint32_t spark_action_count;

    /* Off-screen fighter pointer arrow */
    HudTextureSpec arrow_texture;
    HudPart arrow_part;
    int32_t arrow_flashing;

    /* Sound effects bank */
    const char *sound_file;
    uint32_t sound_bytes, sound_crc, sound_rate;
    const SoundSpec *sounds; uint32_t sound_count;
    uint32_t start_sound;

    /* Default test-fight / pack settings */
    FighterSpec fighters[2];
    MovePackSpec move_pack, turns, hits;
    Sf2FightAiRules ai_rules;
    uint8_t loadout_player, loadout_opponent, loadout_taught, pad0;
};

inline constexpr uint32_t kAssetTablesVersion = 1u;
inline const AssetTables *g_assets = nullptr;

static_assert(sizeof(HudTextureSpec) == 16 && sizeof(HudPart) == 16 && sizeof(BarFrame) == 12 && sizeof(HudFrame) == 20 &&
              sizeof(SparkPart) == 14 && sizeof(SparkClip) == 24 && sizeof(SparkAction) == 8 && sizeof(SoundSpec) == 16 &&
              sizeof(FighterSpec) == 16 && sizeof(MovePackSpec) == 8 && sizeof(Sf2FontGlyph) == 20 &&
              sizeof(Sf2FightNameFont) == 16 && sizeof(Sf2FightPrizeFactors) == 20 && sizeof(Sf2FightStyleRules) == 36 &&
              sizeof(Sf2FightAiRules) == 24 && sizeof(AssetTables) == 500, "external AssetTables ARM32 layout");
