"""Bound the ES−MES contribution at pre-existing V15 pilot level visits."""

from collections import Counter

HORIZON = 600
CASES = {"normal": (6, 372), "stress": (12, 622)}
FEES = dict(CASES.values())  # cents
TICK = 125
STATUS = ("paired", "es_missing", "mes_missing")
FIELDS = (
    "date",
    "s",
    "d",
    "delay",
    "entry_s",
    "exit_s",
    "entry_status",
    "exit_status",
    "entry_basis_ticks",
    "exit_basis_ticks",
    "es_move_ticks",
    "mes_move_ticks",
    "es_gross",
    "mes_gross",
    "basis_gross",
    "basis_ceiling",
    "fee",
    "net_ceiling",
)


def endpoint(tape, second):
    """Tape maps exact ES bar-end seconds to (ES ticks, MES ticks or None)."""
    if second not in tape:
        return "es_missing", None
    es, mes = tape[second]
    if mes is None:
        return "mes_missing", None
    return "paired", es - mes


def measure(tape, date, s, d, delay):
    if d not in (-1, 1) or delay not in FEES or s not in tape:
        raise ValueError("Invalid pilot contact or delay")
    i, j = s + delay, s + HORIZON
    si, bi = endpoint(tape, i)
    sj, bj = endpoint(tape, j)
    es = mes = None
    if si == sj == "paired":
        es = tape[j][0] - tape[i][0]
        mes = tape[j][1] - tape[i][1]
    return record(date, s, d, delay, si, sj, bi, bj, es, mes)


def record(date, s, d, delay, si, sj, bi, bj, es, mes):
    """Use only signed price differences for the public calculation."""
    if d not in (-1, 1) or delay not in FEES or s < 1 or s + HORIZON > 82800:
        raise ValueError("Invalid event")
    for status, basis in ((si, bi), (sj, bj)):
        if status not in STATUS or (status == "paired") != (basis is not None):
            raise ValueError("Invalid price availability")
    known = si == sj == "paired"
    if (es is not None) != known or (mes is not None) != known:
        raise ValueError("Expected both moves on paired endpoints only")
    row = dict.fromkeys(FIELDS)
    row.update(
        date=date,
        s=s,
        d=d,
        delay=delay,
        entry_s=s + delay,
        exit_s=s + HORIZON,
        entry_status=si,
        exit_status=sj,
        entry_basis_ticks=bi,
        exit_basis_ticks=bj,
        es_move_ticks=es,
        mes_move_ticks=mes,
        fee=FEES[delay] / 100,
    )
    if known:
        if mes - es != bi - bj:
            raise ValueError("Signed price changes disagree with ES less MES")
        residual = TICK * d * (bi - bj)
        row.update(
            es_gross=TICK * d * es / 100,
            mes_gross=TICK * d * mes / 100,
            basis_gross=residual / 100,
            basis_ceiling=abs(residual) / 100,
            net_ceiling=(abs(residual) - FEES[delay]) / 100,
        )
    return row


def decode(row):
    def ticks(key):
        return int(row[key]) if row[key] else None

    expected = record(
        row["date"],
        int(row["s"]),
        int(row["d"]),
        int(row["delay"]),
        row["entry_status"],
        row["exit_status"],
        ticks("entry_basis_ticks"),
        ticks("exit_basis_ticks"),
        ticks("es_move_ticks"),
        ticks("mes_move_ticks"),
    )
    if {k: "" if v is None else str(v) for k, v in expected.items()} != row:
        raise ValueError("Published endpoint arithmetic mismatch")
    return expected


def upper(cents, minimum):
    """Best signed residual with hindsight and no chronological or risk constraints."""
    if minimum < 0:
        raise ValueError("Negative minimum")
    if len(cents) < minimum:
        return None
    k = max(minimum, sum(v > 0 for v in cents))
    return sum(sorted(cents, reverse=True)[:k])


def summary(rows, fee, minimum):
    known = [r for r in rows if r["net_ceiling"] is not None]
    missing = len(rows) - len(known)
    positive = [r for r in known if r["net_ceiling"] > 0]
    days = {r["date"] for r in positive}
    possible = days | {r["date"] for r in rows if r["net_ceiling"] is None}
    values = [round(r["net_ceiling"] * 100) for r in known]
    ceiling = upper(values, minimum)
    relaxed = upper(values, max(0, minimum - missing))
    gross = ticks = None
    if missing and relaxed is not None:
        deficit = missing * fee - relaxed
        gross = max(0, deficit) / (100 * missing)
        ticks = max(0, deficit // TICK + 1)
    approach = {
        k: sum((r[k] for r in known), 0.0) for k in ("es_gross", "mes_gross", "basis_gross")
    }
    approach["fees"] = len(known) * fee / 100
    approach["mes_net"] = round(approach["mes_gross"] - approach["fees"], 2)
    return dict(
        delay=rows[0]["delay"],
        fee=fee / 100,
        entry_status=dict(Counter(r["entry_status"] for r in rows)),
        exit_status=dict(Counter(r["exit_status"] for r in rows)),
        known=len(known),
        missing=missing,
        approach=approach,
        oracle=dict(
            positive=len(positive),
            positive_days=len(days),
            possible_days=len(possible),
            free=upper(values, 0) / 100,
            minimum=minimum,
            known_minimum=ceiling / 100 if ceiling is not None else None,
            known_with_missing=relaxed / 100 if relaxed is not None else None,
            hidden_gross_per_fill=gross,
            hidden_ticks_to_profit=ticks,
        ),
    )


def study(rows, contacts, days):
    expected = [(day, s, d, delay) for day, s, d in sorted(contacts) for delay in FEES]
    observed = [(r["date"], r["s"], r["d"], r["delay"]) for r in rows]
    if (
        not contacts
        or len(contacts) != len(set(contacts))
        or days != sorted(set(days))
        or not {t[0] for t in contacts}.issubset(days)
        or expected != observed
    ):
        raise ValueError("Expected the entire chronological V15 one-second pilot")
    result = dict(
        horizon=HORIZON,
        days=days,
        contacts=len(contacts),
        contact_days=len({t[0] for t in contacts}),
    )
    for case, (delay, fee) in CASES.items():
        result[case] = summary([r for r in rows if r["delay"] == delay], fee, len(days))
    return result
