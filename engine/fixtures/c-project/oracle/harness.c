/* Copyright (c) 2026 Andrew Addison. SPDX-License-Identifier: MIT
 * Synthetic workflow fixture, not a representative performance benchmark. */
#define _POSIX_C_SOURCE 200809L
#include "sum.h"
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

static uint64_t random_state = UINT64_C(0x194f35a97018d2cb);
static uint32_t next_value(void) {
    random_state ^= random_state << 13;
    random_state ^= random_state >> 7;
    random_state ^= random_state << 17;
    return (uint32_t)random_state;
}

int main(void) {
    uint32_t values[4096];
    for (size_t i = 0; i < 4096; ++i) values[i] = next_value();
#ifdef TEST_MODE
    for (size_t n = 0; n <= 4096; ++n) {
        uint64_t reference = 0;
        for (size_t i = 0; i < n; ++i) reference += values[i];
        uint64_t actual = addax_sum(values, n);
        if (actual != reference) return 2;
    }
    puts("{\"oracle\":\"pass\",\"length_cases\":4097}");
#else
    struct timespec start, finish;
    uint64_t checksum = 0;
    if (clock_gettime(CLOCK_MONOTONIC, &start) != 0) return 3;
    for (size_t round = 0; round < 50000; ++round) {
        __asm__ __volatile__("" ::: "memory");
        checksum ^= addax_sum(values, 4096) + round;
    }
    if (clock_gettime(CLOCK_MONOTONIC, &finish) != 0) return 3;
    double seconds = (double)(finish.tv_sec-start.tv_sec) + (double)(finish.tv_nsec-start.tv_nsec)/1e9;
    printf("{\"checksum\":%" PRIu64 ",\"work_units\":204800000,\"kernel_seconds\":%.9f}\n", checksum, seconds);
#endif
    return 0;
}
