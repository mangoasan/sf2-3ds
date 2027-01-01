#pragma once
#include <algorithm>
#include <cstdio>
#include <cstring>
#include <memory>
#include <new>
#include <vector>
#include "data_file.h"
#include "sf2/fight_pack.h"

/* The packs of Moves of the game (tools/sf2_packs.py): act 1 with its own weapons has one of its own, whole in the memory; every other fight
 * takes the one of all acts, whose animations stay in a file: a fight reads those its two fighters can play. moves/packs.sf2 says which
 * pack has which zone and which weapons of the player. */
class MovePacks {
    TreeFile tree;

    bool has(uint32_t pack, const char *tag, const char *name) const {
        for (uint32_t n = sf2_tree_child(&tree.tree, pack, tag); n != SF2_TREE_NONE; n = sf2_tree_next(&tree.tree, n, tag))
            if (!std::strcmp(sf2_tree_attribute_or(&tree.tree, n, "Name", ""), name)) return true;
        return false;
    }

public:
    /* "" or "all/": the first pack with the zone and, unless they are empty, the weapon, the thrown weapon and the magic of the player. stay: the one that is open, taken when it has both.
     * bomb: one of his things has a time bomb; only the pack of all acts lets him make it (Assets::arm_bomb). */
    const char *folder(const char *zone, const char *weapon, const char *ranged, const char *magic, const char *stay = nullptr, bool bomb = false) {
        if (!tree.tree.nodes && !tree.load("romfs:/moves/packs.sf2")) { GameFiles::forgive(); return ""; }     /* a build with act 1 alone */
        const char *first = nullptr;
        /* Nobody has them all: without the magic, then the thrown weapon, then the weapon; the fight then takes that thing off (Assets::undress). */
        for (unsigned less = 0; less < 4u && !first; ++less) {
        if (less) (less == 1u ? magic : less == 2u ? ranged : weapon) = "";
        for (uint32_t n = sf2_tree_child(&tree.tree, 0, "Pack"); n != SF2_TREE_NONE; n = sf2_tree_next(&tree.tree, n, "Pack")) {
            if (!has(n, "Zone", zone) || (*weapon && !has(n, "Weapon", weapon)) || (*ranged && !has(n, "Ranged", ranged)) || (*magic && !has(n, "Magic", magic))) continue;
            const char *name = sf2_tree_attribute_or(&tree.tree, n, "Folder", "");
            if (bomb && !*name) continue;
            if (stay && !std::strcmp(stay, name)) return name;
            if (!first) first = name;
        }
        }
        return first ? first : "";                          /* the fight itself then says what is missing */
    }
    /* zone: the part of the name of a fight before the first '|' or '_N_'; the dojo and the bag have none. */
    static void zone_of(const char *fight, char out[16]) {
        if (std::strncmp(fight, "ZONE_", 5)) { std::strcpy(out, "Punchbag"); return; }
        const size_t length = std::min<size_t>(15u, 5u + std::strspn(fight + 5, "0123456789"));
        std::memcpy(out, fight, length);
        out[length] = 0;
    }
};

/* The tables of a Tactic are made against every weapon of the player. Of some pairs the original has no file, and the opponent then finds
 * no table for a Move that another weapon has brought into this one: such numbers become 0 before the fight (tools/sf2_packs.py, pair_tables).
 * false: the file is damaged. A file without the list (those of act 1) stays as it is. */
inline bool close_gaps(std::vector<uint8_t> &tables, const char *weapon) {
    constexpr uint32_t kHeader = 128u, kMark = 0x53504147u, kName = 24u;
    const size_t size = tables.size();
    const auto word = [&](size_t at) { uint32_t v; std::memcpy(&v, tables.data() + at, sizeof(v)); return v; };
    if (size < kHeader + 8u || word(size - 8u) != kMark) return true;
    for (size_t at = word(size - 4u); at != size - 8u;) {
        if (at < kHeader || at > size - 8u || size - 8u - at < kName + 4u) return false;
        const char *name = reinterpret_cast<const char *>(tables.data() + at);
        const uint32_t count = word(at + kName);
        const size_t rows = at + kName + 4u;
        if (count > (size - 8u - rows) / 4u || name[kName - 1u]) return false;
        at = rows + count * 4u;
        if (std::strcmp(name, weapon)) continue;
        for (uint32_t i = 0; i < count; ++i) {
            const uint32_t place = word(rows + i * 4u);
            if (place < kHeader || place > size - 2u) return false;
            tables[place] = tables[place + 1u] = 0u;
        }
        const uint32_t sum = sf2_data_crc32(0u, tables.data() + kHeader, size - kHeader);
        std::memcpy(tables.data() + 12u, &sum, sizeof(sum));
        return true;
    }
    return true;
}

/* moves/<pack>/act.sfcl: the clips of the pack, read when a fight needs them. */
class ClipStore {
    struct Head { uint32_t magic, version, checksum, clips, loadouts, width; };
    struct Place { uint32_t offset, bytes; };
    std::vector<uint8_t> table;                             /* places and rows of bits */
    std::vector<std::unique_ptr<uint8_t[]>> here;
    Head head{};
    FILE *file = nullptr;

    const uint8_t *row(uint32_t loadout) const { return table.data() + head.clips * sizeof(Place) + loadout * head.width; }

public:
    uint32_t bytes = 0, held = 0;                           /* of the clips that are here */

    bool open(const char *path, const Sf2FightPack &pack, uint32_t checksum) {
        close();
        if (!(file = GameFiles::open(path))) return false;
        bool ok = std::fread(&head, sizeof(head), 1, file) == 1u && head.magic == 0x4c434653u && head.version == 1u && head.checksum == checksum &&
                  head.clips == pack.clip_count && head.loadouts == pack.loadout_count && head.width == (head.clips + 31u) / 32u * 4u;
        if (ok) {
            table.resize(head.clips * sizeof(Place) + head.loadouts * head.width);
            ok = std::fread(table.data(), 1, table.size(), file) == table.size();
        }
        if (!ok) { GameFiles::fail(path, "the file belongs to another pack"); close(); return false; }
        here.resize(head.clips);
        return true;
    }
    void close() {
        if (file) std::fclose(file);
        file = nullptr;
        std::vector<std::unique_ptr<uint8_t[]>>().swap(here);
        std::vector<uint8_t>().swap(table);
        bytes = held = 0;
    }
    /* Exactly the clips of these loadouts, numbers of the file. Those of the last opponent leave first. */
    bool choose(Sf2FightPack &pack, const uint32_t *loadouts, uint32_t count) {
        if (!file) return false;
        std::vector<uint8_t> want(head.width);
        for (uint32_t k = 0; k < count; ++k) {
            const uint32_t n = loadouts[k];
            if (n >= head.loadouts) return false;
            for (uint32_t i = 0; i < head.width; ++i) want[i] = static_cast<uint8_t>(want[i] | row(n)[i]);
        }
        const auto wanted = [&](uint32_t c) { return (want[c / 8u] >> c % 8u & 1u) != 0u; };
        for (uint32_t c = 0; c < head.clips; ++c)
            if (here[c] && !wanted(c)) { (void)sf2_fight_pack_give_clip(&pack, c, nullptr); here[c].reset(); bytes -= place(c).bytes; --held; }
        for (uint32_t done = 0, at = 0; done < head.clips; ++done) {        /* in the order of the file: its blocks are packed one by one */
            uint32_t next = UINT32_MAX, c = 0;
            for (uint32_t k = 0; k < head.clips; ++k)
                if (const uint32_t o = place(k).offset; wanted(k) && !here[k] && o >= at && o < next) { next = o; c = k; }
            if (next == UINT32_MAX) break;
            const Place p = place(c);
            here[c].reset(new (std::nothrow) uint8_t[p.bytes]);
            if (!here[c] || p.bytes != pack.clips[c].size || std::fseek(file, static_cast<long>(p.offset), SEEK_SET) || std::fread(here[c].get(), 1, p.bytes, file) != p.bytes ||
                sf2_fight_pack_give_clip(&pack, c, here[c].get()) != SF2_ANIM_OK) { here[c].reset(); return false; }
            bytes += p.bytes;
            ++held;
            at = next + 1u;
        }
        return true;
    }

private:
    Place place(uint32_t c) const { Place p; std::memcpy(&p, table.data() + c * sizeof(p), sizeof(p)); return p; }
};
