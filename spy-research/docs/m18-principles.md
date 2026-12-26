# V18 · Who pays for a trade at a level?

A price level tells us where to look. To earn money, one MES contract needs a favorable price move after entry, a price concession at execution, or some of both. These sources make different predictions. An urgent seller may accept our resting bid and then disappear. A seller executing a larger order in pieces may hit that bid and keep selling. Both paths can create the same initial touch.

The [protocol](m18-plan.md) tests two possible concessions. One comes from supplying liquidity at a range edge. The other comes from buying or selling a temporary price difference between ES and MES. **Neither mechanism supports trading with the available evidence.** The positive result in a small subset came mostly from movement in ES.

## What a better model cannot do under one precise null

Consider a fixed finite horizon, with at most one fill per step. Let S be an integrable common fair price in index points for the same expiry. Mark S at each step **after** incorporating the new information, including a fill. Let q be MES inventory immediately afterward and Δq the signed quantity filled at price P. Start and finish flat. Charge κ dollars per contract per leg. With the $5 MES multiplier, the exact cash identity is

    net = 5 Σ q(previous) ΔS  +  Σ [5 (S−P) Δq − κ |Δq|].

The first term measures common market movement while holding risk. The second measures execution relative to the reference, less fees. To check the identity, expand the change in qS as q(previous) ΔS + S Δq and sum. The endpoints cancel. For example, a bid filled as fair value falls takes an immediate execution loss if P exceeds the updated S. A pre-fill reference would allocate that jump differently.

Assume S is a martingale given **all** information available to the trader, including both feeds and the trader's own orders and fills. The next change in S then has conditional mean zero. The previous inventory is known and bounded, so the first term has expectation zero. This holds for rules that wait, change direction, stop out or adapt to the day's results. It applies across complete sessions, including idle periods. Selecting only orders whose future outcomes could be priced can break the argument.

Now assume buys take the MES ask visible immediately before execution or worse and sales take the corresponding bid or worse. At each execution define

    g = max(S − MES ask, MES bid − S, 0).

The second term is at most Σ |Δq| (5g − κ). If S stays inside the MES spread at each execution, expected net for the entire policy is at most −κ times its expected number of contract legs. With the illustrative $1.22 round trip, κ is $0.61. Quoted-side fills already pay the spread. Charge only additional slippage and fees.

This is a conditional result. Trade prints can be stale or bounce between bid and ask. An ES midpoint can be informative about future MES trades without being fair value. A resting limit order changes the execution premise. Even so, buying the bid and later selling the ask across an unchanged one-tick spread earns $1.25 gross, just three cents after $1.22 in fees. Selling immediately at the unchanged bid gives up that entire tick.

## Separate timing, direction and execution

* **Selection** determines when we accept exposure. Use every scheduled opportunity, including zero for a known decision to abstain. Missing evidence has a separate status. Profitable trades selected after seeing their outcomes say little about the original decision.
* **Direction** determines whether the subsequent common move helps us. With identical reference prices and timestamps, an unbiased independent choice of side cancels the signed reference move on average. When stops or fills depend on side, the two sides can have different endpoints. Simply flipping the sign of a realized trade then gives the wrong comparison.
* **Liquidity** determines the price and whether we trade at all. For the passive test, write d for the side, A for the opening print, L for the limit, F for a fill indicator and T for the immediate trade's net dollars. At the common exit the exact difference is

      passive − immediate = F [5d(A−L) + immediate cost − passive cost] − (1−F) T.

The first term measures price and cost improvement on fills. The second values missed winners and avoided losers. Use the same F for both terms. The immediate control uses the very opening print needed to establish eligibility. It is an accounting reference that a trader reacting to that print could miss. Beating it can still leave the passive side losing money.

A strict trade through a live order forces a fill under the assumed continuous price priority, unchanged tape and uninterrupted exposure. A touch alone leaves queue position unknown. Counting every optional winner and no optional loser gives a historical upper bound under these rules. Restricting the filled fraction of winning **dollars** to be no greater than the fraction of losing dollars tests dependence on favorable selection. Volume can jointly affect execution and rebounds, so this restriction is a sensitivity assumption. These bounds describe unresolved fills on recorded paths. Sampling uncertainty across future sessions is a separate issue.

## Where convergence dollars can vanish

Let b be ES minus MES at each paired observation. For direction d, signed gross MES dollars are 5d ΔES + 5d (b at entry − b at exit). A buy at MES 5,000 while ES prints 5,001 appears to offer $5 from convergence. If ES falls to 5,000 and MES stays there, the common move loses $5. The position earns zero gross. One ES contract offsets ten MES contracts, so trading one MES leaves the common risk in place.

Even perfect reversion to parity requires at least three whole ticks of entry discrepancy to cover $3.72 and five to cover $6.22. For two fixed endpoints, even a hindsight choice of side can capture at most five dollars times the absolute change in b from that component. An uninterrupted run of same-sign closing prints can reflect repeated trading on opposite sides of two competitive books. The [pilot](m3-sources.md) lacks synchronized quotes and verified matching expiries. A positive printed discrepancy establishes no executable spread.

## What the measurements change

| Question | Evidence | What follows |
|---|---|---|
| Does a better entry pay for a passive fade? | On [752 mandatory fills](../artifacts/model18/attribution.json) price improvement of $8,315 almost exactly offset the immediate trade's $8,302.50 gross loss on those same clocks. | Only $12.50 gross remained before $1,857.44 in charges. Most of the apparent price advantage compensated for trading on adverse paths. |
| Can queue selection rescue it? | Of 2,849 scheduled watches, 2,784 had [known results](../artifacts/model18/passive.json). Giving every ambiguous fill to the trader's advantage still left −$333.97 at $2.47 per fill. The fee-only upper endpoint was +$698.53. | The assumed exit cost matters. The negative sample bound applies to supported watches with the specified execution assumptions. A day-resampled interval for that upper endpoint ran from −$0.74 to +$0.50 per known watch. |
| Is the range edge special? | The real edge minus the average of the two displaced orders ranged from −$2,081.92 to +$1,692.59 under the primary assumptions. | The bounds cannot establish which price is better. The small positive upper endpoint at the farther price depends on favorable queue selection. |
| Does a printed discrepancy persist? | Only 31 of [120,278 runs](../artifacts/model18/persistence.json) spanned six seconds. Nine could cover $3.72 under perfect convergence. None spanned twelve seconds. | An observed gap may reset or become unobservable before arrival. Relaxing persistence to same-sign endpoints raises the six-second count above cost to 188, so the claim depends on the mechanism. |
| What produced the profitable pilot? | On [74 of 83 exact pairs](../artifacts/model18/basis.json), the incoming side earned $688.75 from the ES move and $23.75 from the change in the discrepancy. After $275.28 in charges it earned $437.22. | A positive common move can coexist with a weak convergence mechanism. The other nine observations remain unknown. |

## Does the pilot make a case for removing stops?

The [same 83 contacts on ES](../artifacts/model18/hold.json) could all be priced under a different convention that used the first available observation. Holding to ten minutes improved ordinary gross by $657.50 against an early barrier exit. Of that change, **+$741.25 came after 37 adverse crossings**, −$83.75 after 29 favorable crossings and zero on 17 paths that reached the deadline. Even after the recovery, the 37 trades lost $118.89 net in total. Knowing which paths would recover was impossible at entry.

The fixed clock retained 72 contacts after reserving each full ten-minute interval before observing the outcome. Removing its two best dates still left +$301.98 ordinary and +$224.42 stressed on the ES proxy. Repricing all 83 decisions on [another ES archive](../artifacts/model18/source.json) produced +$591.24 ordinary net against +$548.74 on the original ES stream. The observation survives these particular challenges. Both feeds cover the same 18 active dates. They are unprotected observations without a funded account or executable MES prices.

Across 20 dates including two idle, the [stressed daily difference](../artifacts/model18/risk.json) favored the fixed clock by $32.38. Its 95% date-resampled interval was +$0.63 to +$67.94. The fixed clock's **absolute** stressed interval still ran from −$3.33 to +$86.43 per day. At ordinary delay one of the 72 positions was down $223.72 at an observed mark, well beyond the $120 risk budget. Sixty-nine paths lacked at least one second, so worse excursions could be invisible.

On the larger [three-second archive](../artifacts/model15/timing.json), 30,363 first visits with known outcomes averaged only $0.19 gross following the approach for ten minutes and $0.16 exiting at the first barrier or deadline. These events include contacts that had already crossed at arrival. The detector and coverage differ from the one-second pilot. Dropping both barriers changes profit-taking as well as protection, so the pilot alone cannot justify removing a stop.

The [same one-second detector on two other samples](../artifacts/model18/repeat.json) is a closer test. Using the reserved windows, the fixed clock lost $228.15 on 20 entries in December 2023 and $1,084.17 on 111 entries in July 2026. It underperformed the early exit in both samples at both delays. Staying in after adverse crossings contributed −$50 on 11 December entries and only +$21.25 on 61 July entries at ordinary delay. These dates overlap older research, though they are disjoint from the pilot. **The pilot recovery did not repeat. Retain protective exits in future simulations and keep live orders disabled.**

## A competing explanation worth testing

Large traders may split orders to limit market impact. If their remaining demand persists after an adverse crossing, the common price could keep moving against the original approach. If a temporary burst of selling exhausts nearby liquidity and ends, the price could instead recover. Both mechanisms challenge the martingale premise with measurable predictions.

The [V19 offline prototype](m19-plan.md) tests a narrower question the proposed recorder can observe. At the first partial recovery in ES, does requiring the MES liquidation quote to confirm the recovery add value? Both policies stay flat until the recovery, use a protective stop and aim for the original pivot. The confirmation also excludes some narrow swings by construction. The [signal rules](m19-signal.md) explain the geometry.

An independent order-flow experiment would need additional data. Freeze the level, approach, two barriers and deadline before any crossing. When the adverse boundary is reached first, record the sign of ES aggressor volume over the preceding minute. Price both recovery and continuation from delayed MES bid or ask prices to the original deadline with their own costs. Keep the rule for late or absent crossings fixed. Retain quiet watches. Compare future aggressive flow and signed ES midpoint movement **after** six and twelve seconds across the two pressure states. Compare against the same watches without the pressure condition and against prespecified displaced levels. Continuing order flow with no movement left after delay would undermine the trading mechanism. Profits shared by the displaced levels would weaken the location claim.

Use matched expiries, exchange sequence and local receipt times, identified trade aggressors, top-of-book size, actual fees and explicit stale-data and interruption rules. A [paired quote diagnostic](../quant/m18_quotes.py) can test whether a displayed concession survives delay. The paired books alone cannot identify aggressors or passive queue position. For passive execution, collect ordered depth and trades with a validated queue model or independent fill evidence.

Plan sample size from the volatility of **daily differences** including inactive days. For one prespecified comparison, a one-sided 5% test with 80% power under independent approximately normal daily errors needs roughly [(1.645 + 0.842) × daily standard deviation / target daily advantage]² dates. A hypothetical $50 daily deviation and $5 advantage imply about 619 independent dates. Dependence, missing coverage and model selection can require much more. Repeated observations of one discrepancy do not create independent dates. Require positive absolute stressed economics as well as a positive incremental result on fresh dates before advancing. Recheck funding, drawdowns and natural participation separately.
