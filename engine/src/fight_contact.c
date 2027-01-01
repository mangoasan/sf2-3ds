#include "sf2/fight_contact.h"

#include <math.h>

/* SF2 1.9.38 0x4a48aa64, 0x4a21c038, 0x4a21c0dc, 0x4a21be4c and the loops of
 * 0x4a48a188. Freestanding, no allocation. ARM condition codes after VCMPE:
 * blt is !(a >= b), ble is !(a > b), bhi is !(a <= b), bpl is !(a < b). */

static Sf2Vec3 between(Sf2Vec3 a, Sf2Vec3 b, float t)       /* 0x4a21cc0c */
{
    Sf2Vec3 r;
    r.x = a.x + (b.x - a.x) * t;
    r.y = a.y + (b.y - a.y) * t;
    r.z = a.z + (b.z - a.z) * t;
    return r;
}

void sf2_hit_capsule(const Sf2SceneEdge *edge, const Sf2SceneNode *nodes, Sf2HitCapsule *out)
{
    Sf2HitCapsule c;
    const Sf2Vec3 a = nodes[edge->end1].position, b = nodes[edge->end2].position;
    c.first = between(a, b, edge->margin1);
    c.last = between(a, b, 1.0f - edge->margin2);
    c.radius = edge->radius;
    /* 0x4a21c038 */
    float dy = c.last.y - c.first.y, dx = c.last.x - c.first.x;
    float square = dy * dy;
    square = square + dx * dx;
    float length = sqrtf(square);
    c.line[0] = (c.first.y - c.last.y) / length;
    c.line[1] = (c.last.x - c.first.x) / length;
    float at = c.line[1] * c.first.y;
    at = at + c.line[0] * c.first.x;
    c.line[2] = -at;
    *out = c;
}

static float distance_to(const float line[3], Sf2Vec3 p)
{
    float d = p.y * line[1];
    d = d + p.x * line[0];
    return d + line[2];
}

static float magnitude(float d) { return d > 0.0f ? d : -d; }

/* 0x4a21be4c: the thin segments target (a, b) and attacking (c, d). */
static uint32_t segments_cross(Sf2Vec3 a, Sf2Vec3 b, Sf2Vec3 c, Sf2Vec3 d, Sf2Vec3 *point)
{
    if (a.x == b.x && a.y == b.y) return 0u;
    if (c.x == d.x && c.y == d.y) return 0u;
    const float abx = b.x - a.x, aby = b.y - a.y, cdx = d.x - c.x, cdy = d.y - c.y;
    const float acx = a.x - c.x, acy = a.y - c.y;
    const float p0 = cdx * aby, p1 = cdy * abx;
    float across = p1 - p0;
    const float q0 = cdy * acx, q1 = cdx * acy;
    const float t_top = q1 - q0;
    const float r0 = aby * acx, r1 = abx * acy;
    const float u_top = r1 - r0;
    if (across == 0.0f) {
        if (!(u_top == 0.0f || t_top == 0.0f)) return 0u;
        const float ax_max = a.x < b.x ? b.x : a.x, ax_min = a.x < b.x ? a.x : b.x;
        const float cx_max = c.x < d.x ? d.x : c.x, cx_min = c.x < d.x ? c.x : d.x;
        if (ax_min > cx_max || ax_max < cx_min) return 0u;
        const float ay_max = b.y > a.y ? b.y : a.y, ay_min = b.y > a.y ? a.y : b.y;
        const float cy_max = c.y < d.y ? d.y : c.y, cy_min = c.y < d.y ? c.y : d.y;
        if (ay_min > cy_max || ay_max < cy_min) return 0u;
        across = 1.0f;
    }
    const float t = t_top / across;
    if (!(t >= 0.0f) || !(t <= 1.0f)) return 0u;
    const float u = u_top / across;
    if (!(u >= 0.0f) || !(u <= 1.0f)) return 0u;
    point->x = a.x + abx * t;
    point->y = a.y + (b.y - a.y) * t;
    return 1u;
}

static uint32_t within(float v, float one, float two)
{
    return (v >= one && v <= two) || (v >= two && v <= one);
}

static uint32_t near_to(Sf2Vec3 p, Sf2Vec3 q, float square)
{
    const float dy = p.y - q.y, dx = p.x - q.x;
    float d = dy * dy;
    d = d + dx * dx;
    return d <= square;
}

/* An end p at distance d from the line of the other axis (a, b): its foot on
 * that axis, or an end of it within the radii. */
static uint32_t end_touches(Sf2Vec3 p, float d, const float line[3], Sf2Vec3 a, Sf2Vec3 b, float radii,
                            Sf2Vec3 *nearest)
{
    if (!(radii >= magnitude(d))) return 0u;
    nearest->x = p.x - d * line[0];
    nearest->y = p.y - d * line[1];
    if (within(nearest->x, a.x, b.x) && within(nearest->y, a.y, b.y)) return 1u;
    const float square = radii * radii;
    return near_to(p, a, square) || near_to(p, b, square);
}

static void set_xy(Sf2Vec3 *out, Sf2Vec3 p)
{
    out->x = p.x;
    out->y = p.y;
}

uint32_t sf2_hit_capsules_touch(const Sf2HitCapsule *one, const Sf2HitCapsule *two, Sf2Vec3 *point, Sf2Vec3 *nearest)
{
    const Sf2Vec3 a = one->first, b = one->last, c = two->first, d = two->last;
    const float radii = one->radius + two->radius;
    if (radii == 0.0f) {
        if (!segments_cross(c, d, a, b, point)) return 0u;
        set_xy(nearest, *point);
        return 1u;
    }
    const float da = distance_to(two->line, a), db = distance_to(two->line, b);
    const float ab = da * db;
    if (ab >= 0.0f && magnitude(da) > radii && magnitude(db) > radii) return 0u;
    const float dc = distance_to(one->line, c), dd = distance_to(one->line, d);
    const float cd = dc * dd;
    if (cd >= 0.0f && magnitude(dc) > radii && magnitude(dd) > radii) return 0u;
    if (cd < 0.0f && ab < 0.0f) {                           /* 4a21c3b4: the axes cross */
        const float t = dc / (dc - dd);
        point->x = t * (d.x - c.x) + c.x;
        point->y = t * (d.y - c.y) + c.y;
        set_xy(nearest, *point);
        return 1u;
    }
    if (end_touches(a, da, two->line, c, d, radii, nearest)) {
        set_xy(point, a);
        return 1u;
    }
    if (end_touches(b, db, two->line, c, d, radii, nearest)) {
        set_xy(point, b);
        return 1u;
    }
    if (end_touches(c, dc, one->line, a, b, radii, nearest)) {  /* 4a21c47c: the target's own end twice */
        set_xy(point, c);
        set_xy(nearest, c);
        return 1u;
    }
    if (end_touches(d, dd, one->line, a, b, radii, nearest)) {
        set_xy(point, d);
        set_xy(nearest, d);
        return 1u;
    }
    return 0u;
}

uint32_t sf2_hit_search(const Sf2ModelRuntime *attacker, const uint32_t *edges, uint32_t edge_count,
    const Sf2ModelRuntime *target, Sf2HitContact *contact)
{
    if (!attacker || !target || !contact || (!edges && edge_count)) return 0u;
    for (uint32_t i = 0u; i < edge_count; ++i) {
        if (edges[i] >= attacker->edge_count) return 0u;
        Sf2HitCapsule own, theirs;
        sf2_hit_capsule(&attacker->edges[edges[i]], attacker->nodes, &own);
        Sf2Vec3 point = {0.0f, 0.0f, 0.0f}, nearest = {0.0f, 0.0f, 0.0f};
        for (uint32_t k = 0u; k < target->edge_count; ++k) {
            if (!target->edges[k].collisible) continue;
            sf2_hit_capsule(&target->edges[k], target->nodes, &theirs);
            if (!sf2_hit_capsules_touch(&own, &theirs, &point, &nearest)) continue;
            *contact = (Sf2HitContact){k + 1u, edges[i] + 1u, point, nearest};
            return 1u;
        }
    }
    return 0u;
}

_Static_assert(sizeof(Sf2HitCapsule) == 40, "HitCapsule layout");
_Static_assert(sizeof(Sf2HitContact) == 32, "HitContact layout");
