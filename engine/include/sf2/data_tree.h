#ifndef SF2_DATA_TREE_H
#define SF2_DATA_TREE_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Files of the port made from the data of the original game by tools/sf2_data_files.py.
 * Every file starts with this header; the payload follows it. Little-endian. */
#define SF2_DATA_HEADER 32u
typedef struct {
    char magic[4];                      /* SF2D */
    char type[4];                       /* TREE, ATLS, FONT, BTTL ... */
    uint32_t version, bytes;            /* of the payload */
    uint32_t crc32;                     /* of the payload */
    uint32_t reserved[3];               /* 0 */
} Sf2DataHeader;

typedef enum {
    SF2_DATA_OK = 0, SF2_DATA_ARGUMENT, SF2_DATA_FOREIGN, SF2_DATA_TYPE, SF2_DATA_VERSION, SF2_DATA_SIZE, SF2_DATA_DAMAGED
} Sf2DataResult;

uint32_t sf2_data_crc32(uint32_t crc, const void *data, size_t size);       /* start with 0 */
/* Header and checksum. payload points into data. */
Sf2DataResult sf2_data_check(const void *data, size_t size, const char type[4], uint32_t version,
                             const uint8_t **payload, uint32_t *bytes);

/* A read-only tree of elements with attributes and text: what an XML table of the game says, in the same
 * order, without parsing on the console. Nodes are in preorder, so the first child of n is n + 1 if n + 1 < end(n)
 * and the next one is end() of it. Node 0 is the root. Strings are UTF-8 with a zero at the end. */
#define SF2_TREE_VERSION 1u
#define SF2_TREE_NONE 0xffffffffu
typedef struct { uint32_t tag, text, attribute, end, parent; } Sf2TreeNode;     /* offsets in the strings; first attribute */
typedef struct { uint32_t name, value; } Sf2TreeAttribute;
typedef struct {
    const Sf2TreeNode *nodes;           /* count + 1: the last one closes the attributes */
    const Sf2TreeAttribute *attributes;
    const char *strings;
    uint32_t count, attribute_count, string_bytes;
} Sf2Tree;

/* payload: of a file of type TREE, aligned to 4, kept by the caller. Checks every offset. */
Sf2DataResult sf2_tree_open(Sf2Tree *tree, const void *payload, uint32_t bytes);
uint32_t sf2_tree_child(const Sf2Tree *tree, uint32_t node, const char *tag);     /* first child; tag NULL: any */
uint32_t sf2_tree_next(const Sf2Tree *tree, uint32_t node, const char *tag);      /* next sibling */
uint32_t sf2_tree_parent(const Sf2Tree *tree, uint32_t node);
const char *sf2_tree_tag(const Sf2Tree *tree, uint32_t node);
const char *sf2_tree_text(const Sf2Tree *tree, uint32_t node);
const char *sf2_tree_attribute(const Sf2Tree *tree, uint32_t node, const char *name);      /* NULL: there is none */
const char *sf2_tree_attribute_or(const Sf2Tree *tree, uint32_t node, const char *name, const char *otherwise);
int32_t sf2_tree_integer(const Sf2Tree *tree, uint32_t node, const char *name, int32_t otherwise);
/* A rule of stages.xml in this mode (eclipse 1: the mode of the eclipse is on): 0x4a4bdd30, 0x4a4bddb4, 0x4a29d62c read its Eclipse as
 * 2 without the word (always), 1 for "0" (only without the eclipse), 0 for "1" (only in it). */
static inline int sf2_tree_rule_in_mode(const Sf2Tree *tree, uint32_t node, uint32_t eclipse)
{
    const int32_t mode = sf2_tree_integer(tree, node, "Eclipse", -1);
    return mode < 0 || (mode != 0) == (eclipse != 0u);
}
int64_t sf2_tree_long(const Sf2Tree *tree, uint32_t node, const char *name, int64_t otherwise);        /* prices: long has 32 bits on the console */
/* First child with this tag whose attribute name is value. */
uint32_t sf2_tree_find(const Sf2Tree *tree, uint32_t node, const char *tag, const char *name, const char *value);

/* WORD: the words of one language. payload: count, bytes of the strings, count pairs (key, word) in the order of strcmp, strings. */
#define SF2_WORDS_VERSION 1u
typedef struct { const uint32_t *pairs; const char *strings; uint32_t count; } Sf2Words;
Sf2DataResult sf2_words_open(Sf2Words *words, const void *payload, uint32_t bytes);
const char *sf2_words_find(const Sf2Words *words, const char *key);         /* NULL: there is no such word */

#ifdef __cplusplus
}
#endif
#endif
