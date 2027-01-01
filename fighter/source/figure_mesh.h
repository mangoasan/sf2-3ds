#pragma once
#include <3ds.h>
#include <citro2d.h>
#include <algorithm>
#include <cmath>
#include <cstring>
#include "fighter_shbin.h"

/* The black figures of the fighters. A capsule is three squares along its line, the round ends from the texture of a disc, a triangle is
 * itself; all of one figure is one call of the GPU. The places are those of the model, so both eyes of the 3D screen use the same numbers:
 * only the place of the view is another one. citro2d wrote six times as many bytes, and all of them again for the other eye. */
class FigureMesh {
    struct Vertex { float x, y; int16_t u, v; };
    static constexpr uint32_t kMost = 12288u, kMostIndices = 24576u, kSteps = 72u, kSoft = 3u, kSector = kSteps + 2u + kSoft, kMostSectors = 4u;
    static constexpr int16_t kMiddle = 16384, kEnd = 32767;         /* of the texture, as numbers of 16 bits */
    static inline Vertex *vertices = nullptr;
    static inline uint16_t *indices = nullptr;
    static inline uint32_t vertex_count = 0, index_count = 0, sector_slot = 0;
    static inline DVLB_s *code = nullptr;
    static inline shaderProgram_s program{};
    static inline int8_t at_projection = 0, at_view = 0;
    static inline C3D_Tex disc{};
    static inline C3D_Mtx screen{}, below{};

    /* citro2d stops, the triangles begin; end: it goes on. */
    static void begin(const C3D_Mtx *projection, C3D_Tex *texture) {
        C2D_Flush();
        C3D_BindProgram(&program);
        C3D_AttrInfo *a = C3D_GetAttrInfo();
        AttrInfo_Init(a);
        AttrInfo_AddLoader(a, 0, GPU_FLOAT, 2);
        AttrInfo_AddLoader(a, 1, GPU_SHORT, 2);
        C3D_BufInfo *b = C3D_GetBufInfo();
        BufInfo_Init(b);
        BufInfo_Add(b, vertices, sizeof(Vertex), 2, 0x10);
        C3D_FVUnifMtx4x4(GPU_VERTEX_SHADER, at_projection, projection);
        C3D_TexBind(0, texture);
        for (int stage = 0; stage < 6; ++stage) C3D_TexEnvInit(C3D_GetTexEnv(stage));
        C3D_CullFace(GPU_CULL_NONE);
    }
    static void end() {
        C2D_Prepare();
        C3D_AlphaBlend(GPU_BLEND_ADD, GPU_BLEND_ADD, GPU_SRC_ALPHA, GPU_ONE_MINUS_SRC_ALPHA, GPU_SRC_ALPHA, GPU_ONE_MINUS_SRC_ALPHA);
        C3D_AlphaTest(false, GPU_ALWAYS, 0);
        C3D_DepthTest(false, GPU_ALWAYS, GPU_WRITE_COLOR);
    }

public:
    struct Figure { uint32_t first = 0, count = 0, triangles = 0; };      /* indices; triangles: how many of them, the last ones */

    static bool load() {
        if (code) return true;
        vertices = static_cast<Vertex *>(linearAlloc((kMost + kMostSectors * kSector) * sizeof(Vertex)));
        indices = static_cast<uint16_t *>(linearAlloc((kMostIndices + kMostSectors * 3u * kSector) * sizeof(uint16_t)));
        if (!vertices || !indices || !C3D_TexInitMipmap(&disc, 64, 64, GPU_A8)) return false;
        /* Every level is a disc whose edge falls from 255 to 0 over one texel. The GPU takes the level that has about a texel for a pixel, so
         * that the edge of a figure is a pixel wide whatever its size: smooth without a larger picture. */
        auto *out = static_cast<uint8_t *>(disc.data);
        for (unsigned level = 0, size = 64u; size >= 8u && level <= disc.maxLevel; ++level, size /= 2u) {
            const float half = static_cast<float>(size) * 0.5f;
            for (unsigned i = 0; i < size * size; ++i) {            /* in the order of a texture of the PICA200: blocks of 8 x 8, Morton inside */
                unsigned x = 0, y = 0;
                for (unsigned b = 0; b < 3u; ++b) { x |= (i >> (2u * b) & 1u) << b; y |= (i >> (2u * b + 1u) & 1u) << b; }
                const unsigned block = i >> 6;
                x += block % (size / 8u) * 8u;
                y += block / (size / 8u) * 8u;
                const float dx = static_cast<float>(x) + 0.5f - half, dy = static_cast<float>(y) + 0.5f - half;
                *out++ = static_cast<uint8_t>(std::clamp((half - std::sqrt(dx * dx + dy * dy)) * 255.0f, 0.0f, 255.0f));
            }
        }
        C3D_TexFlush(&disc);
        C3D_TexSetFilter(&disc, GPU_LINEAR, GPU_LINEAR);
        C3D_TexSetFilterMipmap(&disc, GPU_LINEAR);
        C3D_TexSetWrap(&disc, GPU_CLAMP_TO_EDGE, GPU_CLAMP_TO_EDGE);
        code = DVLB_ParseFile(reinterpret_cast<u32 *>(const_cast<u8 *>(fighter_shbin)), fighter_shbin_size);
        if (!code) return false;
        shaderProgramInit(&program);
        shaderProgramSetVsh(&program, &code->DVLE[0]);
        at_projection = shaderInstanceGetUniformLocation(program.vertexShader, "projection");
        at_view = shaderInstanceGetUniformLocation(program.vertexShader, "view");
        Mtx_OrthoTilt(&screen, 0.0f, 400.0f, 240.0f, 0.0f, 1.0f, -1.0f, true);
        Mtx_OrthoTilt(&below, 0.0f, 320.0f, 240.0f, 0.0f, 1.0f, -1.0f, true);
        return true;
    }
    /* A new picture: the GPU has read the old one (C3D_FrameBegin has waited for it). */
    static void clear() { vertex_count = index_count = 0; }
    static void clear_sectors() { sector_slot = 0; }

    /* thinnest: a pixel of the screen in units of the model. */
    static Figure add(const Sf2ModelCapsuleVisual *capsules, uint32_t capsule_count, const Sf2ModelVertex2D *triangles, uint32_t triangle_count, float thinnest) {
        Figure out{index_count, 0};
        if (!code || vertex_count + capsule_count * 8u + triangle_count * 3u > kMost || index_count + capsule_count * 18u + triangle_count * 3u > kMostIndices) return out;
        Vertex *v = vertices + vertex_count;
        uint16_t *n = indices + index_count;
        uint32_t at = vertex_count;
        for (uint32_t i = 0; i < capsule_count; ++i) {
            const auto &c = capsules[i];
            /* The soft edge lies outside, or light points shine through where two capsules meet; a line of a pixel or two gets only half of it. */
            const float r = std::max(c.diameter, thinnest) * 0.5f + (c.diameter > 3.0f * thinnest ? 0.8f : 0.5f) * thinnest;
            float dx = c.p2.x - c.p1.x, dy = c.p2.y - c.p1.y;
            const float length = std::sqrt(dx * dx + dy * dy), k = length > 0.001f ? r / length : 0.0f;
            if (length > 0.001f) { dx *= k; dy *= k; } else { dx = r; dy = 0.0f; }
            const float ends[4][2] = {{c.p1.x - dx, c.p1.y - dy}, {c.p1.x, c.p1.y}, {c.p2.x, c.p2.y}, {c.p2.x + dx, c.p2.y + dy}};
            static constexpr int16_t across[4] = {0, kMiddle, kMiddle, kEnd};
            for (unsigned e = 0; e < 4u; ++e) {
                *v++ = {ends[e][0] - dy, ends[e][1] + dx, across[e], 0};
                *v++ = {ends[e][0] + dy, ends[e][1] - dx, across[e], kEnd};
            }
            for (unsigned e = 0; e < 3u; ++e, n += 6) {
                const auto q = static_cast<uint16_t>(at + 2u * e);
                n[0] = q; n[1] = static_cast<uint16_t>(q + 1u); n[2] = static_cast<uint16_t>(q + 2u);
                n[3] = static_cast<uint16_t>(q + 2u); n[4] = static_cast<uint16_t>(q + 1u); n[5] = static_cast<uint16_t>(q + 3u);
            }
            at += 8u;
        }
        for (uint32_t i = 0; i < triangle_count * 3u; ++i) {
            *v++ = {triangles[i].x, triangles[i].y, kMiddle, kMiddle};
            *n++ = static_cast<uint16_t>(at++);
        }
        vertex_count = at;
        index_count = static_cast<uint32_t>(n - indices);
        out.count = index_count - out.first;
        out.triangles = triangle_count * 3u;
        return out;
    }

    /* scale and place: from the model to the 400 x 240 of the screen; Y of the model as it is given. Between two calls of citro2d. */
    static void draw(const Figure &figure, float scale_x, float scale_y, float x, float y, u32 colour, bool ui_wide) {
        if (!figure.count) return;
        begin(&screen, &disc);
        C3D_TexEnv *env = C3D_GetTexEnv(0);
        C3D_TexEnvSrc(env, C3D_RGB, GPU_CONSTANT, GPU_PRIMARY_COLOR, GPU_PRIMARY_COLOR);
        C3D_TexEnvSrc(env, C3D_Alpha, GPU_TEXTURE0, GPU_CONSTANT, GPU_PRIMARY_COLOR);
        C3D_TexEnvFunc(env, C3D_RGB, GPU_REPLACE);
        C3D_TexEnvFunc(env, C3D_Alpha, GPU_MODULATE);
        /* All parts have one colour: where soft edges lie over other parts nothing shows through them. */
        C3D_AlphaTest(true, GPU_GREATER, 0);
        C3D_AlphaBlend(GPU_BLEND_ADD, GPU_BLEND_ADD, GPU_SRC_ALPHA, GPU_ONE_MINUS_SRC_ALPHA, GPU_SRC_ALPHA, GPU_ONE_MINUS_SRC_ALPHA);
        /* The triangles have no soft edge of their own: three pale copies, half a pixel aside, lie under them. The CPU does nothing for it. */
        static constexpr float kAside[3][2] = {{0.0f, -0.6f}, {0.52f, 0.3f}, {-0.52f, 0.3f}};
        const float column = ui_wide ? 0.5f : 1.0f;
        for (unsigned i = 0; i < 3u && figure.triangles; ++i) {
            C3D_TexEnvColor(C3D_GetTexEnv(0), (colour & 0x00ffffffu) | 0x50000000u);         /* asked for anew: citro3d sends it only then */
            C3D_FVUnifSet(GPU_VERTEX_SHADER, at_view, scale_x, scale_y, x + kAside[i][0] * column, y + kAside[i][1]);
            C3D_DrawElements(GPU_TRIANGLES, static_cast<int>(figure.triangles), C3D_UNSIGNED_SHORT, indices + figure.first + figure.count - figure.triangles);
        }
        C3D_TexEnvColor(C3D_GetTexEnv(0), colour | 0xff000000u);
        C3D_FVUnifSet(GPU_VERTEX_SHADER, at_view, scale_x, scale_y, x, y);
        C3D_DrawElements(GPU_TRIANGLES, static_cast<int>(figure.count), C3D_UNSIGNED_SHORT, indices + figure.first);
        end();
    }
    /* A sector of a picture on the bottom screen, clockwise from its top (0x4a194b08): only this part of its texels. x, y: the centre, pixels;
     * u, v: its place in the texture; du, dv: of a pixel to the right and down. Up to kMostSectors in one frame, each in its own GPU slice. */
    static void sector(C3D_Tex *texture, float x, float y, float radius, float u, float v, float du, float dv, float share) {
        if (!code || share <= 0.0f) return;
        constexpr float kTurn = 6.2831853f, kWhole = 32767.0f;
        share = std::min(share, 1.0f);
        const uint32_t slot = sector_slot++ % kMostSectors;
        const uint32_t vbase = kMost + slot * kSector, ibase = kMostIndices + slot * 3u * kSector;
        const auto point = [&](uint32_t n, float dx, float dy) {
            vertices[vbase + n] = {x + dx, y + dy, static_cast<int16_t>(std::clamp((u + dx * du) * kWhole, 0.0f, kWhole)), static_cast<int16_t>(std::clamp((v + dy * dv) * kWhole, 0.0f, kWhole))};
        };
        const auto arc = [&](uint32_t n, float angle) { point(n, radius * std::sin(angle), -radius * std::cos(angle)); };
        point(0u, 0.0f, 0.0f);
        const uint32_t steps = std::max<uint32_t>(1u, static_cast<uint32_t>(std::ceil(share * static_cast<float>(kSteps)))), soft = share < 1.0f ? kSoft : 0u;
        for (uint32_t i = 0; i <= steps; ++i) arc(1u + i, share * kTurn * static_cast<float>(i) / static_cast<float>(steps));
        /* The end of the ring is a line across it: three thin sectors, together a pixel wide at the rim, fade it out instead of steps. */
        for (uint32_t i = 1u; i <= soft; ++i) arc(1u + steps + i, share * kTurn + static_cast<float>(i) / (static_cast<float>(kSoft) * radius));
        uint16_t *const n = indices + ibase;
        for (uint32_t i = 0; i < steps + soft; ++i) {
            n[3u * i] = static_cast<uint16_t>(vbase);
            n[3u * i + 1u] = static_cast<uint16_t>(vbase + 1u + i);
            n[3u * i + 2u] = static_cast<uint16_t>(vbase + 2u + i);
        }
        GSPGPU_FlushDataCache(vertices + vbase, (2u + steps + soft) * sizeof(Vertex));
        GSPGPU_FlushDataCache(n, 3u * (steps + soft) * sizeof(uint16_t));
        begin(&below, texture);
        C3D_TexEnv *env = C3D_GetTexEnv(0);
        C3D_TexEnvSrc(env, C3D_RGB, GPU_TEXTURE0, GPU_PRIMARY_COLOR, GPU_PRIMARY_COLOR);
        C3D_TexEnvSrc(env, C3D_Alpha, GPU_TEXTURE0, GPU_CONSTANT, GPU_PRIMARY_COLOR);
        C3D_TexEnvFunc(env, C3D_RGB, GPU_REPLACE);
        C3D_TexEnvFunc(env, C3D_Alpha, GPU_MODULATE);
        C3D_FVUnifSet(GPU_VERTEX_SHADER, at_view, 1.0f, 1.0f, 0.0f, 0.0f);
        C3D_TexEnvColor(env, 0xffffffffu);
        C3D_DrawElements(GPU_TRIANGLES, static_cast<int>(3u * steps), C3D_UNSIGNED_SHORT, n);
        for (uint32_t i = 0; i < soft; ++i) {
            C3D_TexEnvColor(C3D_GetTexEnv(0), (0xffu * (soft - i) / (soft + 1u)) << 24 | 0xffffffu);
            C3D_DrawElements(GPU_TRIANGLES, 3, C3D_UNSIGNED_SHORT, n + 3u * (steps + i));
        }
        end();
    }
    static void destroy() {
        if (!code) return;
        shaderProgramFree(&program);
        DVLB_Free(code);
        C3D_TexDelete(&disc);
        linearFree(vertices);
        linearFree(indices);
        code = nullptr;
    }
};
