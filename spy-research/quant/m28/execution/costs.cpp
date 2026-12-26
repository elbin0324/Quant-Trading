#include "money.hpp"

extern "C" void costs_v2(const double *settings, int n, const double *price,
                      const double *risk, const double *weight, const double *cap, int parts,
                      double *out) {
    using namespace spy;
    const Config c(settings);
    for (int i = 0; i < n; ++i) {
        const int q = size_for(c, c.cash, 0., price[i], risk[i], parts, weight[i], cap[i]).qty;
        if (q > 0) {
            out[i] = std::max(c.round_trip(q, price[i], parts, 1),
                              c.round_trip(q, price[i], parts, -1)) / q;
        }
    }
}
