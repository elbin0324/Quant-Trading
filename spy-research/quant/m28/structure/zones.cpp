// Minute-by-minute SPY zones. No execution or outcome information enters this file.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <limits>

namespace {
using std::abs;
using std::max;
using std::min;
constexpr int minutes = 390;
constexpr double eps = 1.e-8;
enum Source { prior_high=1, prior_low, prior_close, opening_high, opening_low,
              swing_high, swing_low, daily20, daily50, daily200, pre_high, pre_low };
enum Family { previous=1, settlement=2, opening=4, swing=8, average=16, premarket=32 };
enum Status { idle, pending, rejected, broken, held, failed };
enum Record { publication=1, merged, arrival, departure, skipped };
enum Feature {
    room, defense, memory, fatigue, rejection, acceptance, pullback, breakout, retest,
    interaction, contact, strength, freshness, repeat, cluster,
    support, resistance, pivot, direction, tests, status, anchor_id, atr, width, source,
    families, age, approach, duration, prior_quality, prior_move, prior_duration, prior_shape,
    prior_activity, prior_body, adverse, push, activity, event_age, prior_status, prior_trend,
    support_width, resistance_width, n_features
};
constexpr int log_columns=29;
int sign(double n) { return (n > 0) - (n < 0); }
int votes(int n) {
    int count=0;
    for (; n; n &= n-1) ++count;
    return count;
}
double unit(double n) { return std::clamp(n,0.,1.); }
double half_width(double scale) { return max(.01,.35*scale); }

struct Bar {
    double o,h,l,c,v;
    explicit Bar(const double *x): o(x[0]), h(x[1]), l(x[2]), c(x[3]), v(x[4]) {
        // Only for constructing the map. Never substitute these for execution prices.
        if (h>max(o,c)*1.01) h=max(o,c);
        if (l<min(o,c)*.99) l=min(o,c);
    }
};

// A reaction is copied into history only at the next arrival. Peak uses closes
// after departure and strictly before the next arrival. No intrabar path is inferred.
struct Response {
    int start=-1, end=-1, code=idle, side=0, outcome=0, tests_before=0, defenses=0;
    double open=0, high=0, low=0, last=0, volume=0, relative=0, speed=0;
    double shape=0, body=0, quality=0, penetration=0, peak=0;
    bool defended() const { return code==rejected || code==held; }
    int length() const { return code==idle ? 0 : end-start+1; }
    double evidence() const {
        return code<rejected ? 0 : .70*quality + .30*unit((peak-1)/2);
    }
    void observe(int t, const Bar &b, double rel, double center, double separation) {
        if (t==start) { open=b.o; high=b.h; low=b.l; }
        high=max(high,b.h);
        low=min(low,b.l);
        last=b.c;
        end=t;
        volume+=b.v;
        relative+=(rel-relative)/length();
        penetration=max(0.,side*(center-(side==1?low:high)))/separation;
        const double range=max(.01,high-low);
        shape=(2.*last-high-low)/range;
        body=(last-open)/range;
        speed=1./std::sqrt(length());
        const int d=sign(last-center);
        quality=.30*speed + .25*unit(.5+.5*d*shape) + .20*unit(.5+.5*d*body)
              + .15*unit(relative/2) + .10*unit(abs(last-center)/separation);
    }
};

struct Zone;
struct Log {
    double *data;
    int capacity, rows=0, day=0;
    void record(int t, Record action, const Zone &z, int member=0, double candidate=0.,
                double candidate_radius=0.);
};

struct Zone {
    int born=-1, primary=0, mask=0, armed=0, flip=0, resolved=0, streak=0, accepted=0;
    double price=0, radius=0, separation=0;
    Response current, previous_test, earlier;
    int id() const { return (born+2)*16+primary; }
    int position(double c) const {
        return abs(c-price)+eps>=separation ? sign(c-price) : 0;
    }
    double quality_change() const {
        if (!previous_test.defended() || !earlier.defended()
                || previous_test.side!=earlier.side) return 0.;
        return previous_test.evidence()-earlier.evidence();
    }
    void step(const Bar &b, int t, double rel, Log &log) {
        int side=position(b.c);
        if (!armed) {
            // Forming a swing or moving away from a new level cannot be its first test.
            armed=side;
            return;
        }
        if (current.code!=pending) {
            if (armed*(b.o-price) < -radius-eps) {
                // No observed approach across the band. Reset the role, retain the tally.
                log.record(t,skipped,*this);
                armed=side;
                flip=streak=accepted=0;
                current=previous_test=earlier=Response{};
                return;
            }
            if (b.l>price+radius+eps || b.h<price-radius-eps) {
                if (current.outcome)
                    current.peak=max(current.peak,current.outcome*(b.c-price)/separation);
                if (flip && flip*(b.c-price)>radius) ++accepted;
                return;
            }
            earlier=previous_test;
            previous_test=current;
            current=Response{};
            current.code=pending;
            current.side=armed;
            current.start=t;
            current.tests_before=resolved;
            current.defenses=streak;
        }
        current.observe(t,b,rel,price,separation);
        if (t==current.start) log.record(t,arrival,*this);
        if (!side) return;
        const bool retesting=flip==armed;
        if (side==armed) {
            current.code=retesting ? held : rejected;
            ++streak;
            flip=accepted=0;
        } else {
            current.code=retesting ? failed : broken;
            streak=0;
            flip=side;
            accepted=1;
        }
        current.outcome=side;
        current.peak=abs(b.c-price)/separation;
        ++resolved;
        armed=side;
        log.record(t,departure,*this);
    }
};

void Log::record(int t, Record action, const Zone &z, int member, double candidate,
                 double candidate_radius) {
    if (data && rows<capacity) {
        const auto &x=z.current;
        const auto &p=z.previous_test;
        const double row[]={double(day),double(t),double(action),double(z.id()),
            double(z.primary),double(member),double(z.mask),z.price,z.radius,z.separation,
            double(z.resolved),double(x.code),double(x.side),double(x.outcome),
            double(x.start),double(x.end),x.open,x.high,x.low,x.last,x.volume,x.relative,
            x.penetration,x.quality,p.evidence(),p.peak,z.quality_change(),candidate,
            candidate_radius};
        static_assert(sizeof(row)/sizeof(double)==log_columns);
        std::copy_n(row,log_columns,data+std::size_t(rows)*log_columns);
    }
    ++rows;
}

struct Map {
    // At most one swing each minute, two opening references and eight prior levels.
    std::array<Zone,minutes+10> zones{};
    int count=0;
    double shift;
    Log &log;
    Map(double displacement, Log &ledger):shift(displacement),log(ledger) {}
    void publish(int t, int src, int family, double nominal, double scale, double c) {
        const double p=nominal+shift*scale;
        const double w=half_width(scale);
        if (!(p>w)) return;
        int k=-1;
        for (int i=0; i<count; ++i) {
            const double gap=abs(p-zones[i].price);
            if (gap<=zones[i].radius+w+eps && (k<0 || gap<abs(p-zones[k].price)))
                k=i;
        }
        if (k>=0) {
            // Older center, clocks and radius stay fixed. A merged anchor gets no extra test.
            zones[k].mask|=family;
            log.record(t,merged,zones[k],src,p,w);
            return;
        }
        auto &z=zones[count++];
        z.price=p;
        z.radius=w;
        z.separation=1.5*scale;
        z.born=t;
        z.primary=src;
        z.mask=family;
        z.armed=t<0 ? 0 : z.position(c);
        log.record(t,publication,z,src,p,w);
    }

    void snapshot(float *out, std::size_t stride, int t, double c, double scale,
                  const double *cum, bool equal_quality) const {
        auto set=[&](Feature key,double value) { out[stride*key]=float(value); };
        set(atr,scale);
        double above=0, below=0, best=-1, up=0, down=0, recency=0, prox=0;
        const Zone *focus=nullptr;
        int chosen_mask=0;
        for (int i=0; i<count; ++i) {
            const auto &z=zones[i];
            int mask=z.mask;
            // Only lagged, fully formed intraday averages count. The entire MA family gets one vote.
            for (int length : {20,50,200}) {
                if (t>=length && abs((cum[t]-cum[t-length])/length-z.price)<=z.radius+eps)
                    mask|=average;
            }
            const double delta=z.price-c;
            const double near=std::exp(-abs(delta)/(2*scale));
            const double recent=z.current.code ? std::exp((z.current.end-t)/6.) : 0.;
            const double importance=1+.12*(votes(mask)-1);
            const double defended=z.current.defended()
                ? (equal_quality ? .5 : z.current.evidence()) : 0.;
            const double weight=near*importance*(.5+.5*defended);
            if (delta>z.radius+eps) {
                if (!above || z.price<above) {
                    above=z.price;
                    set(resistance_width,z.radius);
                }
                up=max(up,weight);
            } else if (-delta>z.radius+eps) {
                if (!below || z.price>below) {
                    below=z.price;
                    set(support_width,z.radius);
                }
                down=max(down,weight);
            }
            const double score=(near+recent)*importance;
            if (score>best) {
                best=score;
                focus=&z;
                chosen_mask=mask;
                prox=near;
                recency=recent;
            }
        }
        if (!focus) return;
        const auto &z=*focus;
        const auto &r=z.current;
        const auto &p=z.previous_test;
        const double up_space=above ? unit((above-c)/(6*scale)) : 1.;
        const double down_space=below ? unit((c-below)/(6*scale)) : 1.;
        const double dx=(c-z.price)/z.separation;
        const double past=r.defenses && p.defended()
            ? (equal_quality ? .5 : p.evidence())*std::exp((p.end-t)/90.) : 0.;
        const double change=equal_quality ? 0. : z.quality_change();
        const double response=recency*r.quality*(r.code==pending ? std::clamp(dx,-1.,1.)
                                                               : r.outcome);
        const bool bounce=r.code==pending ? dx*r.side>=0 : r.defended();
        const double far=z.flip*dx;
        set(room,up_space-down_space);
        set(defense,down-up);
        set(memory,r.side*past*prox);
        set(fatigue,-r.side*max(0.,-change)*prox);
        set(rejection,bounce ? response : 0.);
        set(breakout,bounce ? 0. : response);
        set(retest,r.code==held || r.code==failed ? response : 0.);
        set(interaction,response*past);
        if (z.flip && far>0) {
            const auto &breach=r.code==pending ? p : r;
            const double watch=std::exp((breach.end-t)/30.);
            set(acceptance,z.flip*watch*unit(z.accepted/3.)*unit(far));
            set(pullback,z.flip*watch*unit(1.-far/max(1.,breach.peak)));
        }
        set(contact,prox);
        set(strength,r.quality);
        set(freshness,recency);
        set(repeat,unit(r.tests_before/4.));
        set(cluster,unit((votes(chosen_mask)-1)/3.));
        set(support,below);
        set(resistance,above);
        set(pivot,z.price);
        set(direction,r.outcome);
        set(tests,r.tests_before);
        set(status,r.code);
        set(anchor_id,z.id());
        set(width,z.radius);
        set(source,z.primary);
        set(families,chosen_mask);
        set(age,t-z.born);
        set(approach,r.side);
        set(duration,r.length());
        set(prior_quality,p.evidence());
        set(prior_move,p.peak);
        set(prior_duration,p.length());
        set(prior_shape,p.shape);
        set(prior_activity,p.relative);
        set(prior_body,p.body);
        set(adverse,r.penetration);
        set(push,r.shape);
        set(activity,r.relative);
        set(event_age,r.code ? t-r.end : -1);
        set(prior_status,p.code);
        set(prior_trend,change);
    }
};

struct Swing {
    int leg=0;
    double h=0, l=0, high_scale=0, low_scale=0;
    void step(Map &map, int t, double c, double scale) {
        if (!t || c>h) { h=c; high_scale=scale; }
        if (!t || c<l) { l=c; low_scale=scale; }
        if (leg>=0 && h-c+eps>=2.5*high_scale) {
            map.publish(t,swing_high,swing,h,high_scale,c);
            leg=-1;
            l=c;
            low_scale=scale;
        } else if (leg<=0 && c-l+eps>=2.5*low_scale) {
            map.publish(t,swing_low,swing,l,low_scale,c);
            leg=1;
            h=c;
            high_scale=scale;
        }
    }
};
}  // namespace

extern "C" int zones(int n, const double *bars, const std::uint8_t *valid,
                     const double *prior, const std::uint8_t *carry, double shift,
                     float *out, int columns, double *trace, int capacity, int log_width,
                     int equal_quality) {
    if (columns!=n_features || log_width!=log_columns) return -1;
    Log log{trace,capacity};
    const auto stride=std::size_t(n)*minutes;
    double prior_h=0, prior_l=0, prior_c=0, prior_scale=0;
    for (int day=0; day<n; ++day) {
        log.day=day;
        Map map(shift,log);
        Swing swings;
        const std::size_t start=std::size_t(day)*minutes;
        const bool history=day && carry[day] && prior_scale>0;
        if (history) {
            map.publish(-1,prior_high,previous,prior_h,prior_scale,0.);
            map.publish(-1,prior_low,previous,prior_l,prior_scale,0.);
            map.publish(-1,prior_close,settlement,prior_c,prior_scale,0.);
        }
        if (!valid[start]) { prior_scale=0; continue; }
        const double base=history ? prior_scale : max(.03,.0005*bars[5*start]);
        for (int i=0; i<5; ++i) {
            const double level=prior[5*day+i];
            if (std::isfinite(level) && level>0)
                map.publish(-1,daily20+i,i<3 ? average : premarket,level,
                            history ? prior_scale : max(.03,.0005*level),0.);
        }
        double scale=base, h=0, l=std::numeric_limits<double>::max(), last=0, sum=0;
        double cum[minutes+1]{}, volume[minutes+1]{};
        prior_scale=0;
        for (int t=0; t<minutes && valid[start+t]; ++t) {
            const Bar b(bars+5*(start+t));
            const double tr=t ? max(b.h,last)-min(b.l,last) : b.h-b.l;
            const double clipped=min(tr,4*scale);
            // Tomorrow's scale depends on this session alone. A local replay
            // therefore needs just one earlier session and its daily inputs.
            sum+=min(tr,.005*b.c);
            scale=max(.03,scale+.1*(clipped-scale));
            const int window=min(t,20);
            const double rel=window ? min(4.,b.v*window/(volume[t]-volume[t-window])) : 1.;
            for (int k=0; k<map.count; ++k) map.zones[k].step(b,t,rel,log);
            h=max(h,b.h);
            l=min(l,b.l);
            if (t==14) {
                map.publish(t,opening_high,opening,h,scale,b.c);
                map.publish(t,opening_low,opening,l,scale,b.c);
            }
            swings.step(map,t,b.c,scale);
            if (out) map.snapshot(out+start+t,stride,t,b.c,scale,cum,equal_quality!=0);
            last=b.c;
            cum[t+1]=cum[t]+b.c;
            volume[t+1]=volume[t]+b.v;
            if (t==minutes-1) {
                prior_h=h;
                prior_l=l;
                prior_c=b.c;
                prior_scale=max(.03,sum/minutes);
            }
        }
    }
    return log.rows;
}
