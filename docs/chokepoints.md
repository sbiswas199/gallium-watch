# The chokepoints in the gallium supply chain

A chokepoint is a place where losing one supplier stops much of the flow. This page ranks them. To
click through the same data, open [`graph.html`](graph.html) in a browser (GitHub shows only its
code, so download it first).

## What stands out

- **China is the chokepoint for everything.** It makes 99% of raw gallium. It ships only 7% of US
  metal imports itself, so trade figures alone hide the dependence.
- **Taiwan is the second.** It ships about two thirds of US gallium arsenide wafer imports by value,
  and no company on our list explains that.
- **Canada is third, and partly an illusion.** It ships nearly half of US metal but makes no raw
  gallium, so its metal began as scrap or as someone else's raw metal.
- **IQE has the most known customers.** That may only mean it publishes more than others do.

## How to read the tables

- **HHI (Herfindahl-Hirschman index)** scores concentration. Square each supplier's percentage share
  and add them up. Ten equal suppliers score 1,000 and one supplier alone scores 10,000. US antitrust
  agencies call anything [above 1,800](https://www.justice.gov/atr/merger-guidelines/applying-merger-guidelines/guideline-1)
  highly concentrated. All three measured steps are above it. "The other way" repeats the score by
  value instead of weight, or the reverse, to show how much the choice matters.
- **Share columns** are what a country supplies itself: the direct loss if it stopped.
- **Worst case** adds the raw metal that other countries would no longer get. It assumes that
  everyone draws on one world pool and that nothing replaces the loss: no scrap, no stocks, no
  restarted plants. Real losses would be smaller.
- **Rank** uses a country's largest share at any one step. The steps use different units, so rank is
  a guide to where to look, not a measure of damage.
- **Single point of failure** here means a country above 50% of a step, because the rest could not
  cover the loss even by doubling. China (raw metal) and Taiwan (wafers) qualify. Canada qualifies
  only when metal is counted by value (52%, against 46% by weight).

<!-- tables:start -->

### Concentration at each step

| Step | Measured by | Period | HHI | The other way | Largest supplier |
| --- | --- | --- | --- | --- | --- |
| Raw gallium | World production, by weight | 2025 | 9,804 | no data | China, 99% |
| Refined gallium metal | US gallium metal imports, by weight | 2025-11 to 2026-10 | 2,629 | 3,111 | Canada, 46% |
| Wafers | US gallium arsenide wafer imports, by value | 2025-11 to 2026-10 | 4,592 | 5,564 | Taiwan, 65% |

### Countries, ranked

| Rank | Country | Raw gallium: World production | Refined gallium metal: US gallium metal imports | Wafers: US gallium arsenide wafer imports | Worst case, if nothing replaces its raw metal |
| --- | --- | --- | --- | --- | --- |
| 1 | China | 99% | 7% | 0% | 99% |
| 2 | Taiwan | 0% | 5% | 65% | 65% |
| 3 | Canada | 0% | 46% | under 1% | 46% |
| 4 | Japan | under 1% | 15% | 16% | 16% |
| 5 | Republic of Korea | 0% | 11% | 1% | 11% |
| 6 | Germany | 0% | 5% | 11% | 11% |

### Companies with known customers

| Company | Known customers | Customers with no other supplier found |
| --- | --- | --- |
| IQE | GlobalFoundries (unconfirmed), Lumentum, MACOM, Skyworks (includes Qorvo) (unconfirmed) | GlobalFoundries (unconfirmed), Lumentum, Skyworks (includes Qorvo) (unconfirmed) |
| GlobalFoundries | Navitas Semiconductor | none |
| TSMC | Navitas Semiconductor | none |
| WIN Semiconductors | MACOM (unconfirmed) | none |

**No known customers, so risk unknown, not low:** AXT, Aluminum Corporation of China (Chalco), DOWA, Freiberger Compound Materials, Indium Corporation, Lumentum, MACOM, Navitas Semiconductor, Neo Performance Materials, RTX (Raytheon), Skyworks (includes Qorvo), Sumitomo Electric, Vital Materials, Xiaoyi Xingan Gallium.

### Large suppliers with no company on the list

- Republic of Korea: refined gallium metal
- Taiwan: wafers

<!-- tables:end -->

## Limits

- **Removing China means it stops supplying the world.** A ban on the US alone is milder. China
  banned gallium exports to the US from December 2024 to November 2025, and US imports of gallium
  metal still more than doubled in 2025, through other countries.
- **Nothing is measured after wafers.** No public source gives volumes for grown layers or chips, so
  those steps have companies but no HHI. Gallium nitride mostly skips the wafer step, so the wafer
  figures say little about it.
- **Imported metal can be raw or refined.** The US customs code covers both.
- **The wafer code is broad.** Taiwan's wafers may include ones with chip layers already grown on
  them. Whether customs files those here was not confirmed.
- **South Korea's share depends on the measure.** It is 11% by weight and 4% by value, because its
  metal is cheap. It may be scrap or low grade.
- **Company figures are ceilings.** "At most" is the share of every country the company works in, so
  the true figure is lower.

## Rebuild

After the ingests in the [README](../README.md), run `uv run gallium-watch build-graph`. It rewrites
the tables above and `graph.html`. The text outside the tables is written by hand, so check it
against the new numbers.
