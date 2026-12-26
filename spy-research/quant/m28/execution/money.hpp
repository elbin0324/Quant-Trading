#pragma once
#include "prices.hpp"

namespace spy {
// Currency in USD. Round each settled cash component to the nearest cent.
inline double cents(double dollars) {
    return std::copysign(std::floor(std::abs(dollars) * 100. + .5 + eps)*.01, dollars);
}

struct Config {
    double cash, position_risk, daily_risk, floor, slip, stop_slip;
    double gross_limit, compound, participation, maintenance;
    int delay, fee, cutoff, long_only, mode, cooldown;
    explicit Config(const double *p)
        : cash(p[0]), position_risk(p[1]), daily_risk(p[2]), floor(p[3]), slip(p[4]),
          stop_slip(p[11]), gross_limit(p[12]), compound(p[13]),
          participation(p[14]), maintenance(p[15]),
          delay(int(p[5])), fee(int(p[6])), cutoff(int(p[7])), long_only(int(p[8])),
          mode(int(p[9])), cooldown(int(p[10])) {}

    double day_limit(double day_open) const {
        return compound ? cents(daily_risk * day_open / cash) : daily_risk;
    }
    double fees(int qty, double price, bool sale) const {
        if (fee == 0 || qty == 0) return 0.;
        const double value = qty * price;
        const double commission = fee == 1 ? std::max(1., .005 * qty)
                                           : std::max(.35, .0035 * qty);
        const double routes = fee == 2 ? .0032 * qty : 0.;
        const double regulatory = .000003 * qty + (sale ? .0002 * qty + .0000206 * value : 0.);
        return cents(std::min(.01 * value, commission) + routes + regulatory);
    }
    // Budget all planned tickets. A common protective stop may take fewer.
    // A single aggregate exit can occasionally cost a rounding cent more.
    double round_trip(int qty, double ref, int parts, int side) const {
        const int slice = qty / parts;
        const double open_price = ref + side * slip, close_price = ref - side * slip;
        const int tail = qty - (parts-1) * slice;
        return cents(fees(qty, open_price, side < 0) + cents(slip * qty) +
                     (parts-1) * (fees(slice, close_price, side > 0) + cents(slip * slice)) +
                     fees(tail, close_price, side > 0) + cents(slip * tail));
    }
};

struct Size {
    int qty = 0;
    double reserve = 0., ceiling = 0.;
};

// Fix quantity at the decision close. Allow 50bp gross headroom and a penny
// for rounding the initial trigger outward. Funding and limits never reset by year.
inline Size size_for(const Config& c, double equity, double pnl, double ref,
                     double risk, int parts, double weight, double notional_weight,
                     double shares_cap = 1e7) {
    Size result;
    const double one = c.compound ? cents(c.position_risk * equity / c.cash) : c.position_risk;
    const double budget = std::min({one * weight, c.day_limit(equity-pnl) + std::min(0., pnl),
                                    equity - c.floor});
    if (!(ref > c.slip && risk > 0. && budget > 0. && weight > 0. && weight <= 1.
          && notional_weight > 0. && notional_weight <= 1. &&
          std::isfinite(ref) && std::isfinite(risk))) return result;
    result.ceiling = equity * weight * notional_weight * c.gross_limit;
    const double worst = ref * 1.005 + c.slip;
    const double distance = risk + .01 + c.stop_slip;
    const int max_shares = int(std::min({1e7, shares_cap, result.ceiling / worst, budget / distance}));
    for (int q = max_shares; q >= parts; --q) {
        if (q * worst + c.fees(q, worst, true) > result.ceiling + eps) continue;
        const double reserve = cents(distance * q +
            std::max(c.round_trip(q, worst, parts, 1), c.round_trip(q, worst, parts, -1)));
        if (reserve <= budget + eps) {
            result.qty = q;
            result.reserve = reserve;
            break;
        }
    }
    return result;
}
} // namespace spy
