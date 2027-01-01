/* tools/verify-quests.py calls quest.c and account.c through this: one world, no structs in Python. Not linked with quest.c. */
#include "../src/quest.c"                                       /* its static functions too */

static Sf2Account account;
static Sf2Quests quests;
static Sf2Tree tree, progress, empty;
static uint32_t beyond;                                         /* more arguments or deeper calls than the port keeps */

static void count(void *c, const char *what, const char *name) { (void)c; (void)name; if (!strcmp(what, "arguments") || !strcmp(what, "depth")) ++beyond; }

int bridge_open(const void *payload, uint32_t bytes) {
    const Sf2QuestHost host = {.unknown = count};
    memset(&account, 0, sizeof(account));
    account.level = 1;
    account.seed = 1;
    beyond = 0;
    if (sf2_tree_open(&tree, payload, bytes)) return 0;
    sf2_quests_init(&quests, &account, &empty, &empty, &host);
    return sf2_quests_attach(&quests, "fixture.xml", &tree);
}
void bridge_set(const char *name, const char *value) { sf2_account_set(&account, name, value); }
const char *bridge_get(const char *name) { const char *v = sf2_account_variable(&account, name); return v ? v : ""; }
void bridge_context(const char *fight, const char *result, const char *action) {
    strcpy(quests.fight, fight); strcpy(quests.result, result); strcpy(quests.action_id, action);
}
uint32_t bridge_beyond(void) { const uint32_t n = beyond; beyond = 0; return n; }
double bridge_value(const char *text, char out[SF2_QUEST_TEXT]) {
    Sf2QuestValue v;
    sf2_quest_value(&quests, text, &v);
    memcpy(out, v.text, sizeof(v.text));
    return (v.text[0] != 0) == (v.is_text != 0) ? v.number : -12345.0;
}
int bridge_event(const char *event) { return sf2_quests_event(&quests, event); }
uint32_t bridge_queue(uint32_t *nodes) {
    for (uint32_t i = 0; i < quests.queued; ++i) nodes[i] = quests.queue[i].node;
    return quests.queued;
}
void bridge_running(uint32_t on) { quests.running = on; }
void bridge_act(uint32_t quest) { act(&quests, 0, sf2_tree_child(&tree, sf2_tree_child(&tree, quest, "Actions"), NULL)); }
void bridge_clear(const char *names) { clear(&quests, names && *names ? names : NULL); }
int bridge_fits(uint32_t which) {
    uint32_t n = sf2_tree_child(&tree, 0, "Quest");
    while (which--) n = sf2_tree_next(&tree, n, "Quest");
    return fits(&quests, &tree, n);
}
int bridge_progress(const void *payload, uint32_t bytes) { return !sf2_tree_open(&progress, payload, bytes); }
uint32_t bridge_gain(uint32_t *level, int64_t *experience, int64_t gain) {
    account.level = *level;
    account.experience = *experience;
    const uint32_t won = sf2_account_experience(&account, &progress, gain);
    *level = account.level;
    *experience = account.experience;
    return won;
}
