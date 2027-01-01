/* Freestanding test ELF support only; the eventual 3DS app uses its libc. */
#include <stddef.h>

/* Newlib libm pow wrapper references errno even though verified finite,
 * supported PriceDigits never take its error branch. Test ELF only; the
 * eventual 3DS application supplies newlib's real per-thread errno. */
int *__errno(void)
{
    static int test_errno;
    return &test_errno;
}

void *memcpy(void *restrict destination, const void *restrict source, size_t count)
{
    unsigned char *out = destination;
    const unsigned char *in = source;
    for (size_t i = 0; i < count; ++i) out[i] = in[i];
    return destination;
}

void *memset(void *destination, int value, size_t count)
{
    unsigned char *out = destination;
    for (size_t i = 0; i < count; ++i) out[i] = (unsigned char)value;
    return destination;
}

int memcmp(const void *left, const void *right, size_t count)
{
    const unsigned char *a = left, *b = right;
    for (size_t i = 0; i < count; ++i)
        if (a[i] != b[i]) return a[i] < b[i] ? -1 : 1;
    return 0;
}

void *memmove(void *destination, const void *source, size_t count)
{
    unsigned char *out = destination;
    const unsigned char *in = source;
    if ((size_t)out < (size_t)in) {
        for (size_t i = 0; i < count; ++i) out[i] = in[i];
    } else {
        while (count) { --count; out[count] = in[count]; }
    }
    return destination;
}

void *memchr(const void *source, int value, size_t count)
{
    const unsigned char *in = source;
    for (size_t i = 0; i < count; ++i)
        if (in[i] == (unsigned char)value) return (void *)(in + i);
    return NULL;
}

char *strchr(const char *source, int value)
{
    do {
        if (*source == (char)value) return (char *)source;
    } while (*source++);
    return NULL;
}
