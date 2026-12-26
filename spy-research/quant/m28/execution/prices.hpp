// Shared one-minute SPY price rules. Prices are unscaled USD/share.
#pragma once
#include <algorithm>
#include <cmath>

namespace spy {
constexpr int minutes = 390;
constexpr double eps = 1e-8;

// Absolute protective and target triggers round away from entry to a penny.
// The small tolerance prevents an exact cent changing due to FP arithmetic.
inline double barrier(double entry, double distance, int direction) {
    const double cent = (entry + direction * distance) * 100.;
    return (direction > 0 ? std::ceil(cent - eps) : std::floor(cent + eps)) * .01;
}

struct View {
    const double *bars;
    const unsigned char *valid;
    const double *operator[](int minute) const { return bars + 5 * minute; }
    bool good(int t) const {
        if (!valid[t]) return false;
        const double *b = (*this)[t];
        return std::isfinite(b[0]) && std::isfinite(b[1]) && std::isfinite(b[2]) &&
               std::isfinite(b[3]) && b[2] > 0. && b[2] <= std::min(b[0], b[3]) &&
               b[1] >= std::max(b[0], b[3]);
    }
    int first_missing() const {
        int t = 0;
        while (t < minutes && good(t)) ++t;
        return t;
    }
};

inline View row(const double *bars, const unsigned char *valid, long long d) {
    return {bars + d * minutes * 5, valid + d * minutes};
}

inline bool reached(double price, double trigger, int direction) {
    return direction * (price - trigger) >= -eps;
}

inline double adverse(const double *bar, int side) { return bar[side > 0 ? 2 : 1]; }
inline double favorable(const double *bar, int side) { return bar[side > 0 ? 1 : 2]; }
} // namespace spy
