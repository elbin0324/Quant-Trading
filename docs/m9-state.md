# Model 9 · What can the trader see before changing an open position?

**A target touch and its delayed fill are two different decisions.** Consider a long entered at 5,000 with a four-point stop, a three-point target and a one-point average true range (ATR). At 5,003.25 the target has been exceeded by 0.25 point. If the first contract then fills at 4,999, the market has fallen 4.25 points since the touch. The remaining contract is down one quarter of its initial stop distance. Only the second decision can use that fall.

The [state function](../quant/m9_state.py) builds the same 66 measurements at either observation. It also works at entry and at the [loss checkpoint](m9-defense.md). The [two-stage policy](m9-dynamic.md) determines whether the first decision calls for a partial exit. The [runner rules](m9-runner.md) check whether a second decision is still available at the actual fill. A pending stop takes precedence.

## Available evidence

The [snapshot archive](m2-tape.md) contains the session second and ES, NQ, Russell 2000 futures and VIX marks. It has no traded volume, depth, bid or ask. The separate [sampled activity counter](m3-volume.md#thinkorswim-clock-and-activity) has missing observations, negative changes and large resets. We excluded that series. A level originally defined by volume, such as volume-weighted average price, can still appear as the frozen reference from the Model 8 signal.

**Pressure** is the number of favorable ES price changes minus adverse changes, divided by the number of changes. Flat steps receive no vote. **Pace** counts changes per elapsed minute. Both depend on the sampling interval, usually about three seconds. They cannot identify who initiated trades or how many contracts traded. A single jump can cover more ground than many small moves. Directional efficiency measures signed net movement divided by total absolute movement to capture that distinction.

## The 66 measurements

All directional measurements use the actual Model 8 forecast side, including when it opposes the setup. A favorable change is positive for either a long or a short. The structural stop distance S is frozen at the signal. The target is half the original volatility distance B, rounded up to a quarter point. The input scale for volatility is the ATR at contact.

| Group | Count | What it measures |
| --- | ---: | --- |
| Setup and reference | 11 | Trade side, agreement with the setup, original forecast strength above ordinary costs, four setup indicators, and flags for prior, swing, average or value, and opening or overnight references |
| Geometry and entry | 8 | ATR, S, target divided by S, band width, trigger distance from the reference, contact-to-trigger time and efficiency, and move from signal to actual entry |
| Clock | 7 | Sine and cosine of session time, cash session, first and last cash hours, elapsed holding time and minutes left until the earlier of 90 minutes from entry or 30 seconds before segment close |
| Open position | 12 | Current gross move, best gain, largest adverse excursion, maximum drawdown, giveback from the peak, fraction of time in profit, fraction beyond the favorable band edge, current distance past that edge, reversal fraction, target touch indicator, first overshoot and move since touch |
| Pace and volatility | 8 | Five-minute coverage, move, volatility and pace through the entry signal, then efficiency and pressure since entry and the changes in pace and volatility relative to that earlier period |
| Recent path | 14 | Coverage, move, efficiency, pressure, ending position within the range, volatility and pace over each of the last 30 and 300 seconds |
| Related markets | 6 | Five-minute NQ and Russell return gaps versus ES, change in VIX oriented so a fall favors a long, and a separate availability indicator for each |

Open-position moves, excursions and clearance use units of S. Overshoot and change since touch use ATRs. Both stay zero before a touch. Each time fraction credits only intervals whose two observed endpoints qualify. The reversal fraction ignores flat steps. Entry alone has zero elapsed time and zero excursion.

For each lookback use the last observation at or before its starting boundary. A shorter continuous history has a coverage fraction below one. The recent windows can extend before entry. The position path always begins at the actual entry. Scale window moves and the square root of the sum of squared ES changes by ATR times the square root of elapsed minutes, with a one-second minimum. Take the natural logarithm of one plus scaled volatility, price-change pace, forecast strength, ATR and elapsed seconds before comparing values. Position within a range runs from −1 at the unfavorable end to +1 at the favorable end and is zero for a flat range.

Peer comparisons require finite positive endpoints. NQ and Russell returns must each have absolute size below 5% to qualify. Convert each return to ES points using the initial ES level, subtract the ES change and apply the same directional and time scaling. Missing inputs have zero values and a separate availability flag. A quoted but unchanged peer can still be stale.

## Reproduction and boundaries

Call `quant.m9_state.features(raw, row, entry_s, now, width)` with the five-column session array, a row from [free_signals](../tools/m9_partial.py), the observed entry and decision seconds, and S in points. The function returns ordered `st_` fields. It uses the original contact and signal marks for alignment. It reads no trade outcomes. Exact observed clocks are required. Gaps over ten seconds, price jumps over 0.5%, at least 180 seconds since a price change or a segment break interrupt the path. Earlier interruptions shorten the available lookback.

An archive check across 14,450 candidate entries found 6,414 ordinary and 6,426 slower first target touches before a stop or deadline. These counts precede account and second-leg eligibility. All touch states and corresponding delayed marks produced the same finite feature schema. Removing the entire later tape gave exactly the same state at 130 sampled touch clocks, starting with the first and repeating every hundredth observation under each delay.

Run `python -m unittest tests.test_m9_state` with NumPy. The [tests](../tests/test_m9_state.py) truncate or replace later marks at every synthetic decision, alter unrelated outcomes, mirror long and short trades, distinguish target touches from losing fills, and check irregular timestamps, interruptions, missing peers and the shortened session deadline.
