// Independent hypothetical, one-stop paths. No account, sizing, costs or targets.
#include "prices.hpp"

namespace {
using namespace spy;
void single(View v, int side, int begin, int end, int gap, double r, double *out) {
    const double entry = v[begin][0];
    const double stop = barrier(entry, r, -side);
    double peak = 0., trough = 0.;
    for (int t = begin; t <= end && t < gap; ++t) {
        const double *b = v[t];
        const double open = (b[0] - entry) * side;
        peak = std::max(peak, open);
        if (t == end || reached(b[0], stop, -side)) {
            out[0] = open;
            out[1] = peak;
            out[2] = std::min(trough, open);
            out[3] = t;
            return;
        }
        if (reached(adverse(b, side), stop, -side)) {
            // Within a stop bar only its open is known to precede the stop.
            out[0] = out[2] = (stop - entry) * side;
            out[1] = peak;
            out[3] = t;
            return;
        }
        peak = std::max(peak, (favorable(b, side) - entry) * side);
        trough = std::min(trough, (adverse(b, side) - entry) * side);
    }
    // Any interrupted path through the actual exit remains NaN.
}
}

extern "C" void labels(const double *bars, const unsigned char *valid, int days,
                       const int *times, int nt, const double *risk, int hold,
                       int delay, int cutoff, double *out) {
    using namespace spy;
    for (int d = 0; d < days; ++d) {
        const View v = row(bars, valid, d);
        const int gap = v.first_missing();
        for (int i = 0; i < nt; ++i) {
            const long long j = static_cast<long long>(d)*nt + i;
            const int begin = times[i] + delay, end = std::min(cutoff, begin + hold);
            if (begin >= end || begin >= gap || !std::isfinite(risk[j]) || risk[j] <= 0.) continue;
            double *a = out + 9*j;
            a[0] = v[begin][0];
            single(v, +1, begin, end, gap, risk[j], a + 1);
            single(v, -1, begin, end, gap, risk[j], a + 5);
        }
    }
}
