// Chronological fill simulator. One order can reserve the account at a time.
// Every access to a price is on or after the event which requested that price.
#include "money.hpp"
#include "sample.hpp"
#include <limits>

namespace {
using namespace spy;
constexpr double nan_value = std::numeric_limits<double>::quiet_NaN();

// These compact layouts are shared with replay.py.
enum Input { DAY, T, SIDE, RISK, HOLD, PARTS, FIRST, SECOND, THIRD, TRAIL, ACTIVATE, WEIGHT, REVIEW_AFTER, REVIEW_EXIT, CAP, N_IN };
enum Output {
    STATUS, CASH_BEFORE, DAY_BEFORE, QTY, RESERVE, BEGIN, ENTRY, END, REASON,
    GROSS, FRICTION, FEES, NET, EQUITY, FIRST_STOP, LAST_STOP, CHANGES, AMBIGUOUS,
    WICKS, LOW_MARK, HIGH_MARK, MARK_DD, EXIT_COUNT, DEADLINE, FLOOR_HIT, DAILY_HIT,
    GAP_AT, OVER_RISK, BEGIN_S, END_S, GAP_S, REVIEW_EVENT, MARGIN_HIT, N_OUT
};
enum Fill { WHEN, KIND, COUNT, REF, PRICE, GAIN, IMPACT, COST, CASHFLOW, PROTECTION, SECOND_IN_DAY, N_FILL };
enum Result {
    FILLED = 1, BUSY, SHORT_DISABLED, MISSING, LATE, FLOOR, UNFUNDED, CANCEL_GAP,
    EXCESS_GROSS, COOLDOWN, UNRESOLVED, FROZEN, LOSS_HALT
};
enum Action {
    NONE, OPEN, TARGET_1, TARGET_2, TARGET_3, STOP, TRAILING, TIME, CUTOFF,
    EXIT, TRIM, INTERRUPTION, NO_PRINT, REVIEW
};
enum Mode { STOP_FIRST, TARGET_FIRST, CLOSE_ONLY };

struct Position {
    const Config &c;
    const double *in;
    double *out, *fills;
    const int side, qty, parts;
    const double cash, today, entry;
    double stop;
    int remaining, leg = 0, pending_at = -1, pending = NONE, pending_leg = -1;
    double gross = 0., impact = 0., fees = 0., realized = 0.;
    double low = 0., high = 0., drawdown = 0., best = 0.;
    int clock_s = -1;
    int changes = 0, wicks = 0, ambiguous = 0;
    bool day_hit = false, floor_hit = false, margin_hit = false;

    Position(const Config& cfg, const double *plan, double *summary, double *ledger,
             double ref) : c(cfg), in(plan), out(summary), fills(ledger),
             side(int(in[SIDE])), qty(int(out[QTY])), parts(int(in[PARTS])),
             cash(out[CASH_BEFORE]), today(out[DAY_BEFORE]), entry(ref),
             stop(barrier(ref, in[RISK], -side)), remaining(qty) {
        out[STATUS] = FILLED;
        out[FIRST_STOP] = stop;
        out[ENTRY] = ref;
    }

    void mark(double price) {
        // Cash-equivalent liquidation at each observed open, closing mark or fill.
        // This path excludes unordered high/low excursions.
        const double value = cents(realized + cents((price-entry)*side*remaining) -
                                cents(c.slip*remaining) -
                                c.fees(remaining, price-side*c.slip, side > 0));
        high = std::max(high, value);
        low = std::min(low, value);
        drawdown = std::max(drawdown, high-value);
        day_hit |= today + value <= -c.day_limit(cash-today) + eps;
        floor_hit |= cash + value <= c.floor + eps;
        margin_hit |= c.maintenance > 0. && remaining > 0 &&
                      cash + value + eps < c.maintenance*remaining*price;
    }

    void settle(int t, double ref, int kind, bool all = true) {
        const bool opening = kind == OPEN;
        const int sign = opening ? side : -side;
        const int q = opening ? qty : (all || leg == parts-1 ? remaining : qty/parts);
        const bool adverse_exit = kind == STOP || kind == TRAILING || kind == INTERRUPTION;
        const double slip = c.slip + (adverse_exit ? c.stop_slip : 0.);
        const double price = ref + sign * slip;
        const double fee = c.fees(q, price, sign < 0);
        const double cost = cents(slip*q);
        const double pnl = opening ? 0. : cents((ref-entry)*side*q);
        const double delta = cents(pnl - cost - fee);
        double *f = fills + (opening ? 0 : leg + 1) * N_FILL;
        f[WHEN] = t; f[KIND] = kind; f[COUNT] = q;
        f[REF] = ref; f[PRICE] = price; f[GAIN] = pnl; f[IMPACT] = cost;
        f[COST] = fee; f[CASHFLOW] = delta; f[PROTECTION] = stop;
        if (clock_s >= 0) {
            f[SECOND_IN_DAY] = clock_s;
            if (!opening) out[END_S] = clock_s;
        }
        gross += pnl;
        impact += cost;
        fees += fee;
        realized = cents(realized + delta);
        // Test maintenance before reducing the position as well as on marks.
        // Use full pre-exit size. Subsequent funding halts on any breach.
        // No favorable forced-sale price is imputed to a breached account.
        if (!opening && c.maintenance > 0.) {
            const double before = cash + realized - delta + (ref-entry)*side*remaining
                                - cents(c.slip*remaining)
                                - c.fees(remaining,ref-side*c.slip,side>0);
            margin_hit |= before + eps < c.maintenance*remaining*ref;
        }
        if (!opening) {
            remaining -= q;
            ++leg;
            out[END] = t;
            out[REASON] = kind;
        }
        mark(ref);
    }

    int stop_kind() const { return changes > 0 ? TRAILING : STOP; }

    // For a favorable target, demand a full penny of trade-through. Never
    // credit extra price improvement beyond the trigger on a favorable gap.
    bool target_hit(double price) const {
        return remaining && leg < parts && in[FIRST + leg] > 0. &&
            reached(price, barrier(entry, in[FIRST + leg], side) + side*.01, side);
    }

    void execute_targets(int t, double price) {
        while (target_hit(price)) {
            settle(t, barrier(entry, in[FIRST + leg], side), TARGET_1 + leg, false);
        }
    }

    void pending_fill(int t, double price) {
        if (t != pending_at) return;
        const bool partial = pending == TRIM || (pending >= TARGET_1 && pending <= TARGET_3);
        // A trim instruction names the particular slice open at the decision.
        if (!partial || pending_leg == leg) settle(t, price, pending, !partial);
        pending_at = -1;
    }

    void decide(int t, double close, const double *control, double *amend) {
        const int due = t + c.delay;
        if (due >= int(out[DEADLINE])) return;
        best = std::max(best, (close-entry)*side);
        if (in[TRAIL] > 0. && (leg > 0 || best + eps >= in[ACTIVATE])) {
            const double lock = std::max(0., best-in[TRAIL]);
            // Use the closest valid cent at or beyond the intended lock.
            amend[due] = barrier(entry, lock, side);
        }
        const double custom = control[side > 0 ? 4 : 5];
        if (std::isfinite(custom) && custom > 0. && side*(close-custom) >= -eps) {
            const double level = barrier(custom, 0., -side);
            if (amend[due] == 0. || side*(level-amend[due]) > eps) amend[due] = level;
        }
        if (pending_at >= 0) return;
        // The review outcome is generated using later information. Do not
        // inspect it at the entry clock or before its own completed minute.
        const bool review = in[REVIEW_AFTER] > 0. && t == int(in[T]+in[REVIEW_AFTER]);
        if (review) out[REVIEW_EVENT] = in[REVIEW_EXIT];
        int action = NONE;
        if (c.mode == CLOSE_ONLY && reached(close, stop, -side)) action = stop_kind();
        else if (review && out[REVIEW_EVENT] == 1.) action = REVIEW;
        else if (control[side > 0 ? 0 : 1]) action = EXIT;
        else if (c.mode == CLOSE_ONLY && target_hit(close)) action = TARGET_1 + leg;
        else if (leg+1 < parts && control[side > 0 ? 2 : 3]) action = TRIM;
        if (action != NONE) {
            pending = action;
            pending_at = due;
            pending_leg = leg;
        }
    }

    void apply(int t, double level, double *log, int *nlog, int order) {
        if (level <= 0. || side*(level-stop) <= eps) return;
        stop = level;
        ++changes;
        double *a = log + 3 * (*nlog)++;
        a[0] = order;
        a[1] = t;
        a[2] = stop;
    }

    // Feed the same minute-based decisions and amendment latency through the
    // ordered SPY samples. Resting stop breaches receive the *sample*, never
    // a better price from interpolating through it. An observed hole locks the day.
    void replay_samples(View v, const double *controls, const Samples &s, int cursor,
                        double *log, int *nlog, int order) {
        const int begin = int(out[BEGIN]), deadline = int(out[DEADLINE]);
        out[GAP_AT] = -1;
        double amendments[minutes] = {};
        clock_s = s.sec[cursor];
        out[BEGIN_S] = clock_s;
        settle(begin, entry, OPEN);
        for (int t = begin; t <= deadline && remaining; ++t) {
            if (t < deadline && t*60 < s.gap) apply(t, amendments[t], log, nlog, order);
            while (cursor < s.n && s.sec[cursor] < 60*(t+1) &&
                   s.sec[cursor] < s.gap && remaining) {
                const double price = s.price[cursor];
                clock_s = s.sec[cursor++];
                if (t == deadline) {
                    settle(t, price, begin + int(in[HOLD]) > c.cutoff ? CUTOFF : TIME);
                    break;
                }
                if (c.mode != CLOSE_ONLY && reached(price, stop, -side)) {
                    settle(t, price, stop_kind());
                    break;
                }
                if (t == pending_at) pending_fill(t, price);
                if (remaining && c.mode != CLOSE_ONLY) execute_targets(t, price);
                if (remaining) mark(price);
            }
            if (!remaining) break;
            if (s.gap < 60*(t+1)) {
                out[GAP_AT] = s.gap/60;
                out[GAP_S] = s.gap;
                if (s.resume >= 0) {
                    clock_s = s.sec[s.resume];
                    settle(clock_s/60, s.price[s.resume], INTERRUPTION);
                } else {
                    out[STATUS] = UNRESOLVED;
                    out[REASON] = NO_PRINT;
                    out[END] = minutes;
                    out[END_S] = nan_value;
                }
                break;
            }
            if (t < deadline) decide(t, v[t][3], controls + 6*t, amendments);
        }
        finish();
    }

    void process(View v, const double *controls, int gap, double *log, int *nlog, int order) {
        const int begin = int(out[BEGIN]), deadline = int(out[DEADLINE]);
        out[GAP_AT] = -1;
        double amendments[minutes] = {};
        settle(begin, entry, OPEN);
        for (int t = begin; t <= deadline && remaining; ++t) {
            if (t == gap) {
                // No information from after a hole can improve a prior decision.
                out[GAP_AT] = t;
                int next = t+1;
                while (next < minutes && !v.good(next)) ++next;
                if (next < minutes) settle(next, v[next][0], INTERRUPTION);
                else {
                    out[STATUS] = UNRESOLVED;
                    out[REASON] = NO_PRINT;
                    out[END] = minutes; // No final recorded print this session.
                }
                break;
            }
            const double *b = v[t];
            if (t == deadline) {
                settle(t, b[0], begin + int(in[HOLD]) > c.cutoff ? CUTOFF : TIME);
                break;
            }
            apply(t, amendments[t], log, nlog, order);
            if (c.mode != CLOSE_ONLY && reached(b[0], stop, -side)) {
                settle(t, b[0], stop_kind());
                break;
            }
            if (t == pending_at) pending_fill(t, b[0]);
            if (!remaining) break;
            if (c.mode != CLOSE_ONLY) execute_targets(t, b[0]);
            if (!remaining) break;
            mark(b[0]);
            wicks += b[1] > std::max(b[0],b[3])*1.01 || b[2] < std::min(b[0],b[3])*.99;
            if (c.mode != CLOSE_ONLY) {
                const bool stopped = reached(adverse(b, side), stop, -side);
                const bool targeted = target_hit(favorable(b, side));
                if (stopped && targeted) ++ambiguous;
                if (targeted && (!stopped || c.mode == TARGET_FIRST))
                    execute_targets(t, favorable(b, side));
                if (stopped && remaining) settle(t, stop, stop_kind());
                if (!remaining) break;
            }
            if (c.maintenance > 0.) {
                const double price = adverse(b,side);
                const double worst = cash + realized + cents((price-entry)*side*remaining)
                                    - cents(c.slip*remaining)
                                    - c.fees(remaining,price-side*c.slip,side>0);
                margin_hit |= worst + eps < c.maintenance*remaining*price;
            }
            mark(b[3]);
            decide(t, b[3], controls + 6*t, amendments);
        }
        finish();
    }

    void finish() {
        out[LAST_STOP] = stop;
        out[CHANGES] = changes;
        out[AMBIGUOUS] = ambiguous;
        out[WICKS] = wicks;
        out[LOW_MARK] = cents(low);
        out[HIGH_MARK] = cents(high);
        out[MARK_DD] = cents(drawdown);
        out[EXIT_COUNT] = leg;
        out[FLOOR_HIT] = floor_hit;
        out[DAILY_HIT] = day_hit;
        out[MARGIN_HIT] = margin_hit;
        if (!remaining) {
            out[GROSS] = cents(gross);
            out[FRICTION] = cents(impact);
            out[FEES] = cents(fees);
            out[NET] = realized;
            out[EQUITY] = cents(cash+realized);
            out[OVER_RISK] = -realized > out[RESERVE] + eps;
        }
    }
};
} // anonymous namespace

extern "C" void account_v3(const double *settings, const double *bars, const unsigned char *valid,
                        const double *orders, int n, const double *controls,
                        double *rows, double *fills, double *log, int *nlog, int sampled,
                        const long long *offset, const int *sec, const double *price) {
    using namespace spy;
    const Config c(settings);
    double cash = c.cash, today = 0.;
    bool floor_halt = false, loss_halt = false, frozen = false;
    int day = -1, gap = minutes, free_at = -1, eligible = -1;
    Samples samples;
    *nlog = 0;
    for (int i = 0; i < n; ++i) {
        const double *in = orders + N_IN * i;
        double *out = rows + N_OUT * i;
        const int d = int(in[DAY]), t = int(in[T]), side = int(in[SIDE]);
        const View v = row(bars, valid, d);
        if (day != d) {
            day = d;
            gap = v.first_missing();
            if (sampled) samples.load(offset, sec, price, d, gap);
            today = 0.;
            free_at = eligible = -1;
            loss_halt = false;
        }
        // Earlier settlement has already been computed internally but cannot
        // appear on a rejected request until that settlement's clock.
        if (t < free_at) { out[STATUS] = BUSY; continue; }
        if (frozen) { out[STATUS] = FROZEN; continue; }
        out[CASH_BEFORE] = cash;
        out[DAY_BEFORE] = today;
        if (floor_halt) { out[STATUS] = FLOOR; continue; }
        if (loss_halt) { out[STATUS] = LOSS_HALT; continue; }
        if (t >= gap || (sampled && samples.gap < (t+1)*60)) { out[STATUS] = MISSING; continue; }
        if (t < eligible) { out[STATUS] = COOLDOWN; continue; }
        if (side < 0 && c.long_only) { out[STATUS] = SHORT_DISABLED; continue; }
        const int begin = t + c.delay;
        if (begin >= c.cutoff) { out[STATUS] = LATE; continue; }
        double shares_cap = 1e7;
        if (c.participation > 0.) {
            // Lagged liquidity proxy. Never use the later arrival-bar volume.
            const int first = std::max(0, t-4);
            double volume = 0.;
            for (int j = first; j <= t; ++j) {
                if (!(std::isfinite(v[j][4]) && v[j][4] >= 0.)) { volume = 0.; break; }
                volume += v[j][4];
            }
            shares_cap = std::floor(c.participation * volume / (t-first+1) + eps);
        }
        const Size size = size_for(c, cash, today, v[t][3], in[RISK], int(in[PARTS]), in[WEIGHT], in[CAP], shares_cap);
        if (!size.qty) { out[STATUS] = UNFUNDED; continue; }
        out[QTY] = size.qty;
        out[RESERVE] = size.reserve;
        out[BEGIN] = begin;
        out[DEADLINE] = std::min(begin + int(in[HOLD]), c.cutoff);
        int cursor = sampled ? samples.begin(60*begin) : 0;
        const bool cancelled = sampled ?
            cursor == samples.n || samples.sec[cursor] >= samples.gap ||
            samples.sec[cursor] > begin*60 + 6 : gap <= begin;
        if (cancelled) {
            out[STATUS] = CANCEL_GAP;
            free_at = sampled ? samples.gap / 60 : gap;
            continue;
        }
        const double entry = sampled ? samples.price[cursor] : v[begin][0];
        const double fill_price = entry + side*c.slip;
        if (fill_price <= 0. || size.qty*fill_price + c.fees(size.qty, fill_price, side < 0)
                                 > size.ceiling + eps) {
            out[STATUS] = EXCESS_GROSS;
            free_at = begin;
            continue;
        }
        Position p(c, in, out, fills + 4*N_FILL*i, entry);
        if (sampled)
            p.replay_samples(v, controls + 6*minutes*d, samples, cursor, log, nlog, i);
        else p.process(v, controls + 6*minutes*d, gap, log, nlog, i);
        free_at = int(out[END]);
        eligible = free_at + c.cooldown;
        if (out[STATUS] == UNRESOLVED) {
            frozen = true;
            continue;
        }
        cash = out[EQUITY];
        today = cents(today + out[NET]);
        floor_halt = p.floor_hit || p.margin_hit || cash <= c.floor + eps;
        loss_halt = p.day_hit || today <= -c.day_limit(cash-today) + eps;
    }
}

// Same fills, new management. Each path is independent and may overlap the
// next. Python seeds immutable fields from the original trade ledger.
extern "C" void matched_v3(const double *settings, const double *bars, const unsigned char *valid,
                        const double *orders, int n, const double *controls,
                        double *rows, double *fills, double *log, int *nlog, int sampled,
                        const long long *offset, const int *sec, const double *price) {
    using namespace spy;
    const Config c(settings);
    Samples samples;
    int previous = -1, gap = minutes;
    *nlog = 0;
    for (int i = 0; i < n; ++i) {
        const double *in = orders + N_IN * i;
        double *out = rows + N_OUT * i;
        const int d = int(in[DAY]), begin = int(out[BEGIN]);
        const View v = row(bars, valid, d);
        if (d != previous) {
            gap = v.first_missing();
            if (sampled) samples.load(offset, sec, price, d, gap);
            previous = d;
        }
        const int cursor = sampled ? samples.begin(begin*60) : 0;
        if (sampled ? cursor == samples.n || samples.sec[cursor] >= samples.gap ||
                      samples.sec[cursor] != out[BEGIN_S] ||
                      std::abs(samples.price[cursor]-out[ENTRY]) > eps
                    : begin >= gap || std::abs(v[begin][0]-out[ENTRY]) > eps) continue;
        out[DEADLINE] = std::min(begin + int(in[HOLD]), c.cutoff);
        Position p(c, in, out, fills + 4*N_FILL*i, out[ENTRY]);
        if (sampled)
            p.replay_samples(v, controls + 6*minutes*d, samples, cursor, log, nlog, i);
        else p.process(v, controls + 6*minutes*d, gap, log, nlog, i);
    }
}

extern "C" void execution_layout(int *out) {
    out[0] = N_IN;
    out[1] = N_OUT;
    out[2] = N_FILL;
    out[3] = 6;  // controls
    out[4] = 16; // configuration
}
