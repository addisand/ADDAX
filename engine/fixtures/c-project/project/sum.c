/* Copyright (c) 2026 Andrew Addison. SPDX-License-Identifier: MIT */
#include "sum.h"
uint64_t addax_sum(const uint32_t *values, size_t count) {
    uint64_t total = 0;
    for (size_t i = 0; i < count; ++i) total += values[i];
    return total;
}
