/* Bounded libc heap for isolated ARM11 ELF only. Real 3DS uses SDK libc. */
#include <stddef.h>
#include <stdint.h>
#include <reent.h>
#include <sys/stat.h>
#include <sys/types.h>

struct _reent *__getreent(void)
{
    static struct _reent state;
    static int initialized;
    if (!initialized) { _REENT_INIT_PTR(&state); initialized = 1; }
    return &state;
}

/* The test machine has one thread; no operating-system locks or files. */
void __libc_lock_acquire_recursive(_LOCK_RECURSIVE_T *lock) { (void)lock; }
void __libc_lock_release_recursive(_LOCK_RECURSIVE_T *lock) { (void)lock; }

void *_sbrk(ptrdiff_t increment)
{
    static unsigned char arena[1024 * 1024];
    static size_t used;
    if (increment < 0 || (size_t)increment > sizeof arena - used) return (void *)(intptr_t)-1;
    void *result = arena + used;
    used += (size_t)increment;
    return result;
}

void *_sbrk_r(struct _reent *state, ptrdiff_t increment)
{
    (void)state;
    return _sbrk(increment);
}

/* Any actual I/O/signal path is outside this numerical ELF and traps. */
int _close_r(struct _reent *r, int fd) { (void)r; (void)fd; __builtin_trap(); }
int _isatty_r(struct _reent *r, int fd) { (void)r; (void)fd; __builtin_trap(); }
int _fstat_r(struct _reent *r, int fd, struct stat *s) { (void)r; (void)fd; (void)s; __builtin_trap(); }
_ssize_t _read_r(struct _reent *r, int fd, void *p, size_t n)
{ (void)r; (void)fd; (void)p; (void)n; __builtin_trap(); }
_ssize_t _write_r(struct _reent *r, int fd, const void *p, size_t n)
{ (void)r; (void)fd; (void)p; (void)n; __builtin_trap(); }
_off_t _lseek_r(struct _reent *r, int fd, _off_t offset, int mode)
{ (void)r; (void)fd; (void)offset; (void)mode; __builtin_trap(); }
int _kill_r(struct _reent *r, int pid, int signal)
{ (void)r; (void)pid; (void)signal; __builtin_trap(); }
int _getpid_r(struct _reent *r) { (void)r; __builtin_trap(); }
