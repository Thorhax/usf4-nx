#pragma once
#include_next <malloc.h>
#include <cstddef>
static inline size_t malloc_usable_size(void *) { return 0; }
static inline void *aligned_alloc(size_t a, size_t n) { return _aligned_malloc(n, a); }
