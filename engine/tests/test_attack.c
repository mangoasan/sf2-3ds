#include "sf2/attack.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static unsigned char *read_file(const char *path, size_t *size)
{
    FILE *file=fopen(path,"rb"); assert(file && fseek(file,0,SEEK_END)==0);
    long bytes=ftell(file); assert(bytes>0 && fseek(file,0,SEEK_SET)==0);
    *size=(size_t)bytes; unsigned char *data=malloc(*size); assert(data);
    assert(fread(data,1,*size,file)==*size && fclose(file)==0); return data;
}
static void exercise(const unsigned char *data, size_t size)
{
    Sf2Attacks view;
    if (sf2_attacks_open(&view,data,size)!=SF2_ANIM_OK) { assert(!view.data); return; }
    for (uint32_t i=0;i<view.attack_count;++i) {
        Sf2Attack a; uint32_t selected;
        assert(sf2_attack_at(&view,i,&a)==SF2_ANIM_OK);
        assert(sf2_attack_select_hit(&view,&a,INT32_MIN,&selected)<=SF2_ANIM_END);
        assert(sf2_attack_select_hit(&view,&a,INT32_MAX,&selected)<=SF2_ANIM_END);
        const char *text; size_t length;
        assert(sf2_attack_text(&view,a.owner_move,&text,&length)==SF2_ANIM_OK);
    }
}
int main(int argc,char **argv)
{
    assert(argc==3);
    size_t size,scene_size;unsigned char *data=read_file(argv[1],&size),*raw_scene=read_file(argv[2],&scene_size);
    Sf2Attacks view;assert(sf2_attacks_open(&view,data,size)==SF2_ANIM_OK && view.attack_count==529);
    for (size_t i=0;i<size;++i) assert(sf2_attacks_open(&view,data,i)!=SF2_ANIM_OK && !view.data);
    assert(sf2_attacks_open(&view,data,size)==SF2_ANIM_OK);
    Sf2Attack attack;assert(sf2_attack_at(&view,27,&attack)==SF2_ANIM_OK);
    assert(sf2_attack_at(&view,529,&attack)==SF2_ANIM_RANGE);
    assert(sf2_attack_at(&view,0,NULL)==SF2_ANIM_ARGUMENT);
    Sf2Scene scene;assert(sf2_scene_open(&scene,raw_scene,scene_size)==SF2_SCENE_OK);
    Sf2SceneNode *nodes=calloc(scene.node_count,sizeof(*nodes));Sf2SceneEdge *edges=calloc(scene.edge_count,sizeof(*edges));
    assert(nodes && edges && sf2_scene_build(&scene,nodes,scene.node_count,edges,scene.edge_count)==SF2_SCENE_OK);
    uint32_t output[64];for (size_t i=0;i<64;++i)output[i]=0xdeadbeefu;
    size_t count=1;
    assert(sf2_attack_append_edges(&view,&attack,&scene,edges,scene.edge_count,0,output,2,&count)==SF2_ANIM_RANGE);
    assert(count==1 && output[1]==0xdeadbeefu);
    assert(sf2_attack_append_edges(&view,&attack,&scene,edges,scene.edge_count,0,output,64,&count)==SF2_ANIM_OK);
    assert(count==4 && output[0]==0xdeadbeefu);
    unsigned char *mutated=malloc(size);assert(mutated);unsigned state=0x53464131u;
    for (unsigned trial=0;trial<20000;++trial) {
        memcpy(mutated,data,size);
        for (unsigned change=0;change<4;++change) {
            state=state*1664525u+1013904223u;size_t pos=state%size;
            state=state*1664525u+1013904223u;mutated[pos]^=(unsigned char)(state>>24);
        }
        exercise(mutated,size);
    }
    free(mutated);free(edges);free(nodes);free(raw_scene);free(data);
    puts("Attack: all truncations, capacities and 20000 malformed cases passed");
    return 0;
}
