/* test_model_join OUT PART...: the parts (files with the header SF2D) as one SFM1 file. Exit 2: a part is refused, 3: the join is. */
#include <stdio.h>
#include <stdlib.h>
#include "sf2/model_join.h"
#include "sf2/model_scene.h"

int main(int argc, char **argv)
{
    Sf2ModelPart parts[8];
    if (argc < 3 || argc > 10) return 1;
    void *files[8] = {0};
    int result = 0;
    const uint32_t count = (uint32_t)argc - 2u;
    for (uint32_t i = 0; i < count && !result; ++i) {
        FILE *f = fopen(argv[i + 2u], "rb");
        if (!f) return 1;
        fseek(f, 0, SEEK_END);
        const size_t n = (size_t)ftell(f);
        rewind(f);
        files[i] = malloc(n ? n : 1u);
        if (fread(files[i], 1, n, f) != n) return 1;
        fclose(f);
        const uint8_t *payload;
        uint32_t bytes;
        if (sf2_data_check(files[i], n, "PART", SF2_PART_VERSION, &payload, &bytes) != SF2_DATA_OK || sf2_model_part_open(parts + i, payload, bytes) != SF2_DATA_OK) result = 2;
    }
    if (!result) {
        size_t bytes, scratch, size = 0, again = 0;
        sf2_model_join_size(parts, count, &bytes, &scratch);
        uint8_t *out = malloc(bytes);
        uint32_t *s = malloc(scratch * 4u);
        if (sf2_model_join(parts, count, out, bytes - 1u, s, scratch, &again) != SF2_DATA_SIZE || sf2_model_join(parts, count, out, bytes, s, scratch - 1u, &again) != SF2_DATA_SIZE) return 1;
        Sf2ModelScene scene;
        if (sf2_model_join(parts, count, out, bytes, s, scratch, &size) != SF2_DATA_OK) result = 3;
        else if (sf2_model_scene_open(&scene, out, size) != SF2_SCENE_OK) result = 4;
        else {
            FILE *f = fopen(argv[1], "wb");
            if (!f || fwrite(out, 1, size, f) != size || fclose(f)) return 1;
        }
        free(out);
        free(s);
    }
    for (uint32_t i = 0; i < count; ++i) free(files[i]);
    return result;
}
