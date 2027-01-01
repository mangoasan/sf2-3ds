/* The difficulty rating on prepared files, for the host and for an ARM11 ELF: tools/verify-difficulty.py compares every word with the original.
 *
 *   test_difficulty RATINGS ITEMS PROGRESS JOBS RESULTS      the payloads of three TREE files, DifficultyJob and DifficultyResult one after another
 *   test_difficulty RATINGS ITEMS PROGRESS                   a file that may be damaged: every fight is read, nothing may go wrong
 */
#include "../src/difficulty.c"

typedef struct {
    uint32_t level, variant, reader;
    int32_t resistance;
    char fight[SF2_NAME], worn[SF2_SLOTS][SF2_NAME];
    uint32_t upgrade[SF2_SLOTS];
    char drawn[SF2_SLOTS][SF2_NAME];
    uint32_t eclipse;
} DifficultyJob;
typedef struct {
    uint32_t rating, side[2], word, variants;                   /* words of floats; side: 0 when the original does not count it */
    int32_t numbers[SF2_RATING_NUMBERS];
} DifficultyResult;

static Sf2Account account;
static Sf2Difficulty difficulty;
static Sf2Tree trees[3];

uint32_t difficulty_files(const void *ratings, uint32_t ratings_bytes, const void *items, uint32_t items_bytes, const void *progress, uint32_t progress_bytes);
void difficulty_job(const DifficultyJob *job, DifficultyResult *out);
void difficulty_maths(uint32_t what, const uint32_t *in, uint32_t *out, uint32_t count);

uint32_t difficulty_files(const void *ratings, uint32_t ratings_bytes, const void *items, uint32_t items_bytes, const void *progress, uint32_t progress_bytes)
{
    return sf2_tree_open(&trees[0], ratings, ratings_bytes) == SF2_DATA_OK && sf2_tree_open(&trees[1], items, items_bytes) == SF2_DATA_OK &&
           sf2_tree_open(&trees[2], progress, progress_bytes) == SF2_DATA_OK && sf2_difficulty_open(&difficulty, &trees[0], &trees[1], &trees[2]);
}

void difficulty_job(const DifficultyJob *job, DifficultyResult *out)
{
    account.level = job->level;
    account.item_count = SF2_SLOTS;
    for (uint32_t i = 0; i < SF2_SLOTS; ++i) {
        memcpy(account.worn[i], job->worn[i], SF2_NAME);
        memcpy(account.items[i].name, job->worn[i], SF2_NAME);
        account.items[i].count = 1;
        account.items[i].upgrade = job->upgrade[i];
    }
    difficulty.resistance = job->resistance;
    account.variable_count = 0;
    if (job->eclipse) sf2_account_set(&account, "PortEclipseMode", "On");
    const float rating = sf2_difficulty_read(&difficulty, &account, job->fight, (const char (*)[SF2_NAME])job->drawn, job->variant, (Sf2DifficultyReader)job->reader);
    const Sf2RatingFight *f = &difficulty.fight;
    memset(out, 0, sizeof(*out));
    out->rating = bits(rating);
    out->word = sf2_rating_word(&difficulty.settings, rating);
    out->variants = sf2_difficulty_variants(&difficulty, job->fight);
    if (!f->enemies) return;
    for (uint32_t enemy = 0; enemy < 2u; ++enemy) {
        const float given = f->rule_rating[enemy] == 0.0f ? f->own_rating[enemy] : f->rule_rating[enemy];
        if (given < 0.0f) out->side[enemy] = bits(sf2_rating_side(&difficulty.settings, f, enemy));
    }
    memcpy(out->numbers, f->player.numbers, sizeof(out->numbers));
}

/* 0: 1.4 ^ y, 1: ln(x), 2: 2 ^ x through doubles. */
void difficulty_maths(uint32_t what, const uint32_t *in, uint32_t *out, uint32_t count)
{
    for (uint32_t i = 0; i < count; ++i) {
        const float x = number(in[i]);
        out[i] = bits(what == 0u ? power(1.4f, x) : what == 1u ? logarithm(x) : power_of_two(x));
    }
}

_Static_assert(sizeof(DifficultyJob) == 772, "a job of the verifier");
_Static_assert(sizeof(DifficultyResult) == 48, "a result of the verifier");

#ifndef __arm__
#include <stdio.h>

static void *load(const char *path, uint32_t *bytes)
{
    FILE *f = fopen(path, "rb");
    if (!f) exit(1);
    fseek(f, 0, SEEK_END);
    const size_t n = (size_t)ftell(f);
    rewind(f);
    void *data = malloc(n ? n : 1u);
    if (!data || fread(data, 1, n, f) != n || fclose(f)) exit(1);
    *bytes = (uint32_t)n;
    return data;
}

int main(int argc, char **argv)
{
    if (argc != 4 && argc != 6) return 1;
    void *data[4] = {NULL, NULL, NULL, NULL};
    uint32_t bytes[4] = {0, 0, 0, 0};
    for (int i = 1; i < 5 && i < argc; ++i) data[i - 1] = load(argv[i], &bytes[i - 1]);
    const uint32_t open = difficulty_files(data[0], bytes[0], data[1], bytes[1], data[2], bytes[2]);
    DifficultyResult result;
    if (argc == 4) {
        uint32_t read = 0;
        const uint32_t fights = open ? sf2_tree_child(&trees[0], 0, "Fights") : SF2_TREE_NONE;
        for (uint32_t f = fights == SF2_TREE_NONE ? fights : sf2_tree_child(&trees[0], fights, NULL); f != SF2_TREE_NONE; f = sf2_tree_next(&trees[0], f, NULL))
            for (uint32_t reader = 0; reader < 2u; ++reader, ++read) {
                DifficultyJob job = {.level = 7u, .variant = read, .reader = reader, .worn = {"Skeleton", "ARMOR_QUILTED", "Head", "WEAPON_NINJA_SWORD", "NoRanged", "NoMagic"}};
                snprintf(job.fight, sizeof(job.fight), "%s", sf2_tree_attribute_or(&trees[0], f, "Name", ""));
                difficulty_job(&job, &result);
            }
        printf("%u %u\n", (unsigned)open, (unsigned)read);
    } else {
        if (!open) return 2;
        FILE *out = fopen(argv[5], "wb");
        if (!out) return 1;
        for (uint32_t at = 0; at + sizeof(DifficultyJob) <= bytes[3]; at += (uint32_t)sizeof(DifficultyJob)) {
            difficulty_job((const DifficultyJob *)(const void *)((const char *)data[3] + at), &result);
            if (fwrite(&result, sizeof(result), 1, out) != 1) return 1;
        }
        if (fclose(out)) return 1;
    }
    for (int i = 0; i < 4; ++i) free(data[i]);
    return 0;
}
#endif
