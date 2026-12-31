# The chokepoints in the gallium supply chain

A chokepoint is a place where losing one supplier stops much of the flow. This page ranks them. To
click through the same data, open [`graph.html`](graph.html) in a browser (GitHub shows only its
code, so download it first).

## What stands out

- **China is the chokepoint for everything.** It makes 99% of raw gallium. It ships only 7% of US
  metal imports itself, so trade figures alone hide the dependence.
- **Taiwan is the second.** It ships about two thirds of US gallium arsenide wafer imports by value.
  One company, Visual Photonics Epitaxy (VPEC), probably accounts for most of that.
  [How we know](#who-is-behind-taiwans-wafers).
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
| IQE | GlobalFoundries (unconfirmed), Lumentum, MACOM, Skyworks (includes Qorvo) (unconfirmed) | GlobalFoundries (unconfirmed), Lumentum |
| Visual Photonics Epitaxy (VPEC) | Skyworks (includes Qorvo), WIN Semiconductors | WIN Semiconductors |
| GlobalFoundries | Navitas Semiconductor | none |
| TSMC | Navitas Semiconductor | none |
| WIN Semiconductors | MACOM (unconfirmed) | none |

**No known customers, so risk unknown, not low:** AXT, Aluminum Corporation of China (Chalco), DOWA, Freiberger Compound Materials, Indium Corporation, Lumentum, MACOM, Navitas Semiconductor, Neo Performance Materials, RTX (Raytheon), Skyworks (includes Qorvo), Sumitomo Electric, Vital Materials, Xiaoyi Xingan Gallium.

### Large suppliers with no company on the list

- Republic of Korea: refined gallium metal

<!-- tables:end -->

## Who is behind Taiwan's wafers

Customs data names countries, not companies, so this is an estimate and not a customs record.

VPEC grows thin chip layers on gallium arsenide wafers. Notes from its
[December 2025 investor call](https://blog.fugle.tw/post/earnings-call-2455-2025-12-11) say it ships
straight to US warehouses for Skyworks and Qorvo, which merged in October 2026.

| Year | VPEC sales | US share of sales | VPEC sales to the US | US wafer imports from Taiwan | Ratio |
| --- | --- | --- | --- | --- | --- |
| 2024 | NT$3.24 billion | 41.6% | about $42 million | $54.1 million | 78% |
| 2025 | NT$3.38 billion | 41.2% | about $45 million | $69.0 million | 65% |

Sales and US shares come from [a Taiwanese finance blog](https://7evenguy.com/what-is-2455-doing/)
that cites VPEC's annual report. The report itself could not be opened to check them. The 2025 sales
figure also matches [a stock exchange filing](https://www.moneydj.com/kmdj/news/newsviewer.aspx?a=07ff0b58-07ad-48d2-a4e5-90caa5033815).
Dollars use the [IRS yearly average rates](https://www.irs.gov/individuals/international-taxpayers/yearly-average-currency-exchange-rates).
Imports are Census figures for customs code 3818000010.

- **The ratio is rough.** VPEC counts sales by where the customer is based, which may not be where the
  wafers go. Some sales are indium phosphide wafers, which use another customs code.
- **The rest is unexplained.** IQE also makes gallium arsenide wafers with grown layers in Taiwan, so
  it is the next candidate. No source found says that plant ships to the US.
- **The buyers are concentrated too.** Both named US customers are now one company, Skyworks.
- **It still leads back to China.** The same call notes say VPEC is buying more German and Japanese
  base wafers, at higher prices, because of China's gallium export controls.

## Limits

- **Removing China means it stops supplying the world.** A ban on the US alone is milder. China
  banned gallium exports to the US from December 2024 to November 2025, and US imports of gallium
  metal still more than doubled in 2025, through other countries.
- **Nothing is measured after wafers.** No public source gives volumes for grown layers or chips, so
  those steps have companies but no HHI. Gallium nitride mostly skips the wafer step, so the wafer
  figures say little about it.
- **Imported metal can be raw or refined.** The US customs code covers both.
- **The wafer code is broad.** It covers bare wafers and wafers with chip layers already grown on
  them. [US Customs guidance](https://www.govinfo.gov/content/pkg/GOVPUB-HS4_100-PURL-LPS73240/pdf/GOVPUB-HS4_100-PURL-LPS73240.pdf)
  (2006, page 15) puts goods with a uniform grown layer under the same heading, 3818. The data
  cannot split the two.
- **South Korea's share depends on the measure.** It is 11% by weight and 4% by value, because its
  metal is cheap. It may be scrap or low grade.
- **Company figures are ceilings.** "At most" is the share of every country the company works in, so
  the true figure is lower.

## Rebuild

After the ingests in the [README](../README.md), run `uv run gallium-watch build-graph`. It rewrites
the tables above and `graph.html`. The text outside the tables is written by hand, so check it
against the new numbers.
