#include "sf2/scene.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void put32(uint8_t *p, uint32_t value)
{
    for (unsigned i = 0; i < 4; ++i) p[i] = (uint8_t)(value >> (8 * i));
}

int main(int argc, char **argv)
{
    assert(argc == 2);
    FILE *file = fopen(argv[1], "rb");
    assert(file && fseek(file, 0, SEEK_END) == 0);
    long length = ftell(file);
    assert(length > 80 && fseek(file, 0, SEEK_SET) == 0);
    uint8_t *buffer = malloc((size_t)length + 1), *copy = malloc((size_t)length);
    assert(buffer && copy && fread(buffer + 1, 1, (size_t)length, file) == (size_t)length);
    assert(fclose(file) == 0);
    Sf2Scene scene;
    assert(sf2_scene_open(&scene, buffer + 1, (size_t)length) == SF2_SCENE_OK);
    assert(scene.node_count == 67 && scene.edge_count == 193);
    Sf2SceneNode *nodes = malloc((size_t)scene.node_count * sizeof(*nodes));
    Sf2SceneEdge *edges = malloc((size_t)scene.edge_count * sizeof(*edges));
    assert(nodes && edges);
    memset(nodes, 0xa5, (size_t)scene.node_count * sizeof(*nodes));
    assert(sf2_scene_build(&scene, nodes, 0, edges, scene.edge_count) == SF2_SCENE_CAPACITY);
    assert(((uint8_t *)nodes)[0] == 0xa5);
    assert(sf2_scene_build(&scene, nodes, scene.node_count, edges, scene.edge_count) == SF2_SCENE_OK);
    const char *text;
    size_t text_length;
    assert(sf2_scene_text(&scene, nodes[0].name, &text, &text_length) == SF2_SCENE_OK);
    assert(text_length == 4 && memcmp(text, "NTop", 4) == 0);
    assert(nodes[54].source_kind == SF2_CENTER_OF_MASS);
    assert(nodes[55].source_kind == SF2_MACRO_NODE && nodes[55].flags[0] == 0);
    assert(sf2_scene_defined_flags(&nodes[55]) == 0x8ff);
    assert(sf2_scene_defined_flags(&nodes[0]) == 0xfff);
    uint32_t pair_count = 0;
    assert(sf2_scene_mirror_pairs(&scene, NULL, 0, &pair_count) == SF2_SCENE_CAPACITY);
    assert(pair_count > 0);
    assert(nodes[55].position.x > 0 && nodes[55].position.y < 0);
    Sf2SceneLink link;
    assert(sf2_scene_link(&scene, scene.link_count, &link) == SF2_SCENE_RANGE);
    for (size_t i = 0; i < (size_t)length; ++i)
        assert(sf2_scene_open(&scene, buffer + 1, i) == SF2_SCENE_FORMAT);
    memcpy(copy, buffer + 1, (size_t)length);
    put32(copy + 8, UINT32_MAX);
    assert(sf2_scene_open(&scene, copy, (size_t)length) == SF2_SCENE_FORMAT);
    memcpy(copy, buffer + 1, (size_t)length);
    put32(copy + 80, UINT32_MAX);
    assert(sf2_scene_open(&scene, copy, (size_t)length) == SF2_SCENE_FORMAT);
    memcpy(copy, buffer + 1, (size_t)length);
    put32(copy + 80 + 67 * 64 + 8, 67);
    assert(sf2_scene_open(&scene, copy, (size_t)length) == SF2_SCENE_FORMAT);
    assert(sf2_scene_open(&scene, NULL, 0) == SF2_SCENE_ARGUMENT && !scene.data);
    uint32_t random = 1938;
    for (unsigned i = 0; i < 10000; ++i) {
        memcpy(copy, buffer + 1, (size_t)length);
        random = random * 1664525u + 1013904223u;
        size_t offset = random % ((size_t)length - 4);
        put32(copy + offset, random);
        (void)sf2_scene_open(&scene, copy, (size_t)length);
    }
    free(nodes); free(edges); free(buffer); free(copy);
    puts("scene: source graph, capacities, truncations and malformed data passed");
    return 0;
}
