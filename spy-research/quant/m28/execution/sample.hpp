#pragma once
#include "prices.hpp"

namespace spy {
// An independent sampled-price tape for the same instrument and trading day.
// All seconds are from 09:30:00 ET. No interpolation or endpoint substitution.
struct Samples {
    constexpr static int finish = minutes * 60;
    const int *sec = nullptr;
    const double *price = nullptr;
    int n = 0, gap = finish, resume = -1;
    int begin(int s) const { return int(std::lower_bound(sec, sec+n, s) - sec); }

    void load(const long long *offset, const int *seconds, const double *prices,
              int d, int bar_gap) {
        sec = seconds + offset[d];
        price = prices + offset[d];
        n = int(offset[d+1]-offset[d]);
        gap = finish;
        resume = -1;
        if (!n) {
            gap = 0;
            return;
        }
        int changed = sec[0], previous = 0;
        for (int k = 0; k <= n; ++k) {
            const int s = k == n ? finish : sec[k];
            const bool moved = k && k < n && price[k] != price[k-1];
            const int stale = changed + 60;
            const int missing = previous + 7;
            const int invalid = (bar_gap + 1) * 60; // only known after the minute
            const int bad = std::min({missing, stale, invalid});
            if (bad < finish && (s > bad || (s == bad && (!moved || bad != stale ||
                                                          bad == missing || bad == invalid)))) {
                gap = bad;
                // An old repeated snapshot during a market halt is not a fill.
                if (stale <= s && k) {
                    const double last = price[k-1];
                    while (k < n && price[k] == last) ++k;
                }
                if (k < n) resume = k;
                break;
            }
            if (moved) changed = s;
            previous = s;
        }
    }
};
} // namespace spy
