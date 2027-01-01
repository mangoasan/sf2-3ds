#pragma once
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <memory>
#include <new>
#include <lzma.h>
#include <zlib.h>

/* A file of the game that tools/sf2_packed_files.py made smaller without losing a bit: "SF2Z", version, bytes of the whole file, bytes of a
 * block (u32), the end of every packed block (u32), the blocks. A block is a raw LZMA2 stream with a dictionary of one block (version 2,
 * blocks of 256 KiB) or a zlib stream (version 1, 64 KiB), or the plain bytes when those are not longer.
 * open() gives a usual FILE of the whole bytes, so that nobody who reads the files has to know. */
class PackedFile {
    FILE *file = nullptr;
    uint32_t version = 0, kBlock = 0;
    uint32_t size = 0, count = 0, at = 0, held = UINT32_MAX;
    std::unique_ptr<uint32_t[]> ends;
    std::unique_ptr<uint8_t[]> packed, plain;

    uint32_t length(uint32_t block) const { return block + 1u < count ? kBlock : size - block * kBlock; }
    bool take(uint32_t block) {
        if (block == held) return true;
        held = UINT32_MAX;
        const uint32_t from = block ? ends[block - 1u] : 0u, bytes = ends[block] - from, whole = length(block);
        /* The blocks are mostly read one after another: then the file stands at the right place. */
        const long place = static_cast<long>(16u + 4u * count + from);
        if (std::ftell(file) != place && std::fseek(file, place, SEEK_SET)) return false;
        if (bytes == whole) {
            if (std::fread(plain.get(), 1, bytes, file) != bytes) return false;
        } else if (std::fread(packed.get(), 1, bytes, file) != bytes) {
            return false;
        } else if (version == 1u) {
            uLongf made = whole;
            if (uncompress(plain.get(), &made, packed.get(), bytes) != Z_OK || made != whole) return false;
        } else {
            lzma_options_lzma options;
            if (lzma_lzma_preset(&options, 6u)) return false;
            options.dict_size = kBlock;
            const lzma_filter filters[2] = {{LZMA_FILTER_LZMA2, &options}, {LZMA_VLI_UNKNOWN, nullptr}};
            size_t in = 0, made = 0;
            if (lzma_raw_buffer_decode(filters, nullptr, packed.get(), &in, bytes, plain.get(), &made, whole) != LZMA_OK || made != whole || in != bytes) return false;
        }
        held = block;
        return true;
    }
    bool begin(FILE *f) {
        uint32_t head[3];
        if (std::fread(head, 4, 3, f) != 3u || !head[1] || head[1] > 64u * 1024u * 1024u) return false;
        if (!((head[0] == 1u && head[2] == 64u * 1024u) || (head[0] == 2u && head[2] == 256u * 1024u))) return false;
        version = head[0];
        kBlock = head[2];
        size = head[1];
        count = (size + kBlock - 1u) / kBlock;
        ends.reset(new (std::nothrow) uint32_t[count]);
        packed.reset(new (std::nothrow) uint8_t[kBlock]);
        plain.reset(new (std::nothrow) uint8_t[kBlock]);
        if (!ends || !packed || !plain || std::fread(ends.get(), 4, count, f) != count) return false;
        for (uint32_t i = 0, last = 0; i < count; last = ends[i++]) if (ends[i] <= last || ends[i] - last > length(i)) return false;
        file = f;
        return true;
    }

    static int read(void *cookie, char *out, _READ_WRITE_BUFSIZE_TYPE size) {
        auto &p = *static_cast<PackedFile *>(cookie);
        const int want = static_cast<int>(size);
        int have = 0;
        while (have < want && p.at < p.size) {
            const uint32_t block = p.at / p.kBlock, inside = p.at % p.kBlock, n = std::min<uint32_t>(p.length(block) - inside, static_cast<uint32_t>(want - have));
            if (!p.take(block)) return -1;
            std::memcpy(out + have, p.plain.get() + inside, n);
            have += static_cast<int>(n);
            p.at += n;
        }
        return have;
    }
    static fpos_t seek(void *cookie, fpos_t offset, int whence) {
        auto &p = *static_cast<PackedFile *>(cookie);
        const int64_t to = static_cast<int64_t>(offset) + (whence == SEEK_SET ? 0 : whence == SEEK_CUR ? p.at : p.size);
        if (to < 0 || to > p.size) return -1;
        p.at = static_cast<uint32_t>(to);
        return static_cast<fpos_t>(to);
    }
    static int close(void *cookie) {
        auto *p = static_cast<PackedFile *>(cookie);
        std::fclose(p->file);
        delete p;
        return 0;
    }

public:
    /* f is taken over: the file itself when it is not packed, nullptr (and f is closed) when it is damaged. */
    static FILE *open(FILE *f) {
        char mark[4];
        if (std::fread(mark, 1, 4, f) != 4u || std::memcmp(mark, "SF2Z", 4)) {
            std::rewind(f);
            return f;
        }
        auto *p = new (std::nothrow) PackedFile;
        if (p && p->begin(f))
            if (FILE *whole = funopen(p, read, nullptr, seek, close)) {
                std::setvbuf(whole, nullptr, _IONBF, 0);    /* the block is the buffer */
                return whole;
            }
        delete p;
        std::fclose(f);
        return nullptr;
    }
};
