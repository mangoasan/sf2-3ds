#pragma once
#include <mad.h>
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>

/* The pieces of music as the game has them: MP3, decoded while they play (libmad of the SDK, whole numbers only). One object belongs to one
 * thread at a time. */
class Mp3Reader {
    FILE *file = nullptr;
    long from = 0;
    mad_stream stream{};
    mad_frame frame{};
    mad_synth synth{};
    uint8_t input[8192 + MAD_BUFFER_GUARD]{};
    /* Some seconds of the file wait here: while a scene is loaded the card is busy and the music must not stop. */
    static constexpr size_t kAhead = 96u * 1024u, kPiece = 8192u;
    uint8_t ahead[kAhead];
    size_t first = 0, kept = 0;
    bool dry = false;                               /* the end of the file was met */
    unsigned taken = 0;                             /* samples of synth.pcm that were given */
    bool ended = false;

    static int16_t sample(mad_fixed_t v) {
        v = (v + (1L << (MAD_F_FRACBITS - 16))) >> (MAD_F_FRACBITS + 1 - 16);
        return static_cast<int16_t>(std::clamp<long>(v, -32768, 32767));
    }
    size_t take(uint8_t *out, size_t size) {
        size_t have = 0;
        while (have < size) {
            if (!kept && !load()) break;
            const size_t n = std::min({size - have, kept, kAhead - first});
            std::memcpy(out + have, ahead + first, n);
            first = (first + n) % kAhead;
            kept -= n;
            have += n;
        }
        return have;
    }
    /* More of the file behind what the decoder has not used. */
    bool more() {
        if (ended) return false;
        size_t rest = stream.next_frame ? static_cast<size_t>(stream.bufend - stream.next_frame) : 0u;
        if (rest) std::memmove(input, stream.next_frame, rest);
        const size_t got = take(input + rest, sizeof(input) - MAD_BUFFER_GUARD - rest);
        size_t size = rest + got;
        if (!got) {                                 /* the last frame is decoded only with empty bytes behind it */
            ended = true;
            std::memset(input + size, 0, MAD_BUFFER_GUARD);
            size += MAD_BUFFER_GUARD;
        }
        mad_stream_buffer(&stream, input, size);
        stream.error = MAD_ERROR_NONE;
        return true;
    }
    bool next() {
        for (;;) {
            if ((!stream.buffer || stream.error == MAD_ERROR_BUFLEN) && !more()) return false;
            if (!mad_frame_decode(&frame, &stream)) break;
            if (stream.error != MAD_ERROR_BUFLEN && !MAD_RECOVERABLE(stream.error)) return false;
        }
        mad_synth_frame(&synth, &frame);
        taken = 0;
        return true;
    }

public:
    /* The MP3 begins where the file stands now. */
    void open(FILE *f) {
        file = f;
        from = std::ftell(f);
        mad_stream_init(&stream);
        mad_frame_init(&frame);
        mad_synth_init(&synth);
        taken = 0;
        ended = dry = false;
        first = kept = 0;
    }
    /* One piece more of the file into what waits; false: there is no room or no file any more. */
    bool load() {
        if (dry || kAhead - kept < kPiece) return false;
        const size_t at = (first + kept) % kAhead, n = std::fread(ahead + at, 1, std::min(kPiece, kAhead - at), file);
        kept += n;
        dry = !n;
        return n != 0u;
    }
    bool rewind() {
        first = kept = 0;
        dry = false;
        mad_stream_finish(&stream);
        mad_stream_init(&stream);
        mad_frame_mute(&frame);
        mad_synth_mute(&synth);
        synth.pcm.length = 0;
        taken = 0;
        ended = false;
        return !std::fseek(file, from, SEEK_SET);
    }
    void close() {
        mad_synth_finish(&synth);
        mad_frame_finish(&frame);
        mad_stream_finish(&stream);
        file = nullptr;
    }
    /* Frames of two samples; fewer than count: the piece is over. */
    uint32_t read(int16_t *out, uint32_t count) {
        uint32_t have = 0;
        while (have < count) {
            if (taken >= synth.pcm.length && !next()) break;
            const unsigned right = synth.pcm.channels > 1u ? 1u : 0u;
            for (; taken < synth.pcm.length && have < count; ++taken, ++have) {
                out[have * 2u] = sample(synth.pcm.samples[0][taken]);
                out[have * 2u + 1u] = sample(synth.pcm.samples[right][taken]);
            }
        }
        return have;
    }
};
