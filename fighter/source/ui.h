#pragma once
#include <citro2d.h>
#include <algorithm>
#include <cmath>
#include "data_file.h"

/* The set every menu is drawn with. Places are those of the original: units of a screen 768 high, 1280 wide here, Y up,
 * the zero in the left lower corner; a picture stands by the centre of its canvas. Files: tools/sf2_ui_assets.py. */
namespace ui {
/* The program goes: closed from HOME, aptMainLoop() is false after APT has taken the GPU, and no vertical blank comes any more. On that
 * way nothing waits for one (it would hang the console for ever). */
inline bool leaving = false;
inline void frame_sync() { if (!leaving) C3D_FrameSync(); }
constexpr float kUnit = 240.0f / 768.0f, kWidth = 1280.0f, kHeight = 768.0f;
/* Colours of the texts, 0xAABBGGRR. */
constexpr u32 kDark = 0xff1b252fu, kBrown = 0xff243e67u, kSand = 0xff75b2d2u, kBeige = 0xffb3dffeu, kWhite = 0xffffffffu, kBlack = 0xff000000u;

/* Everything of one frame is drawn through this: the shift of the eye and the place of the window on the screen. */
struct View {
    float x = 0.0f, y = 240.0f;         /* pixels of the point 0, 0 */
    float unit = kUnit;
    float px(float at) const { return x + at * unit; }
    float py(float at) const { return y - at * unit; }
    View moved(float dx, float dy) const { return {px(dx), py(dy), unit}; }
};

/* What a picture is made of, as one number. While counting, the drawing functions below only add what they would draw: a picture that did
 * not change is not drawn again (main.cpp), and a part of a screen that did not change is taken from a texture (Still). covered: how much of
 * the screen was drawn, in screens; it is what the GPU pays for. */
struct Look {
    static inline bool counting = false;
    static inline uint32_t sum = 0, serial = 0;             /* serial: of everything that was loaded */
    static inline float covered = 0.0f;
    static void word(uint32_t w) { sum = (sum ^ w) * 0x01000193u; sum ^= sum >> 15; }
    static void add(float f) { uint32_t w; std::memcpy(&w, &f, 4u); word(w); }
    static void add(const char *s, const char *end) {
        uint32_t w = 0;
        for (; s < end; ++s) if (w = w << 8 | static_cast<uint8_t>(*s); w >> 24) { word(w); w = 0; }
        word(w);
    }
    template <typename... T> static void all(T... v) { (add(static_cast<float>(v)), ...); }
    template <typename Draw> static uint32_t of(const Draw &draw) {
        const uint32_t kept = sum;
        const bool was = counting;
        counting = true;
        sum = 0x811c9dc5u;
        draw();
        const uint32_t out = sum;
        counting = was;
        sum = kept;
        return out;
    }
};

/* Where the menus are drawn now: 400 columns for an eye, or 800 (then x is still 0..400). */
struct Screen {
    static inline C3D_RenderTarget *target = nullptr;
    static inline bool wide = false, inner = false;         /* inner: into the texture of a Still */
    static inline unsigned eye = 0;
    static inline float eye_x = 0.0f;                       /* of the texture */
    static void begin(C3D_RenderTarget *to, bool is_wide, unsigned which) {
        target = to;
        wide = is_wide;
        eye = which;
        inner = false;
        resume();
    }
    static void resume() {
        inner = false;
        C2D_SceneBegin(target);
        C3D_DepthTest(false, GPU_ALWAYS, GPU_WRITE_COLOR);  /* no target here has a depth buffer */
        C2D_ViewReset();                                    /* citro2d spreads its 400 units over the 800 columns */
    }
    /* Only the pixels of this rectangle (of 400 x 240) are drawn until the next cut or whole(). */
    struct Area { float x0, y0, x1, y1; };
    static constexpr Area kAll{0.0f, 0.0f, 400.0f, 240.0f};
    static inline Area area = kAll;
    static void cut(const Area &to) {
        if (Look::counting) { Look::all(to.x0, to.y0, to.x1, to.y1); return; }
        area = to;
        C2D_Flush();
        const float x0 = to.x0, y0 = to.y0, x1 = std::max(to.x0, to.x1), y1 = std::max(to.y0, to.y1);
        const auto whole_pixel = [](float v, float most) { return static_cast<u32>(std::clamp(std::round(v), 0.0f, most)); };
        const float k = wide ? 2.0f : 1.0f;
        if (inner) C3D_SetScissor(GPU_SCISSOR_NORMAL, whole_pixel(eye_x + x0 * k, 1024.0f), whole_pixel(256.0f - y1, 256.0f), whole_pixel(eye_x + x1 * k, 1024.0f), whole_pixel(256.0f - y0, 256.0f));
        else C3D_SetScissor(GPU_SCISSOR_NORMAL, whole_pixel(240.0f - y1, 240.0f), whole_pixel((400.0f - x1) * k, 400.0f * k), whole_pixel(240.0f - y0, 240.0f), whole_pixel((400.0f - x0) * k, 400.0f * k));
    }
    static void whole() {
        if (Look::counting) return;
        area = kAll;
        C2D_Flush();
        C3D_SetScissor(GPU_SCISSOR_DISABLE, 0, 0, 0, 0);
    }
};
/* A window of the screen by its edges, in units of the original: what hangs out of a roll is cut off. */
class Clip {
    const Screen::Area before = Screen::area;

public:
    Clip(const View &v, float left, float bottom, float right, float top) {
        Screen::cut({std::max(before.x0, v.px(left)), std::max(before.y0, v.py(top)), std::min(before.x1, v.px(right)), std::min(before.y1, v.py(bottom))});
    }
    ~Clip() {
        if (before.x0 <= 0.0f && before.y0 <= 0.0f && before.x1 >= 400.0f && before.y1 >= 240.0f) Screen::whole();
        else Screen::cut(before);
    }
    Clip(const Clip &) = delete;
    Clip &operator=(const Clip &) = delete;
};

/* The picture of a screen of the menus in a texture, in VRAM: what stands still is painted once and then costs one copy. Parts are painted
 * one over another and each only when it has changed; a later part must cover its own rectangle wholly. Both eyes have their own half. */
class Still {
    static constexpr unsigned kParts = 4;
    C3D_Tex texture{};
    C3D_RenderTarget *target = nullptr;
    uint32_t looks[2][kParts]{};
    bool was_wide = false;

public:
    static inline uint32_t painted = 0;
    bool make() {
        drop();
        if (!C3D_TexInitVRAM(&texture, 1024, 256, GPU_RGBA8)) return false;
        C3D_TexSetFilter(&texture, GPU_NEAREST, GPU_NEAREST);
        C3D_TexSetWrap(&texture, GPU_CLAMP_TO_EDGE, GPU_CLAMP_TO_EDGE);
        target = C3D_RenderTargetCreateFromTex(&texture, GPU_TEXFACE_2D, 0, C3D_DEPTHTYPE(-1));
        if (!target) C3D_TexDelete(&texture);
        std::memset(looks, 0, sizeof(looks));
        return target != nullptr;
    }
    void drop() {
        if (!target) return;
        C3D_RenderTargetDelete(target);
        C3D_TexDelete(&texture);
        target = nullptr;
    }
    /* paint draws this part; x0..y1: its rectangle, pixels of 400 x 240. key: another number when paint would draw something else. */
    template <typename Paint> void part(unsigned number, float x0, float y0, float x1, float y1, uint32_t key, const Paint &paint) {
        if (Look::counting) { Look::word(key); return; }
        if (!target) { Screen::cut({x0, y0, x1, y1}); paint(); Screen::whole(); return; }
        uint32_t *const mine = looks[Screen::eye];
        if (was_wide != Screen::wide) { was_wide = Screen::wide; std::memset(looks, 0, sizeof(looks)); }
        const uint32_t look = key | 1u;
        if (mine[number] == look) return;
        mine[number] = look;
        for (unsigned i = number + 1u; i < kParts; ++i) mine[i] = 0;        /* what lies over it is painted again */
        ++painted;
        C2D_SceneBegin(target);
        C3D_DepthTest(false, GPU_ALWAYS, GPU_WRITE_COLOR);
        Screen::inner = true;
        Screen::eye_x = Screen::eye ? 512.0f : 0.0f;
        C2D_ViewReset();
        C2D_ViewTranslate(Screen::eye_x, 0.0f);
        if (Screen::wide) C2D_ViewScale(2.0f, 1.0f);
        Screen::cut({x0, y0, x1, y1});
        paint();
        Screen::whole();
        Screen::resume();
    }
    /* The whole texture onto the screen. */
    void show() const {
        if (Look::counting || !target) return;
        C2D_Flush();
        C3D_AlphaBlend(GPU_BLEND_ADD, GPU_BLEND_ADD, GPU_ONE, GPU_ZERO, GPU_ONE, GPU_ZERO);
        const float from = Screen::eye ? 512.0f : 0.0f;
        const u16 columns = Screen::wide ? 800u : 400u;
        const Tex3DS_SubTexture sub = {columns, 240u, from / 1024.0f, 1.0f, (from + columns) / 1024.0f, 16.0f / 256.0f};
        C2D_DrawImageAt({const_cast<C3D_Tex *>(&texture), &sub}, 0.0f, 0.0f, 0.0f, nullptr, 400.0f / columns, 1.0f);
        C2D_Flush();
        C3D_AlphaBlend(GPU_BLEND_ADD, GPU_BLEND_ADD, GPU_SRC_ALPHA, GPU_ONE_MINUS_SRC_ALPHA, GPU_SRC_ALPHA, GPU_ONE_MINUS_SRC_ALPHA);
        Look::covered += 1.0f;
    }
};

/* The only place where a menu gets its depth. eye: the shift of this eye in pixels, below zero for the left one, 0 with 3D off. depth: 1 is
 * as far behind the screen as the last layer of a fight (FightScene::view), 0 is the screen, below zero is before it. */
/* Depth in the 3D picture: whole pixels, so letters stay sharp. What lies in front of the screen (depth below 0: windows, buttons, labels)
 * stays on its plane: text with a parallax of 4 pixels between the eyes doubles on the barrier of the console (user, 20 December), the
 * same picture in both eyes does not. Only what lies behind (the backgrounds, the land of the map) goes into the depth. */
inline View deep(const View &v, float eye, float depth) { return {v.x + std::round(eye * std::max(depth, 0.0f)), v.y, v.unit}; }
/* A picture of the whole screen that lies deeper is a little larger, or its edge would be seen. */
inline float cover(float eye) { return eye != 0.0f ? 1.025f : 1.0f; }

inline u32 faded(u32 colour, float alpha) {
    return (colour & 0xffffffu) | static_cast<u32>(static_cast<float>(colour >> 24) * std::clamp(alpha, 0.0f, 1.0f)) << 24;
}

/* A rectangle in pixels; below: the colour of its lower edge. */
inline void rectangle(float x, float y, float w, float h, u32 colour, u32 below) {
    if (Look::counting) { Look::all(x, y, w, h); Look::word(colour); Look::word(below); return; }
    Look::covered += w * h / 96000.0f;
    C2D_DrawRectangle(x, y, 0.0f, w, h, colour, colour, below, below);
}
/* A rectangle by its centre. */
inline void box(const View &v, float x, float y, float w, float h, u32 colour) { rectangle(v.px(x - w * 0.5f), v.py(y + h * 0.5f), w * v.unit, h * v.unit, colour, colour); }
inline void disc(const View &v, float x, float y, float radius, u32 colour) {
    if (Look::counting) { Look::all(v.px(x), v.py(y), radius); Look::word(colour); return; }
    Look::covered += 3.1416f * radius * radius * v.unit * v.unit / 96000.0f;
    C2D_DrawCircleSolid(v.px(x), v.py(y), 0.0f, radius * v.unit, colour);
}
/* A hollow ring by its centre: non-overlapping triangles so alpha stays uniform and the button background shows through. */
inline void ring(const View &v, float x, float y, float radius, float thickness, u32 colour) {
    if (Look::counting) { Look::all(v.px(x), v.py(y), radius, thickness); Look::word(colour); return; }
    constexpr unsigned kSteps = 24;
    const float cx = v.px(x), cy = v.py(y), ro = radius * v.unit, ri = std::max(0.0f, ro - std::max(1.0f, thickness * v.unit));
    Look::covered += 3.1416f * (ro * ro - ri * ri) / 96000.0f;
    float c0 = 1.0f, s0 = 0.0f;
    for (unsigned i = 1u; i <= kSteps; ++i) {
        const float a = static_cast<float>(i) * (6.2831853f / static_cast<float>(kSteps));
        const float c1 = std::cos(a), s1 = std::sin(a);
        C2D_DrawTriangle(cx + c0 * ro, cy + s0 * ro, colour, cx + c1 * ro, cy + s1 * ro, colour, cx + c0 * ri, cy + s0 * ri, colour, 0.0f);
        C2D_DrawTriangle(cx + c1 * ro, cy + s1 * ro, colour, cx + c1 * ri, cy + s1 * ri, colour, cx + c0 * ri, cy + s0 * ri, colour, 0.0f);
        c0 = c1; s0 = s1;
    }
}
inline void shade(u32 colour) { rectangle(0.0f, 0.0f, 400.0f, 240.0f, colour, colour); }

struct SheetSpec { uint16_t width, height; uint32_t format, offset, bytes; };

/* Textures of a file, straight into linear memory or VRAM. */
class Sheets {
public:
    static constexpr unsigned kMost = 8;
    C3D_Tex textures[kMost]{};
    unsigned count = 0;

    unsigned low = 0;                                       /* halvings of the height of the textures; the tables keep the whole one */
    float height(unsigned i) const { return static_cast<float>(static_cast<unsigned>(textures[i].height) << low); }

    static constexpr unsigned kTable = 64 * 1024;

    /* Two rows become one, in place: the mean of the colours by their opacity. For a picture that is drawn at less than half of its height. */
    static void halve(C3D_Tex &t) {
        static constexpr auto place = [](unsigned x, unsigned y) { return (x & 1u) | (y & 1u) << 1 | (x & 2u) << 1 | (y & 2u) << 2 | (x & 4u) << 2 | (y & 4u) << 3; };
        auto *const pixels = static_cast<uint32_t *>(t.data);
        const unsigned across = t.width / 8u, down = t.height / 16u;
        for (unsigned row = 0; row < down; ++row)
            for (unsigned column = 0; column < across; ++column) {
                uint32_t from[128];
                std::memcpy(from, pixels + (2u * row * across + column) * 64u, 256u);
                std::memcpy(from + 64, pixels + ((2u * row + 1u) * across + column) * 64u, 256u);
                uint32_t *const to = pixels + (row * across + column) * 64u;
                for (unsigned y = 0; y < 8u; ++y)
                    for (unsigned x = 0; x < 8u; ++x) {
                        const uint32_t *const tile = from + (y & 4u ? 64u : 0u), a = tile[place(x, 2u * y & 7u)], b = tile[place(x, (2u * y & 7u) + 1u)];
                        const uint32_t p = a & 255u, q = b & 255u, sum = p + q;
                        uint32_t out = (sum + 1u) >> 1;
                        for (unsigned shift = 8u; sum && shift < 32u; shift += 8u) out |= ((a >> shift & 255u) * p + (b >> shift & 255u) * q + sum / 2u) / sum << shift;
                        to[place(x, y)] = out;
                    }
            }
        t.height = static_cast<u16>(t.height / 2u);
        t.size /= 2u;
    }

    /* The file is checked as it is read: header, tables (kept in table), pixels. tables: bytes of the tables, found from the head. */
    template <typename Head> bool load(const char *path, const char type[4], uint32_t version, std::vector<uint8_t> &table, const Head &tables, bool vram, bool half = false) {
        destroy();
        low = half ? 1u : 0u;
        FILE *f = GameFiles::open(path);
        if (!f) return false;
        Sf2DataHeader h;
        const char *why = "the file is not complete";
        bool ok = std::fread(&h, 1, sizeof(h), f) == sizeof(h);
        if (ok && (std::memcmp(h.magic, "SF2D", 4) || std::memcmp(h.type, type, 4) || h.version != version)) {
            ok = false;
            why = "the file is for another version";
        }
        uint32_t crc = 0;
        table.resize(32);
        ok = ok && h.bytes >= 32u && std::fread(table.data(), 1, 32u, f) == 32u;
        const SheetSpec *specs = nullptr;
        uint32_t pixels = 0;
        if (ok) {
            uint32_t number = 0, at = 0, bytes = 0;
            ok = tables(table.data(), &number, &at, &bytes) && number && number <= kMost && bytes >= 32u && bytes <= 4u * kTable && bytes <= h.bytes;
            if (ok) {
                table.resize(bytes);
                ok = std::fread(table.data() + 32u, 1, bytes - 32u, f) == bytes - 32u;
                crc = sf2_data_crc32(0, table.data(), bytes);
                specs = reinterpret_cast<const SheetSpec *>(table.data() + at);
                pixels = bytes;
            }
            for (uint32_t i = 0; ok && i < number; ++i) {
                const SheetSpec &s = specs[i];
                ok = s.offset >= pixels && s.offset - pixels <= 64u && s.offset + uint64_t(s.bytes) <= h.bytes && s.width <= 1024 && s.height <= 1024;
                uint8_t gap[64];
                if (ok && s.offset > pixels) {
                    ok = std::fread(gap, 1, s.offset - pixels, f) == s.offset - pixels;
                    crc = sf2_data_crc32(crc, gap, s.offset - pixels);
                }
                if (!ok) break;
                C3D_Tex &t = textures[i];
                if (!C3D_TexInit(&t, s.width, s.height, static_cast<GPU_TEXCOLOR>(s.format)) || t.size != s.bytes) {
                    why = "there is no memory for it";
                    ok = false;
                    if (t.data) ++count;
                    break;
                }
                ++count;
                ok = std::fread(t.data, 1, s.bytes, f) == s.bytes;
                crc = sf2_data_crc32(crc, t.data, s.bytes);
                if (half && t.fmt == GPU_RGBA8 && t.height >= 16u) halve(t);
                else if (half) { ok = false; why = "its height cannot be halved"; }
                C3D_TexFlush(&t);
                C3D_TexSetFilter(&t, GPU_LINEAR, GPU_LINEAR);
                C3D_TexSetWrap(&t, GPU_CLAMP_TO_EDGE, GPU_CLAMP_TO_EDGE);
                pixels = s.offset + s.bytes;
                C3D_Tex quick{};
                if (ok && vram && C3D_TexInitVRAM(&quick, t.width, t.height, static_cast<GPU_TEXCOLOR>(s.format))) {
                    C3D_SyncTextureCopy(static_cast<u32 *>(t.data), 0, static_cast<u32 *>(quick.data), 0, t.size, 8);
                    C3D_TexDelete(&t);
                    t = quick;
                    C3D_TexSetFilter(&t, GPU_LINEAR, GPU_LINEAR);
                    C3D_TexSetWrap(&t, GPU_CLAMP_TO_EDGE, GPU_CLAMP_TO_EDGE);
                }
            }
        }
        std::fclose(f);
        if (ok && (pixels != h.bytes || crc != h.crc32)) {
            ok = false;
            why = "the file is damaged";
        }
        if (!ok) {
            GameFiles::fail(path, why);
            destroy();
        }
        return ok;
    }
    void destroy() {
        for (unsigned i = 0; i < count; ++i) C3D_TexDelete(&textures[i]);
        count = 0;
    }
};

struct Picture {
    uint32_t name;
    uint16_t sheet, x, y, width, height, zero;          /* texels */
    float left, top, w, h;                              /* where they are in the canvas, units */
    float canvas_w, canvas_h;
};
static_assert(sizeof(Picture) == 40, "picture of an atlas");

/* Pictures of one screen. */
class Atlas {
    Sheets sheets;
    std::vector<uint8_t> table;
    const Picture *pictures = nullptr;
    const char *strings = nullptr;
    uint32_t count = 0, serial = 0;

public:
    /* half: for pictures that are drawn at less than half of their height (Sheets::halve). */
    bool load(const char *path, bool vram = false, bool half = false) {
        destroy();
        serial = ++Look::serial;
        const auto tables = [](const uint8_t *head, uint32_t *number, uint32_t *at, uint32_t *bytes) {
            uint32_t h[4];
            std::memcpy(h, head, sizeof(h));
            *number = h[0];
            *at = 16u;
            if (h[0] > 64u || h[1] > 4096u || h[2] > 65536u || !h[2]) return false;
            *bytes = 16u + h[0] * 16u + h[1] * 40u + h[2];
            return true;
        };
        if (!sheets.load(path, "ATLS", 1u, table, tables, vram, half)) return false;
        uint32_t h[4];
        std::memcpy(h, table.data(), sizeof(h));
        pictures = reinterpret_cast<const Picture *>(table.data() + 16u + h[0] * 16u);
        strings = reinterpret_cast<const char *>(pictures + h[1]);
        count = h[1];
        for (uint32_t i = 0; i < count; ++i)
            if (pictures[i].name >= h[2] || pictures[i].sheet >= h[0] || strings[h[2] - 1u]) {
                GameFiles::fail(path, "the file is damaged");
                destroy();
                return false;
            }
        return true;
    }
    void destroy() {
        sheets.destroy();
        std::vector<uint8_t>().swap(table);
        pictures = nullptr;
        count = 0;
    }
    bool loaded() const { return pictures != nullptr; }
    uint32_t size() const { return count; }
    const char *name(uint32_t i) const { return strings + pictures[i].name; }
    C3D_Tex *texture(const Picture *p) const { return const_cast<C3D_Tex *>(&sheets.textures[p->sheet]); }
    const Picture *find(const char *name) const {
        uint32_t low = 0, high = count;
        while (low < high) {
            const uint32_t middle = (low + high) / 2u;
            const int order = std::strcmp(strings + pictures[middle].name, name);
            if (!order) return &pictures[middle];
            if (order < 0) low = middle + 1u;
            else high = middle;
        }
        return nullptr;
    }

    /* The part of the canvas between the shares from and to of its width. angle: clockwise, only for whole pictures. colour: 0, or an opaque
     * colour the texels are multiplied with (setColor of cocos2d). */
    void draw(const View &v, const Picture *p, float x, float y, float sx = 1.0f, float sy = 1.0f, float alpha = 1.0f, float angle = 0.0f,
              float from = 0.0f, float to = 1.0f, u32 colour = 0u) const {
        if (!p || alpha <= 0.0f) return;
        if (Look::counting) {
            Look::word(serial << 16 ^ static_cast<uint32_t>(p - pictures));
            Look::all(v.px(x), v.py(y), v.unit, sx, sy, alpha, angle, from, to);
            if (colour) Look::word(colour);
            return;
        }
        const C3D_Tex &t = sheets.textures[p->sheet];
        float left = p->left, right = p->left + p->w, u0 = p->x, u1 = p->x + p->width;
        const float first = from * p->canvas_w, last = to * p->canvas_w, texels = float(p->width) / p->w;
        if (first > left) { u0 += (first - left) * texels; left = first; }
        if (last < right) { u1 -= (right - last) * texels; right = last; }
        if (right <= left) return;
        const Tex3DS_SubTexture sub = {p->width, p->height, u0 / float(t.width), 1.0f - float(p->y) / sheets.height(p->sheet),
                                       u1 / float(t.width), 1.0f - float(p->y + p->height) / sheets.height(p->sheet)};
        const C2D_Image image = {const_cast<C3D_Tex *>(&t), &sub};
        const float w = (right - left) * std::fabs(sx) * v.unit, h = p->h * sy * v.unit;
        Look::covered += w * h / 96000.0f;
        const float dx = (left + (right - left) * 0.5f - p->canvas_w * 0.5f) * sx, dy = (p->canvas_h * 0.5f - p->top - p->h * 0.5f) * sy;
        C2D_DrawParams params{};
        const float c = std::cos(angle), s = std::sin(angle);
        params.pos = {v.px(x + dx * c + dy * s), v.py(y + dy * c - dx * s), sx < 0.0f ? -w : w, h};
        /* A picture in its own size has two texels for a point both ways (tools/sf2_ui_assets.py): its corner goes to the nearest half of a
         * point, or every texel would be smeared over two columns of the 800. One that is turned or grows moves smoothly as before. */
        if (angle == 0.0f && std::fabs(sx) == 1.0f && sy == 1.0f && std::fabs(v.unit - kUnit) < 0.0001f) {
            params.pos.x = std::round((params.pos.x - w * 0.5f) * 2.0f) * 0.5f + w * 0.5f;
            params.pos.y = std::round((params.pos.y - h * 0.5f) * 2.0f) * 0.5f + h * 0.5f;
        }
        params.center = {w * 0.5f, h * 0.5f};
        params.angle = angle;
        C2D_ImageTint tint;
        if (colour) {
            C2D_PlainImageTint(&tint, colour, 1.0f);
            C2D_SetTintMode(C2D_TintMult);
            C2D_DrawImage(image, &params, &tint);
            C2D_SetTintMode(C2D_TintSolid);
            return;
        }
        C2D_AlphaImageTint(&tint, alpha);
        C2D_DrawImage(image, &params, alpha < 1.0f ? &tint : nullptr);
    }
    void draw(const View &v, const char *name, float x, float y, float scale = 1.0f, float alpha = 1.0f) const { draw(v, find(name), x, y, scale, scale, alpha); }
    /* A picture that fills w x h units around x, y. */
    void fill(const View &v, const char *name, float x, float y, float w, float h, float alpha = 1.0f) const {
        if (const Picture *p = find(name)) draw(v, p, x, y, w / p->canvas_w, h / p->canvas_h, alpha);
    }
};

/* The paper of the windows, the rolls and the shop: one texture of 2 MB for all who hold it. The shop, the menu roll and a window over them had
 * a copy each, and an Old 3DS had no room for the window of a purchase behind four acts. */
class Paper {
    static inline Atlas sheet;
    static inline unsigned users = 0;
    bool mine = false;

public:
    Paper() = default;
    Paper(const Paper &) = delete;
    Paper &operator=(const Paper &) = delete;
    bool load() {
        if (mine) return true;
        if (!sheet.loaded() && !sheet.load("romfs:/ui/paper.sf2", true)) return false;
        mine = true;
        ++users;
        return true;
    }
    void destroy() {
        if (!mine) return;
        mine = false;
        if (!--users) sheet.destroy();
    }
    bool loaded() const { return mine; }
    const Picture *find(const char *name) const { return sheet.find(name); }
    template <typename... A> void draw(const A &...a) const { sheet.draw(a...); }
    template <typename... A> void fill(const A &...a) const { sheet.fill(a...); }
    operator const Atlas &() const { return sheet; }
};

struct Glyph { uint32_t code; uint16_t x, y, width, height; float left, top, advance; };
static_assert(sizeof(Glyph) == 24, "glyph");

enum Align { kLeft, kCentre, kRight };

/* Pictures inside of a text (0x4a2242bc, {image0}): the character U+E000 + n stands for the n-th of these, as large as the file (0x4a17e18c). */
constexpr uint32_t kInline = 0xe000u;
constexpr const char *kInlineNames[] = {"level", "ruby", "gold", "energy", "btn_disciple_small", "forge_green", "forge_red", "forge_purple", "ticket", "EnchantmentTornado", "EnchantmentTornado_desatu"};
inline const char *coin_picture = "gold";                   /* CoinIcon of a <Denomination>: platinum behind the gates, credit in act 7 (App::look_at_coins) */
constexpr unsigned kInlineCount = sizeof(kInlineNames) / sizeof(kInlineNames[0]);

class Font {
    Sheets sheets;
    std::vector<uint8_t> table;
    const Glyph *glyphs = nullptr;
    const Font *alias = nullptr;
    uint32_t count = 0;
    float line = 1.0f, texel = 1.0f;
    static constexpr uint32_t kDirect = 0x460u;                                 /* Latin and Cyrillic letters are found at once */
    uint16_t direct[kDirect]{};

public:
    /* localization.xml: Scale of the font for this language, ShiftY and ChinaStyle. */
    float scale = 1.0f, shift = 0.0f;
    bool china_style = false;
    const Atlas *inline_pictures = nullptr;

    bool load(const char *path, float language_scale, float language_shift, bool is_china_style = false) {
        destroy();
        scale = language_scale;
        shift = language_shift;
        china_style = is_china_style;
        if (!sheets.load(path, "FONT", 1u, table, tables, false)) return false;
        std::memcpy(&count, table.data(), 4u);
        std::memcpy(&line, table.data() + 4u, 4u);
        std::memcpy(&texel, table.data() + 12u, 4u);
        glyphs = reinterpret_cast<const Glyph *>(table.data() + 32u);
        std::memset(direct, 0, sizeof(direct));
        for (uint32_t i = 0; i < count; ++i) if (glyphs[i].code < kDirect) direct[glyphs[i].code] = static_cast<uint16_t>(i + 1u);
        serial = ++Look::serial;
        return true;
    }
    /* Multi-sheet FONT v3 (up to 4 GPU_A4/A8 1024x1024 sheets for crisp 34-42px CJK/Korean glyphs; sheet index in glyph.x >> 14). */
    bool load_multi(const char *path, float language_scale, float language_shift, bool is_china_style = false) {
        destroy();
        scale = language_scale;
        shift = language_shift;
        china_style = is_china_style;
        if (!sheets.load(path, "FONT", 3u, table, tables_multi, false)) return false;
        uint32_t num_sheets = 1u;
        std::memcpy(&count, table.data(), 4u);
        std::memcpy(&line, table.data() + 4u, 4u);
        std::memcpy(&texel, table.data() + 12u, 4u);
        std::memcpy(&num_sheets, table.data() + 16u, 4u);
        glyphs = reinterpret_cast<const Glyph *>(table.data() + 32u + num_sheets * 16u);
        std::memset(direct, 0, sizeof(direct));
        for (uint32_t i = 0; i < count; ++i) if (glyphs[i].code < kDirect) direct[glyphs[i].code] = static_cast<uint16_t>(i + 1u);
        serial = ++Look::serial;
        return true;
    }
    /* Share another loaded Font's single 1024x1024 sheet (zero extra RAM for CJK/Korean titles on Old 3DS). */
    bool alias_of(const Font &other) {
        destroy();
        if (!other.loaded()) return false;
        alias = &other;
        scale = other.scale;
        shift = other.shift;
        china_style = other.china_style;
        inline_pictures = other.inline_pictures;
        serial = other.serial;
        return true;
    }
    uint32_t serial = 0;

private:
    static bool tables(const uint8_t *head, uint32_t *number, uint32_t *at, uint32_t *bytes) {
        uint32_t n;
        std::memcpy(&n, head, 4u);
        *number = 1u;
        *at = 16u;
        *bytes = 32u + n * 24u;
        return n && n < 4096u;
    }
    static bool tables_multi(const uint8_t *head, uint32_t *number, uint32_t *at, uint32_t *bytes) {
        uint32_t n, num_sheets;
        std::memcpy(&n, head, 4u);
        std::memcpy(&num_sheets, head + 16u, 4u);
        *number = num_sheets;
        *at = 32u;
        *bytes = 32u + num_sheets * 16u + n * 24u;
        return n && n < 8192u && num_sheets >= 1u && num_sheets <= 4u;
    }
    /* The same letters made for one size (tools/sf2_ui_assets.py, write_cut): their texels fall on the points of the screen. The table of the
     * whole font is the one that measures; a cut has the same characters with the same steps. */
    struct Cut {
        Sheets sheets;
        std::vector<uint8_t> table;
        float size = 0.0f;
        const Glyph *find(uint32_t code) const {
            uint32_t low = 0, high;
            std::memcpy(&high, table.data(), 4u);
            const auto *rows = reinterpret_cast<const Glyph *>(table.data() + 32u);
            while (low < high) {
                const uint32_t middle = (low + high) / 2u;
                if (rows[middle].code == code) return &rows[middle];
                if (rows[middle].code < code) low = middle + 1u;
                else high = middle;
            }
            return nullptr;
        }
    };
    static constexpr unsigned kCuts = 8;
    Cut cuts[kCuts];
    unsigned cut_count = 0;
    float cut_base_scale = 1.0f;
    const Cut *cut_for(float size) const {
        if (!cut_count) return nullptr;
        const float eff = size * (scale / cut_base_scale);
        const Cut *best = nullptr;
        float worst = 1.08f;                                /* snap Latin 0.90/0.93/0.95 scales cleanly to 1:1 800px cuts */
        for (unsigned i = 0; i < cut_count; ++i) {
            const float ratio = std::max(eff / cuts[i].size, cuts[i].size / eff);
            if (ratio < worst) { worst = ratio; best = &cuts[i]; }
        }
        return best;
    }

public:
    /* prefix_<size>.sf2 for every size; base_scale is the Scale at which those cuts were baked (1.0 for eng, 0.67 for rus). */
    bool load_cuts(const char *prefix, std::initializer_list<int> sizes, float base_scale = 1.0f) {
        cut_base_scale = base_scale;
        for (const int size : sizes) {
            if (cut_count == kCuts) return false;
            Cut &c = cuts[cut_count];
            char path[64];
            std::snprintf(path, sizeof(path), "%s_%d.sf2", prefix, size);
            if (!c.sheets.load(path, "FONT", 2u, c.table, tables, false)) return false;
            c.size = static_cast<float>(size);
            ++cut_count;
        }
        return true;
    }
    void destroy() {
        for (auto &c : cuts) { c.sheets.destroy(); std::vector<uint8_t>().swap(c.table); }
        cut_count = 0;
        alias = nullptr;
        sheets.destroy(); std::vector<uint8_t>().swap(table); glyphs = nullptr; count = 0; }
    bool loaded() const { return alias ? alias->loaded() : glyphs != nullptr; }

    const Glyph *glyph(uint32_t code) const {
        if (alias) return alias->glyph(code);
        if (code < kDirect) return direct[code] ? &glyphs[direct[code] - 1u] : nullptr;
        uint32_t low = 0, high = count;
        while (low < high) {
            const uint32_t middle = (low + high) / 2u;
            if (glyphs[middle].code == code) return &glyphs[middle];
            if (glyphs[middle].code < code) low = middle + 1u;
            else high = middle;
        }
        return nullptr;
    }
    /* The next character of UTF-8 text. */
    static uint32_t next(const char *&s) {
        const auto *p = reinterpret_cast<const uint8_t *>(s);
        uint32_t c = *p++;
        unsigned more = c >= 0xf0u ? 3u : c >= 0xe0u ? 2u : c >= 0xc0u ? 1u : 0u;
        if (more) c &= 0x3fu >> more;
        while (more-- && (*p & 0xc0u) == 0x80u) c = c << 6 | (*p++ & 0x3fu);
        s = reinterpret_cast<const char *>(p);
        return c;
    }
    const Picture *picture_of(uint32_t code) const {
        if (alias) return alias->picture_of(code);
        return inline_pictures && code >= kInline && code < kInline + kInlineCount ? inline_pictures->find(code == kInline + 2u ? coin_picture : kInlineNames[code - kInline]) : nullptr;
    }
    float node_scale(float size) const {                                        /* 0x4a184700 */
        if (alias) return alias->node_scale(size);
        if (const Cut *c = cut_for(size)) return c->size * cut_base_scale / line;
        return size * scale / line;
    }
    /* Width in units of the line from s to end. */
    float width(const char *s, const char *end, float size) const {
        if (alias) return alias->width(s, end, size);
        float w = 0.0f;
        while (s < end) {
            const uint32_t code = next(s);
            if (const Glyph *g = glyph(code)) w += g->advance;
            else if (const Picture *p = picture_of(code)) w += p->canvas_w / node_scale(size);
        }
        return w * node_scale(size);
    }
    float width(const char *s, float size) const { return width(s, s + std::strlen(s), size); }

    /* One line; y is its middle. limit: the text becomes smaller when it is wider (0x4a1842a4). */
    void draw(const View &v, const char *s, const char *end, float x, float y, float size, u32 colour, Align align = kCentre, float limit = 0.0f) const {
        if (alias) { alias->draw(v, s, end, x, y, size, colour, align, limit); return; }
        if (!glyphs) return;
        if (Look::counting) {
            Look::word(serial);
            Look::word(colour);
            Look::add(s, end);
            Look::all(v.px(x), v.py(y), v.unit, size, align, limit);
            return;
        }
        float w = width(s, end, size), k = node_scale(size);
        const Cut *cut = cut_for(size);
        if (limit > 0.0f && w > limit) {
            if (w < limit * 1.02f) w = limit;
            else { k *= limit / w; w = limit; cut = nullptr; }
        }
        if (std::fabs(v.unit - kUnit) > 0.0001f) cut = nullptr;
        float pen = align == kLeft ? x : align == kRight ? x - w : x - w * 0.5f;
        C2D_ImageTint tint;
        C2D_PlainImageTint(&tint, colour, 1.0f);
        /* Rows of the glyphs fall on rows of the screen: small letters stay sharp. */
        const float line_top = v.py(y + (line * 0.5f + shift) * k), top = cut ? std::round(line_top) : std::round(line_top * 2.0f) * 0.5f, pixel = k * v.unit;
        while (s < end) {
            const uint32_t code = next(s);
            const Glyph *g = glyph(code);
            if (!g) {
                if (const Picture *p = picture_of(code)) {
                    const float shrink = k / node_scale(size), wide = p->canvas_w * shrink;
                    inline_pictures->draw(v, p, pen + wide * 0.5f, y, shrink, shrink, static_cast<float>(colour >> 24) / 255.0f);
                    pen += wide;
                }
                continue;
            }
            if (cut) {
                /* Half a point is a column of the 800, and of the 400 two whole texels: no letter is smeared over its neighbours. */
                if (const Glyph *c = cut->find(code); c && c->width) {
                    const C3D_Tex &own = cut->sheets.textures[0];
                    const Tex3DS_SubTexture sub = {c->width, c->height, float(c->x) / own.width, 1.0f - float(c->y) / own.height,
                                                   float(c->x + c->width) / own.width, 1.0f - float(c->y + c->height) / own.height};
                    C2D_DrawImageAt({const_cast<C3D_Tex *>(&own), &sub}, std::round(v.px(pen) * 2.0f) * 0.5f + std::round(c->left * pixel * 2.0f) * 0.5f, top + std::round(c->top * pixel), 0.0f, &tint, 0.5f, 1.0f);
                }
            } else if (g->width) {
                const unsigned sheet_idx = static_cast<unsigned>(g->x >> 14u);
                const uint16_t gx = static_cast<uint16_t>(g->x & 0x3fffu);
                const C3D_Tex &gt = sheets.textures[sheet_idx < sheets.count ? sheet_idx : 0u];
                const Tex3DS_SubTexture sub = {g->width, g->height, float(gx) / gt.width, 1.0f - float(g->y) / gt.height,
                                               float(gx + g->width) / gt.width, 1.0f - float(g->y + g->height) / gt.height};
                const C2D_Image image = {const_cast<C3D_Tex *>(&gt), &sub};
                const float draw_x = std::round((v.px(pen) + g->left * pixel) * 2.0f) * 0.5f;
                const float draw_y = std::round(top + g->top * pixel);
                C2D_DrawImageAt(image, draw_x, draw_y, 0.0f, &tint, texel * pixel, texel * pixel);
            }
            pen += g->advance * k;
        }
    }
    void draw(const View &v, const char *s, float x, float y, float size, u32 colour, Align align = kCentre, float limit = 0.0f) const {
        draw(v, s, s + std::strlen(s), x, y, size, colour, align, limit);
    }
};

/* A text cut into lines at spaces and at the line breaks it has. */
struct Paragraph {
    static constexpr unsigned kMost = 24;
    struct Line { const char *from, *to; } lines[kMost]{};
    unsigned count = 0;

    /* The words are measured once for a text: the same one comes in every frame. */
    void set(const Font &font, const char *text, float size, float limit) {
        struct Kept { uint32_t key = 0, count = 0; uint16_t at[2 * kMost]; };
        static Kept kept[16];
        static unsigned oldest = 0;
        const uint32_t key = Look::of([&] { Look::word(font.serial); Look::all(size, limit); Look::add(text, text + std::strlen(text)); }) | 1u;
        for (const Kept &k : kept) if (k.key == key) {
            count = k.count;
            for (unsigned i = 0; i < count; ++i) lines[i] = {text + k.at[2u * i], text + k.at[2u * i + 1u]};
            return;
        }
        measure(font, text, size, limit);
        Kept &k = kept[oldest++ % 16u];
        k.key = key;
        k.count = count;
        for (unsigned i = 0; i < count; ++i) { k.at[2u * i] = static_cast<uint16_t>(lines[i].from - text); k.at[2u * i + 1u] = static_cast<uint16_t>(lines[i].to - text); }
    }
    static bool is_cjk(uint32_t c) { return (c >= 0x2e80u && c <= 0x9fffu) || (c >= 0xf900u && c <= 0xfaffu) || (c >= 0xfe30u && c <= 0xfe4fu) || (c >= 0xff00u && c <= 0xffefu); }
    static bool no_line_start(uint32_t c) {
        return c == 0x3001u || c == 0x3002u || c == 0x300du || c == 0x300fu || c == 0x3011u || c == 0x3015u || c == 0x3009u || c == 0x300bu ||
               c == 0xff01u || c == 0xff09u || c == 0xff0cu || c == 0xff0eu || c == 0xff1au || c == 0xff1bu || c == 0xff1fu || c == 0x2026u || c == 0x30fbu;
    }
    void measure(const Font &font, const char *text, float size, float limit) {
        count = 0;
        const char *from = text;
        while (*from && count < kMost) {
            const char *at = from, *last = nullptr;
            while (*at && *at != '\n') {
                const char *word = at;
                while (*word == ' ') ++word;
                if (!*word || *word == '\n') break;
                const char *probe = word;
                const uint32_t first = Font::next(probe);
                if (is_cjk(first)) {
                    word = probe;
                    while (*word && *word != '\n') {
                        const char *p2 = word;
                        const uint32_t next_c = Font::next(p2);
                        if (!no_line_start(next_c)) break;
                        word = p2;
                    }
                } else {
                    word = probe;
                    while (*word && *word != ' ' && *word != '\n') {
                        const char *p2 = word;
                        if (is_cjk(Font::next(p2))) break;
                        word = p2;
                    }
                }
                if (last && font.width(from, word, size) > limit) break;
                last = at = word;
            }
            const char *end = last ? last : at;
            /* Hard-wrap an unbreakable token wider than limit. */
            if (!last || (end > from && font.width(from, end, size) > limit)) {
                const char *p = from, *fit = from;
                while (p < end) {
                    const char *q = p;
                    (void)Font::next(q);
                    if (fit > from && font.width(from, q, size) > limit) break;
                    fit = p = q;
                }
                if (fit > from) end = fit;
            }
            lines[count++] = {from, end};
            from = end;
            if (*from == '\n') ++from;
            while (*from == ' ') ++from;
        }
    }
    /* y: of the middle of all lines. */
    void draw(const View &v, const Font &font, float x, float y, float size, float step, u32 colour, Align align = kCentre) const {
        float at = y + step * float(count ? count - 1u : 0u) * 0.5f;
        for (unsigned i = 0; i < count; ++i, at -= step) font.draw(v, lines[i].from, lines[i].to, x, at, size, colour, align);
    }
};

/* What the buttons of the console mean in a menu. */
struct Input {
    u32 down = 0, held = 0, repeat = 0;
    bool touched = false, touching = false;
    float touch_x = 0.0f, touch_y = 0.0f;       /* pixels of the bottom screen */

    void read() {
        down = hidKeysDown();
        held = hidKeysHeld();
        repeat = hidKeysDownRepeat();
        touching = held & KEY_TOUCH;
        touched = down & KEY_TOUCH;
        if (touching) {
            touchPosition at{};
            hidTouchRead(&at);
            touch_x = at.px;
            touch_y = at.py;
        }
    }
    bool yes() const { return down & KEY_A; }
    bool back() const { return down & KEY_B; }
    int across() const { return ((repeat & KEY_RIGHT) ? 1 : 0) - ((repeat & KEY_LEFT) ? 1 : 0); }
    int updown() const { return ((repeat & KEY_UP) ? 1 : 0) - ((repeat & KEY_DOWN) ? 1 : 0); }
    bool inside(float x, float y, float w, float h) const { return touched && touch_x >= x && touch_x < x + w && touch_y >= y && touch_y < y + h; }
};
} // namespace ui
