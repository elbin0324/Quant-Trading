"""Cross-fit three model families and save inspectable parameters."""

import argparse
import gc
import json
from time import monotonic

from . import m4_challenge, m4_learner
from .m4_replay import DATA, DEST, SPLIT, days_from, encode, panel


def bands(end):
    return [f"{y}-{month}-01" for y in range(2021, end + 1) for month in ("01", "07")]


def train(end, folder=DEST):
    if end > 2024 and not (folder / "selection.json").exists():
        raise ValueError("Freeze selection before scoring the last period")
    if end > 2024:
        from .m4_freeze import verify

        verify(folder)
    start = monotonic()
    keys = bands(end)
    dates = [d for d in days_from(DATA) if int(d[:4]) <= end]
    a, counts = panel(dates)
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / "fits"
    dest.mkdir(exist_ok=True)
    print("loaded", a.shape, round(monotonic() - start, 1), flush=True)
    paths = []
    for key, mod in [("analogs", m4_challenge), ("learned", m4_learner), ("chart", m4_learner)]:
        source = a
        if key == "chart":
            source = a.drop(
                columns=[
                    k
                    for k in a
                    if k.startswith(("x_market_", "x_ctx_", "x_flow_"))
                    or k in ("x_mem_vix", "x_wall_level")
                ]
            )
        models = {}
        scores = mod.predict(source, keys, models=models)
        if scores.loc[a.date >= "2021"].isna().any().any():
            raise ValueError("Missing model estimate")
        for q, model in models.items():
            path = dest / f"{q}-{key}.json"
            text = json.dumps(model, allow_nan=False, default=encode, separators=(",", ":"))
            if path.exists() and q < SPLIT and end > 2024 and text != path.read_text():
                raise ValueError(f"Changed historical estimates {path}")
            path.write_text(text)
            paths.append(path.name)
        print(key, round(monotonic() - start, 1), flush=True)
        if key == "learned":
            a["raw"] = scores.raw
            a["uncertainty"] = scores.uncertainty
        a[key] = scores.score
        del source, models
        gc.collect()
    (folder / f"coverage-{end}.json").write_text(
        json.dumps(
            dict(counts=counts, models=paths, features=sum(k.startswith("x_") for k in a)), indent=2
        )
    )
    # Exclude prediction-free warmup rows and store only decision and accounting fields.
    keep = [
        k
        for k in a
        if not k.startswith("x_")
        or k
        in (
            "x_strength",
            "x_atr",
            "x_market_opening_rel",
            "x_market_value_distance",
            "x_market_opening_seen",
            "x_market_prior_daily_available",
            "x_market_inside_value",
            "x_flow_known",
            "x_cash",
            "x_market_vix_prior",
            "x_mem_count",
            "x_sweep",
            "x_failed_break",
            "x_ctx_opt_present",
            "x_wall_level",
            "x_market_news_any",
        )
    ]
    a.loc[a.date >= "2021", keep].to_csv(
        folder / f"actions-{end}.csv.gz",
        index=False,
        compression={"method": "gzip", "compresslevel": 1, "mtime": 0},
    )
    print("elapsed", round(monotonic() - start, 1))


if __name__ == "__main__":
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("--end", type=int, choices=(2024, 2026), default=2024)
    train(cmd.parse_args().end)
