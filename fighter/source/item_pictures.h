#pragma once
#include <cstdio>
#include "app.h"
#include "ui.h"

/* The pictures of the things of the shop: a file for act 1 and for every later zone whose things the player may see, for each section
 * (tools/sf2_ui_assets.py, zone_items). Only the sheets of the things near the chosen one are in memory: those of the helms alone took
 * 2 MB for a zone, and with five acts an Old 3DS had 3 MB left. */
class ItemPictures {
    /* PackLabel without ZONE_: the acts, the interlude, the three parts of the last act (tools/sf2_roots.py, labels). */
    static constexpr const char *kPacks[] = {"1", "2", "3", "4", "5", "6", "IM", "7", "7_2", "7_3"};
    static constexpr unsigned kZones = sizeof(kPacks) / sizeof(kPacks[0]), kNames = 160, kShown = 2, kKept = 4;     /* rows from the chosen one: seen, and not thrown away yet */
    ui::Atlas sheets[kZones];
    char kind[8] = "";
    struct { uint32_t word; uint8_t zone; } names[kNames];
    unsigned count = 0;
    uint32_t refused = 0;                                   /* no room for these sheets: not asked for again before another one has gone */

    static uint32_t hash(const char *s) {
        uint32_t h = 2166136261u;
        while (*s) h = (h ^ static_cast<uint8_t>(*s++)) * 16777619u;
        return h;
    }
    bool load(unsigned zone) {
        char path[48];
        std::snprintf(path, sizeof(path), "romfs:/ui/shop_items_%s_%s.sf2", kPacks[zone], kind);
        if (sheets[zone].load(path)) return true;
        GameFiles::forgive();
        return false;
    }
    uint32_t zone_of(const char *name) const {              /* a bit, or nothing */
        const uint32_t h = hash(name);
        for (unsigned i = 0; i < count; ++i) if (names[i].word == h) return 1u << names[i].zone;
        return 0u;
    }

public:
    /* The section that opens now: Weapon, Armor, Helm, Ranged, Magic. Every sheet is looked into once, one after another. */
    void section(const App &app, const char *type) {
        destroy();
        std::snprintf(kind, sizeof(kind), "%s", type);
        for (unsigned zone = 0; zone < kZones; ++zone) {
            char label[16];
            std::snprintf(label, sizeof(label), "ZONE_%s", kPacks[zone]);
            if ((zone && !sf2_account_label(&app.account, label)) || !load(zone)) continue;
            for (uint32_t i = 0; i < sheets[zone].size() && count < kNames; ++i) names[count++] = {hash(sheets[zone].name(i)), static_cast<uint8_t>(zone)};
            sheets[zone].destroy();
        }
    }
    /* The rows of the list and the chosen one. Outside of the drawing of a frame. Without room the name of the thing stands for its picture. */
    template <class Row> void near(const Row *rows, unsigned rows_count, unsigned chosen) {
        uint32_t shown = 0, kept = 0;
        for (unsigned i = chosen > kKept ? chosen - kKept : 0u; i < rows_count && i <= chosen + kKept; ++i) {
            const uint32_t bit = zone_of(rows[i].image);
            kept |= bit;
            if (i + kShown >= chosen && i <= chosen + kShown) shown |= bit;
        }
        for (unsigned zone = 0; zone < kZones; ++zone) if (sheets[zone].loaded() && !(kept & 1u << zone)) { sheets[zone].destroy(); refused = 0; }
        for (unsigned zone = 0; zone < kZones; ++zone)
            if ((shown & ~refused & 1u << zone) && !sheets[zone].loaded() && !load(zone)) refused |= 1u << zone;
    }
    void destroy() { for (auto &s : sheets) s.destroy(); count = 0; refused = 0; }
    /* The sheet that has the picture, or nothing. */
    const ui::Atlas *of(const char *name) const {
        for (const auto &s : sheets) if (s.loaded() && s.find(name)) return &s;
        return nullptr;
    }
};
