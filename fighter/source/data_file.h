#pragma once
#include <3ds.h>
#include <algorithm>
#include <cstdio>
#include <cstring>
#include <new>
#include <vector>
#include "packed_file.h"
#include "sf2/data_tree.h"

/* Every file of the game is opened here. The names in the data begin with romfs:/; the same files may lie on the card
 * instead (sdmc:/3ds/sf2/data/ with a file battles.sf2 in it), as the tool of docs/ASSET_EXTRACTOR.md will put them. */
class GameFiles {
    static constexpr const char *kInside = "romfs:/", *kOutside = "sdmc:/3ds/sf2/data/";
    static inline const char *root = kInside;

public:
    /* What went wrong first, for the screen. */
    static inline char missing[136] = "";
    static inline const char *reason = "";

    static void choose_root() {
        for (const char *probe : {"sdmc:/3ds/sf2/data/game/assets.sf2", "sdmc:/3ds/sf2/data/battles.sf2"}) {
            if (FILE *f = std::fopen(probe, "rb")) {
                std::fclose(f);
                root = kOutside;
                return;
            }
        }
    }
    static bool outside() { return root == kOutside; }
    static void fail(const char *path, const char *why) {
        if (*reason) return;
        std::snprintf(missing, sizeof(missing), "%s", path);
        reason = why;
    }
    static void forgive() { reason = ""; missing[0] = 0; }
    /* The game went on without something: a line in sdmc:/3ds/sf2/log.txt, once in a run, so that it can be found and mended. */
    static inline uint32_t notes = 0;
    static void note(const char *what, const char *why) {
        static uint32_t told[16];
        char line[256];
        std::snprintf(line, sizeof(line), "%s: %s\n", what, why);
        for (char *c = line; c[0] && c[1]; ++c) if (*c == '\n') *c = ' ';
        const uint32_t sum = sf2_data_crc32(0, line, std::strlen(line));
        for (const uint32_t t : told) if (t == sum) return;
        told[notes++ % 16u] = sum;
        FILE *f = std::fopen("sdmc:/3ds/sf2/log.txt", "ab");
        if (f && std::fseek(f, 0, SEEK_END) == 0 && std::ftell(f) > 65536) { std::fclose(f); f = std::fopen("sdmc:/3ds/sf2/log.txt", "wb"); }
        if (!f) return;
        std::fputs(line, f);
        std::fclose(f);
    }
    static bool there(const char *path) {
        char full[128];
        std::snprintf(full, sizeof(full), "%s%s", root, std::strncmp(path, kInside, 7) ? path : path + 7);
        FILE *f = std::fopen(full, "rb");
        if (f) std::fclose(f);
        return f != nullptr;
    }

    static FILE *open(const char *path) {
        char full[128];
        std::snprintf(full, sizeof(full), "%s%s", root, std::strncmp(path, kInside, 7) ? path : path + 7);
        FILE *f = std::fopen(full, "rb");
        if (!f) { fail(path, "the file is missing"); return nullptr; }
        /* "SF2L" and a name: a file that is the same as another one lies there once (tools/sf2_packed_files.py); one step only. */
        if (char mark[4]; std::fread(mark, 1, 4, f) == 4u && !std::memcmp(mark, "SF2L", 4)) {
            char other[96] = "";
            const size_t n = std::fread(other, 1, sizeof(other) - 1u, f);
            std::fclose(f);
            other[n] = 0;
            std::snprintf(full, sizeof(full), "%s%s", root, other);
            if (!n || !(f = std::fopen(full, "rb"))) { fail(path, "the file it names is missing"); return nullptr; }
        } else std::rewind(f);
        f = PackedFile::open(f);
        if (!f) fail(path, "the file is damaged");
        return f;
    }

    /* A whole file. size: what the other data say about it, or 0. */
    static bool read(const char *path, size_t size, std::vector<uint8_t> &out) {
        FILE *f = open(path);
        if (!f) return false;
        std::fseek(f, 0, SEEK_END);
        const long found = std::ftell(f);
        std::rewind(f);
        bool ok = found > 0 && (!size || static_cast<size_t>(found) == size);
        if (ok) {
            out.resize(static_cast<size_t>(found));
            ok = std::fread(out.data(), 1, out.size(), f) == out.size();
        }
        std::fclose(f);
        if (!ok) fail(path, "the file has another size");
        return ok;
    }

    static const char *words(Sf2DataResult r) {
        switch (r) {
        case SF2_DATA_FOREIGN: return "this is not a file of the game";
        case SF2_DATA_TYPE: return "this file is for something else";
        case SF2_DATA_VERSION: return "the file is for another version";
        case SF2_DATA_SIZE: return "the file is not complete";
        default: return "the file is damaged";
        }
    }
};

/* A small file with the header SF2D, checked. */
class DataFile {
    std::vector<uint8_t> bytes;

public:
    const uint8_t *payload = nullptr;
    uint32_t size = 0;

    bool load(const char *path, const char type[4], uint32_t version) {
        unload();
        if (!GameFiles::read(path, 0, bytes)) return false;
        const auto r = sf2_data_check(bytes.data(), bytes.size(), type, version, &payload, &size);
        if (r != SF2_DATA_OK) GameFiles::fail(path, GameFiles::words(r));
        return r == SF2_DATA_OK;
    }
    void unload() { std::vector<uint8_t>().swap(bytes); payload = nullptr; size = 0; }
    uint8_t *writable() { return bytes.data() + (payload - bytes.data()); }
    bool loaded() const { return payload != nullptr; }
};

/* Tables of the program in a file (tools/sf2_struct_files.py): the pointers in it are offsets until the file is here. */
template <typename T> class TableFile {
    DataFile file;
    T *root = nullptr;

public:
    bool load(const char *path, const char type[4], uint32_t version) {
        root = nullptr;
        if (!file.load(path, type, version)) return false;
        uint32_t head[4];
        bool ok = file.size >= sizeof(head);
        if (ok) {
            std::memcpy(head, file.payload, sizeof(head));
            const uint64_t list = (sizeof(head) + uint64_t(head[1]) * 4u + 7u) & ~uint64_t(7u);
            ok = list + head[0] == file.size && uint64_t(head[2]) + sizeof(T) <= head[0];
            uint8_t *picture = file.writable() + list;
            const auto *places = reinterpret_cast<const uint32_t *>(file.payload + sizeof(head));
            for (uint32_t i = 0; ok && i < head[1]; ++i) {
                uint32_t *at = reinterpret_cast<uint32_t *>(picture + places[i]);
                ok = places[i] % 4u == 0u && places[i] + 4u <= head[0] && *at < head[0];
                if (ok) *at += reinterpret_cast<uintptr_t>(picture);
            }
            if (ok) root = reinterpret_cast<T *>(picture + head[2]);
        }
        if (!ok) GameFiles::fail(path, "the tables are damaged");
        return ok;
    }
    void unload() { file.unload(); root = nullptr; }
    const T *get() const { return root; }
    const T &operator*() const { return *root; }
    const T *operator->() const { return root; }
};

class TreeFile {
    DataFile file;

public:
    Sf2Tree tree{};
    bool load(const char *path) {
        if (!file.load(path, "TREE", SF2_TREE_VERSION)) return false;
        const auto r = sf2_tree_open(&tree, file.payload, file.size);
        if (r != SF2_DATA_OK) GameFiles::fail(path, GameFiles::words(r));
        return r == SF2_DATA_OK;
    }
    void unload() { file.unload(); tree = Sf2Tree{}; }
};
