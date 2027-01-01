#pragma once
#include <cctype>
#include "data_file.h"
#include "sf2/model_join.h"

inline void model_path(const char *name, char (&path)[96]) {
    std::snprintf(path, sizeof(path), "romfs:/model/%s.sf2", name);
    for (char *c = path; *c; ++c) *c = static_cast<char>(std::tolower(static_cast<unsigned char>(*c)));
}
/* A fighter from the models of what it wears: model/<name>.sf2 of the skeleton, the weapon, the armour and the helm, in this order. */
inline bool join_models(const char *const names[4], std::vector<uint8_t> &out) {
    DataFile files[4];
    Sf2ModelPart parts[4];
    uint32_t count = 0;
    for (unsigned i = 0; i < 4; ++i) {
        if (!names[i] || !*names[i]) continue;
        char path[96];
        model_path(names[i], path);
        if (!files[count].load(path, "PART", SF2_PART_VERSION)) return false;
        if (sf2_model_part_open(&parts[count], files[count].payload, files[count].size) != SF2_DATA_OK) { GameFiles::fail(path, "the model is damaged"); return false; }
        ++count;
    }
    size_t bytes = 0, scratch = 0, size = 0;
    sf2_model_join_size(parts, count, &bytes, &scratch);
    out.resize(bytes);
    std::vector<uint32_t> work(scratch);
    if (!count || sf2_model_join(parts, count, out.data(), out.size(), work.data(), work.size(), &size) != SF2_DATA_OK) {
        GameFiles::fail(names[1] ? names[1] : "model", "the parts of the fighter do not fit");
        return false;
    }
    out.resize(size);
    return true;
}
