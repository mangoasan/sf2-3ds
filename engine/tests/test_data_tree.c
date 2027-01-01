/* argv[1]: a TREE file; prints it as text that tools/verify-data-files.py compares with the XML. Damaged copies must be refused. */
#include "sf2/data_tree.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void show(const Sf2Tree *t, uint32_t n) {
    printf("(%s", sf2_tree_tag(t, n));
    for (uint32_t a = t->nodes[n].attribute; a < t->nodes[n + 1u].attribute; ++a) {
        const char *name = t->strings + t->attributes[a].name;
        printf("|%s=%s", name, sf2_tree_attribute(t, n, name));
    }
    printf("|:%s", sf2_tree_text(t, n));
    for (uint32_t c = sf2_tree_child(t, n, NULL); c != SF2_TREE_NONE; c = sf2_tree_next(t, c, NULL)) {
        if (sf2_tree_parent(t, c) != n) exit(3);
        show(t, c);
    }
    printf(")\n");
}

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    FILE *f = fopen(argv[1], "rb");
    if (!f) return 2;
    fseek(f, 0, SEEK_END);
    const size_t size = (size_t)ftell(f);
    rewind(f);
    uint8_t *data = malloc(size);
    if (!data || fread(data, 1, size, f) != size) return 2;
    fclose(f);
    const uint8_t *payload;
    uint32_t bytes;
    Sf2Tree t;
    if (sf2_data_check(data, size, "TREE", SF2_TREE_VERSION, &payload, &bytes) || sf2_tree_open(&t, payload, bytes)) return 1;
    show(&t, 0);
    if (sf2_data_check(data, size, "ATLS", SF2_TREE_VERSION, &payload, &bytes) != SF2_DATA_TYPE ||
        sf2_data_check(data, size, "TREE", SF2_TREE_VERSION + 1u, &payload, &bytes) != SF2_DATA_VERSION ||
        sf2_data_check(data, size - 1u, "TREE", SF2_TREE_VERSION, &payload, &bytes) != SF2_DATA_SIZE ||
        sf2_data_check(data, 5u, "TREE", SF2_TREE_VERSION, &payload, &bytes) != SF2_DATA_SIZE) return 4;
    data[size / 2u] ^= 1u;
    if (sf2_data_check(data, size, "TREE", SF2_TREE_VERSION, &payload, &bytes) != SF2_DATA_DAMAGED) return 5;
    data[size / 2u] ^= 1u;
    /* a wrong tree with a right checksum: every word of it spoiled in turn may be refused or read, never run out of the file */
    uint32_t refused = 0, words = bytes / 4u, step = words / 4096u + 1u;
    uint32_t *w = (uint32_t *)(void *)(data + SF2_DATA_HEADER);
    for (uint32_t i = 0; i < words; i += step) {
        const uint32_t old = w[i];
        w[i] = old + 0x40000u;
        Sf2Tree bad;
        if (sf2_tree_open(&bad, data + SF2_DATA_HEADER, bytes)) ++refused;
        else for (uint32_t n = 0; n < bad.count; ++n) if (sf2_tree_child(&bad, n, "x") == n || strlen(sf2_tree_tag(&bad, n)) > bytes) return 6;
        w[i] = old;
    }
    if (!refused) return 7;
    free(data);
    return 0;
}
