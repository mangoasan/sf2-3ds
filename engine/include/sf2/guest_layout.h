#ifndef SF2_GUEST_LAYOUT_H
#define SF2_GUEST_LAYOUT_H

#include <stddef.h>
#include <stdint.h>
#include "sf2/vector.h"

/* Evidence layouts for the 32-bit original, NOT native C++ objects or host
 * pointers. Never cast these integers to host pointers. Unknown fields stay
 * unknown; no global image or C++ vtables are required by animation.c. */
typedef uint32_t Sf2GuestAddress;

typedef struct {
    Sf2GuestAddress vtable;
    Sf2GuestAddress begin;
    Sf2GuestAddress end;
} Sf2GuestSpan; /* 12-byte frame descriptor; also base of the owner below. */

typedef struct {
    Sf2GuestSpan span;
    Sf2GuestAddress storage_begin;
    Sf2GuestAddress storage_end;
    Sf2GuestAddress capacity_end;
} Sf2GuestContainer;

typedef struct {
    uint8_t unknown_000[0x74];
    uint32_t first_frame;
    uint8_t end_frame;
    uint8_t unknown_079[3];
    Sf2GuestAddress name_begin, name_end, name_capacity;
    Sf2GuestAddress file_begin, file_end, file_capacity;
    uint8_t unknown_094[0xc0 - 0x94];
    Sf2GuestAddress points;
    uint8_t unknown_0c4[0x16c - 0xc4];
    Sf2GuestAddress frames;
} Sf2GuestAnimation;

typedef struct {
    Sf2GuestAddress vtable;
    uint32_t references;
    Sf2GuestAddress mirror_node;
    Sf2Vec3 position, previous;
    Sf2GuestAddress interned_name;
    uint32_t kind;
    int32_t index;
    float mass, attenuation;
    uint8_t flags[12];
} Sf2GuestNode;

typedef struct {
    Sf2GuestAddress vtable;
    uint32_t player;
    Sf2GuestAddress xml;
    uint32_t type, state, schedule_kind, schedule_value;
} Sf2GuestAction;

/* Known prefix only; the complete C++ allocation has not been reconstructed. */
typedef struct {
    uint8_t unknown_000[0x20];
    Sf2GuestAddress move;
    uint8_t unknown_024[0x52 - 0x24];
    uint8_t frame_changed;
    uint8_t phase_boundary;
    uint8_t unknown_054[0xa4 - 0x54];
    Sf2Vec3 offset, velocity, acceleration;
    float inverse_factor;
    uint8_t unknown_0cc[0xdc - 0xcc];
    Sf2GuestAddress model;
    uint8_t unknown_0e0[8];
    Sf2GuestContainer working_frames, working_points;
    Sf2GuestAddress curve_begin, curve_end, curve_capacity;
    uint32_t sample_index, timing_factor;
} Sf2GuestPlaybackPrefix;

#ifdef __cplusplus
#define SF2_LAYOUT_ASSERT static_assert
#else
#define SF2_LAYOUT_ASSERT _Static_assert
#endif
SF2_LAYOUT_ASSERT(sizeof(Sf2GuestSpan) == 12, "guest span stride");
SF2_LAYOUT_ASSERT(sizeof(Sf2GuestContainer) == 24, "guest owner size");
SF2_LAYOUT_ASSERT(sizeof(Sf2GuestAnimation) == 0x170, "animation allocation");
SF2_LAYOUT_ASSERT(offsetof(Sf2GuestAnimation, end_frame) == 0x78, "EndFrame");
SF2_LAYOUT_ASSERT(offsetof(Sf2GuestAnimation, file_begin) == 0x88, "FileName");
SF2_LAYOUT_ASSERT(offsetof(Sf2GuestAnimation, points) == 0xc0, "point owner");
SF2_LAYOUT_ASSERT(offsetof(Sf2GuestAnimation, frames) == 0x16c, "frame owner");
SF2_LAYOUT_ASSERT(sizeof(Sf2GuestNode) == 0x44, "Node allocation");
SF2_LAYOUT_ASSERT(sizeof(Sf2GuestAction) == 0x1c, "Action base allocation");
SF2_LAYOUT_ASSERT(offsetof(Sf2GuestAction, schedule_kind) == 0x14, "Action schedule kind");
SF2_LAYOUT_ASSERT(offsetof(Sf2GuestAction, schedule_value) == 0x18, "Action schedule value");
SF2_LAYOUT_ASSERT(offsetof(Sf2GuestNode, position) == 0xc, "node current position");
SF2_LAYOUT_ASSERT(offsetof(Sf2GuestNode, flags) == 0x38, "node flags");
SF2_LAYOUT_ASSERT(offsetof(Sf2GuestPlaybackPrefix, offset) == 0xa4, "playback translation");
SF2_LAYOUT_ASSERT(offsetof(Sf2GuestPlaybackPrefix, frame_changed) == 0x52, "Action pending gate");
SF2_LAYOUT_ASSERT(offsetof(Sf2GuestPlaybackPrefix, phase_boundary) == 0x53, "Action phase gate");
SF2_LAYOUT_ASSERT(offsetof(Sf2GuestPlaybackPrefix, working_frames) == 0xe8, "working frame owner");
SF2_LAYOUT_ASSERT(offsetof(Sf2GuestPlaybackPrefix, sample_index) == 0x124, "curve index");
#undef SF2_LAYOUT_ASSERT

#endif
