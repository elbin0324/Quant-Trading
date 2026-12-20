# V20 · What did the system know at each visit?

The [contact journal](../quant/m20_journal.py) follows one ES swing from formation to the first recovery decision or the end of the search. It verifies the original [V19 contacts](m19-stream.md), [signals](m19-signal.md) and [context](m19-context.md). Its additional fields have no effect on trading. A [separate demonstration](m20-levels.md) illustrates how repeated approaches to the same level could be recorded.

## Follow a contact

The key is the Eastern session date `day`, contact boundary `s` and original approach direction `d`. Prices and distances use quarter-point ticks. Direction +1 approaches a high, −1 a low. The first free contact reserves a window through `reserved_until_s`, exclusive. The journal retains overlaps and records their actual reservation owner in `owner_s` and `owner_d`. No later signal or exit can release this reservation early.

* **Formation.** The original leg starts at `origin_s`. The extreme occurs at `pivot_s`. Only the first retreat of at least `height_ticks` at `confirm_s` makes the pivot knowable. The most distant retreat before contact is at `turn_s`. The detector freezes its widths at the pivot. It uses the original minute groups formed by integer division of the ending second by 60. A mark ending exactly at a minute boundary starts the next group.
* **Observation history.** `missing_since_origin`, `missing_since_pivot` and `missing_since_confirm` count empty ES seconds through contact. The original detector tolerates gaps of up to ten seconds between marks. The context recorder stops its backward scan at the first missing ES second. An intact detector can therefore have little supporting chart history. `availability` reports which bars, moving averages, volume comparison, prior range and depth change existed at the chosen context clock.
* **Decision.** Following contact, the first favorable boundary ends the search. The first adverse close starts the recovery test. A recovery must arrive at a later second, through offset 575 inclusive. `terminal_s` is the first boundary resolving the search, including an in-grid observation failure. The feature clock is the recovery decision if one exists, otherwise the original contact. The journal includes later diagnostic information, so an entire row must never be used as a contact-time predictor.

### Can an earlier response be the pivot itself?

Yes. In the artificial long, the high occurs at 58,941, confirmation at 58,977 and first contact at 59,038. The one completed earlier response includes that high. The journal splits completed episodes into those ending before the leg's origin, those overlapping origin through confirmation, and those starting after confirmation. `includes_pivot` checks every recorded episode. `last_includes_pivot` checks only the most recent. These tests describe overlap and cannot prove statistical independence.

When the response radius equals the detector band, an earlier completed approach to that band after confirmation would already have consumed the level. Different radii introduce another possibility. With a six-tick half excursion, a one-tick band and a two-tick response radius, a return two ticks below a high can count as a response while still missing the actual band. See the [synthetic tests](../tests/test_m20_journal.py).

## Missing evidence

`first_missing_s` and `missing_side` locate the first **required** observation lost during this search. ES is required every second. MES is required only at the recovery. Quote loss after commitment belongs to the [execution audit](m20-execution.md).

| Cause | Interpretation |
|---|---|
| `absent_unverified` | No packet arrived for that side in a completed interval. Silence and feed failure can look alike. |
| `stale_only` | Every packet on the required side failed the boundary freshness check. |
| `capture_end` | The current [recording segment](m20-calendar.md) ended before the next required boundary. The next needed clock is reported with a null terminal clock. A subsequent file cannot complete the interrupted watch. |

## Inspect the underlying ES prints

`packet_path` uses only fresh receipts through the terminal clock. Packet indices start at zero within the completed session record. A boundary `s` covers receipts from `s−1` inclusive to `s` exclusive. `us` is the microsecond offset within that interval. `receipt_us` is measured from the previous 18:00 Eastern. `age` is the source age in whole seconds at the boundary.

* `contact_touch` reports a boundary touch within the contact interval, before the watch existed. `first_touch` examines later ES prints. Its `vanished` flag indicates whether the close lost the crossing. `hidden_boundaries` retains the first such occurrence on each side up to the first sampled boundary.
* If the first raw boundary is adverse, `raw_reversal` records the next print crossing the recovery threshold, even within the same second. Equal receipt timestamps establish file order alone. `tied_receipt` flags this ambiguity. The search for `first_recovery` starts strictly after the **sampled** adverse second. Neither diagnostic can reprice the frozen order.
* `extra_adverse_ticks` compares the most adverse print and the most adverse second close on identical whole intervals, starting with the sampled adverse interval. It can expose a more severe excursion than the one that fixed the stop.
* `decision_skew_us` is MES receipt time minus ES receipt time. `decision_slack_us` measures the time between the later receipt and the boundary. Zero skew does not establish exchange ordering. Receipt time precedes validation and can precede actual availability to a live decision.

Run `python -m unittest tests.test_m20_journal` with the research dependencies. The tests check mirrored signals, ties, stale packets, truncation, restart boundaries and invariance to appending subsequent observations.
