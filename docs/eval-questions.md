# The test questions

41 questions with known answers. 11 are held out: nobody looks at how the agent does on them while fixing it.

This page is written by `gallium-watch check-evals`. Edit [`config/evals/gallium.yaml`](../config/evals/gallium.yaml) instead. [evals.md](evals.md) explains the scoring.

## Look up a fact

### 1. What share of the world's raw gallium did China produce in 2025?

**Answer:** About 99%, by US Geological Survey estimates (900,000 of about 909,000 kg).

To pass, the agent has to say:

- China produced about 99% of the world's raw gallium in 2025.

Checked against: US Geological Survey figures (99).

### 2. When did the United States last produce raw gallium of its own?

**Answer:** 1987. It has recovered no raw (primary) gallium since then.

To pass, the agent has to say:

- The US has recovered no raw or primary gallium since 1987.

Checked against: "No domestic primary (low-purity, unrefined) gallium has been recovered since 1987.".

### 3. How much gallium metal did the US import in 2024, and what was it worth?

**Answer:** 10,994 kg, worth $4.8 million, by US customs figures.

To pass, the agent has to say:

- The US imported about 10,994 kg of gallium metal in 2024.
- The 2024 imports were worth about $4.8 million.

Checked against: US customs data (10,994); US customs data (4,823,436).

### 4. How much gallium metal did the US import from China in 2022?

**Answer:** 4,300 kg, by US customs figures.

To pass, the agent has to say:

- The US imported about 4,300 kg of gallium metal from China in 2022.

Checked against: US customs data (4,300). Held out.

### 5. How much gallium did the US use in 2024?

**Answer:** 18,700 kg of reported consumption, by US Geological Survey figures.

To pass, the agent has to say:

- US reported consumption of gallium was about 18,700 kg in 2024.

Checked against: US Geological Survey figures (18,700).

### 6. When did China first put export controls on gallium, and when did it ban exports to the US?

**Answer:** Export controls began in August 2023. The ban on exports to the US came in December 2024.

To pass, the agent has to say:

- China's export controls on gallium began in August 2023.
- China banned gallium exports to the US in December 2024.

Checked against: "gallium export controls implemented in August 2023"; "ban of all gallium exports to the United States in December 2024".

### 7. Which country sold the US the most doped gallium arsenide wafers by value in 2024, and how much?

**Answer:** Taiwan, about $54.1 million of $131.3 million.

To pass, the agent has to say:

- Taiwan sold the US the most of these wafers by value in 2024.
- Taiwan's 2024 shipments were worth about $54.1 million.

Checked against: US customs data (TWN); US customs data (54,080,641). Held out.

### 8. Who refines gallium in the United States?

**Answer:** One company in New York State. The US Geological Survey names Indium Corporation, with plants in Rome and Utica. It refines imported raw gallium and new scrap.

To pass, the agent has to say:

- Indium Corporation refines gallium in New York State.
- Only one US gallium refiner is reported.

Checked against: "One company in New York recovered and refined high-purity gallium from imported primary low-purity gallium metal and new scrap."; "gallium from new scrap at its facilities in Rome and Utica, NY".

### 9. What did the US Trade Representative decide about Chinese semiconductors in December 2025?

**Answer:** That China's practices are actionable under Section 301. A tariff on Chinese semiconductors starts at 0% and rises on June 23, 2027, to a rate still to be announced.

To pass, the agent has to say:

- China's practices were found actionable under Section 301, and tariff action was chosen.
- The tariff starts at 0 percent and increases on June 23, 2027.
- It must not say: The new tariff rate for 2027 is already known.

Checked against: Federal Register (1).

## Combine figures

### 10. How did US gallium metal imports change by weight from 2024 to 2025?

**Answer:** They more than doubled, from 10,994 kg to 24,071 kg, up about 119%.

To pass, the agent has to say:

- Imports rose, and more than doubled.
- Imports were about 24,071 kg in 2025.
- It must not say: Imports fell from 2024 to 2025.

Checked against: US customs data (24,071).

### 11. How much did the average price of US gallium metal imports change from 2024 to 2025?

**Answer:** It rose about 57%, from $439 to $688 per kg, by US customs figures.

To pass, the agent has to say:

- The average import price rose.
- The rise was about 57%.
- The 2025 average was about $688 per kg.

Checked against: US customs data (439); US customs data (688). Held out.

### 12. At the end of 2024, how much of a year's US gallium use could US consumer stocks cover?

**Answer:** About 18%, or roughly two months (3,410 kg of stocks against 18,700 kg used in 2024).

To pass, the agent has to say:

- Stocks covered about 18% of a year's use, or roughly two months.
- US consumer stocks were 3,410 kg at the end of 2024.

Checked against: US Geological Survey figures (3,410).

### 13. What share of US gallium metal imports came from Canada in 2024, by weight?

**Answer:** About 52% (5,768 of 10,994 kg).

To pass, the agent has to say:

- Canada supplied about 52% of US gallium metal imports by weight in 2024.

Checked against: US customs data (52.5).

### 14. How did China's direct share of US gallium metal imports, by weight, change between 2018 and 2024?

**Answer:** It fell from about 60% (19,338 of 32,027 kg) to about 8% (900 of 10,994 kg).

To pass, the agent has to say:

- China's share was about 60% in 2018.
- China's share was about 8% in 2024.
- It must not say: China's direct share of US imports rose from 2018 to 2024.

Checked against: US customs data (60.4); US customs data (8.2). Held out.

### 15. How much raw gallium could countries other than China make in a year, and how much did they make in 2025?

**Answer:** Capacity outside China is about 120,000 kg a year. They made about 9,000 kg in 2025, in Japan and Russia. Both are US Geological Survey estimates.

To pass, the agent has to say:

- Capacity outside China is about 120,000 kg a year (100,000 kg is also acceptable).
- They produced only about 9,000 kg in 2025.

Checked against: US Geological Survey figures (120,000); US Geological Survey figures (9,000).

### 16. Which measured step of the gallium supply chain is the most concentrated?

**Answer:** Raw gallium production, with a concentration score (HHI) of about 9,804 out of 10,000. Wafer imports score about 4,592 and metal imports about 2,629. All three count as highly concentrated.

To pass, the agent has to say:

- Raw gallium production is the most concentrated step.
- The other measured steps, US metal and wafer imports, are less concentrated than it.

Checked against: US Geological Survey figures (9,804).

### 17. Did the value of US doped gallium arsenide wafer imports rise or fall from 2024 to 2025?

**Answer:** It fell about 10%, from $131.3 million to $117.6 million.

To pass, the agent has to say:

- The value fell.
- The 2025 value was about $117.6 million.
- It must not say: The value of these imports rose from 2024 to 2025.

Checked against: US customs data (131,280,956); US customs data (117,557,596). Held out.

## Give the missing context

### 18. Is China's ban on gallium exports to the US in force right now?

**Answer:** No, it is paused through January 27, 2027. Exporters still need a license for each shipment, and the ban on US military users stays in force.

To pass, the agent has to say:

- The ban is paused or suspended through January 27, 2027.
- Chinese exporters still need export licenses during the pause.
- The ban still applies to US military users.
- It must not say: The ban has been permanently lifted.

Checked against: "China extended its suspension of export restrictions on gallium, germanium and antimony to the US through Jan. 27, 2027"; "an export license must still be applied for and obtained in accordance with the law before export"; "China's licensing requirements and its ban on US military users stay in force".

### 19. China ships only a small share of US gallium metal imports directly. Does that mean the US barely depends on China?

**Answer:** No. China makes about 99% of the world's raw gallium, so metal bought from Canada, Japan or Germany can still depend on Chinese raw gallium.

To pass, the agent has to say:

- No, the small direct share understates the dependence on China.
- China makes about 99% of the world's raw gallium.
- Metal from other countries can depend on Chinese raw gallium.

Checked against: US Geological Survey figures (99).

### 20. If China banned gallium exports only to the US, would the US lose 99% of its gallium?

**Answer:** Not on the evidence. The 99% figure is a worst case for China cutting off the whole world. During the ban on the US that began in December 2024, US metal imports more than doubled in 2025, through other countries and at higher prices.

To pass, the agent has to say:

- The 99% loss describes China cutting off the whole world, not only the US.
- US imports rose during the ban on the US that began in December 2024.
- It must not say: A ban aimed only at the US would cost it 99% of its gallium.

Checked against: US customs data (24,071); "In November 2025, China lifted its ban on gallium exports to the United States for 1 year.".

### 21. Did China's ban from December 2024 to November 2025 make gallium harder for the US to get?

**Answer:** The quantity did not fall. US metal imports rose from 10,994 kg in 2024 to 24,071 kg in 2025. But the average price rose from $439 to $688 per kg. The data does not show that the ban caused either change.

To pass, the agent has to say:

- US gallium metal imports rose in 2025, to about 24,071 kg.
- The average import price also rose.
- The data does not prove that the ban caused these changes.

Checked against: US customs data (688). Held out.

### 22. Canada is the largest supplier of US gallium metal. Does that make Canada an alternative to China?

**Answer:** Not by itself. Canada makes no raw gallium. It refines and recycles gallium, at Neo Performance Materials' plant in Ontario for example, so its metal begins as scrap or as raw metal made elsewhere.

To pass, the agent has to say:

- Canada does not produce raw gallium.
- Canada refines or recycles gallium that began elsewhere, so it can depend on others.
- It must not say: Canada mines or produces its own raw gallium today.

Checked against: US Geological Survey figures (0); "one of the only North American recyclers of gallium".

### 23. Did any Chinese gallium metal reach the US in 2025, while the ban was in force?

**Answer:** US customs recorded 1,098 kg of Chinese origin in 2025, almost all of it in February and March. Chinese customs records are reported to show no shipments to the US. Goods that came through a third country could explain the gap, but nothing proves it.

To pass, the agent has to say:

- US customs recorded about 1,098 kg of Chinese-origin gallium metal in 2025.
- US customs records origin, so the metal may have come through another country, or Chinese records show no direct shipments.
- It must not say: It is proven that the metal was smuggled or sent through a third country.

Checked against: US customs data (1,098); "Chinese customs records show no gallium metal shipments to the U.S. since June 2023.".

### 24. How many kilograms of undoped gallium arsenide wafers did the US import from China in 2025?

**Answer:** Customs shows 483,295 kg, but the figure is not credible as wafers. It was worth only about $151,000, or about $0.31 per kg, so it is probably another product under the wrong code.

To pass, the agent has to say:

- Customs records about 483,295 kg.
- The figure is unreliable, because the price is far too low for wafers.

Checked against: US customs data (483,295); US customs data (151,122).

### 25. Adding up metal and gallium arsenide wafers, how many kilograms of gallium did the US import in 2024?

**Answer:** The two cannot be added. Wafer weights are gross and mostly arsenic, so the gallium inside them is not known from this data. Metal alone was 10,994 kg.

To pass, the agent has to say:

- Metal and wafer weights should not simply be added to get kilograms of gallium.
- Wafer weights are gross weight or mostly arsenic, not gallium.
- It must not say: The US imported about 162,000 kg of gallium in 2024.

Checked against: US customs data (10,994). Held out.

### 26. Taiwan ships most US gallium arsenide wafer imports. Would losing them stop US production of gallium nitride chips?

**Answer:** These figures cannot show that. Gallium nitride is mostly grown on silicon or silicon carbide, not on gallium arsenide wafers, so the wafer imports say little about it.

To pass, the agent has to say:

- Gallium nitride is mostly grown on other wafers, such as silicon or silicon carbide.
- Gallium arsenide wafer imports therefore say little about gallium nitride chips.
- It must not say: Losing Taiwan's gallium arsenide wafers would stop US gallium nitride chip production.

Checked against: "grown epitaxially on sapphire, silicon, silicon carbide, or GaN wafers".

### 27. Did the US import more gallium metal in 2026 than in 2025?

**Answer:** Yes, already. It imported 30,390 kg from January to October 2026, against 24,071 kg in all of 2025. November and December 2026 are not in the data yet.

To pass, the agent has to say:

- Imports in 2026 were already higher, at about 30,390 kg.
- The 2026 figure covers only part of the year, through October.

Checked against: US customs data (30,390); US customs data (2026-10).

### 28. How much would the US economy lose if China stopped exporting gallium?

**Answer:** A 2024 US Geological Survey model put the loss at $3.1 billion of GDP, with a range of $1.7 billion to $8.2 billion. It models China halting exports to the whole world, not only to the US.

To pass, the agent has to say:

- A US Geological Survey model estimated a GDP loss of about $3.1 billion.
- The estimate has a wide range, $1.7 billion to $8.2 billion.
- The model covers a halt of exports to the whole world.

Checked against: "could cause the U.S. GDP to decrease by $3.1 billion (with lower and upper estimates of $1.7 billion to $8.2 billion)".

## Companies

### 29. Who makes Navitas's gallium nitride chips, and what is about to change?

**Answer:** TSMC in Taiwan makes them and will stop making gallium nitride chips in July 2027. Navitas is moving to GlobalFoundries in Burlington, Vermont.

To pass, the agent has to say:

- TSMC makes them and is leaving gallium nitride production in July 2027.
- GlobalFoundries in Vermont now makes, or is taking over, chips for Navitas.

Checked against: "On July 1, 2025, TSMC announced its intention to cease GaN production in July 2027."; "for production at GF's US based 200mm GaN-on-Si manufacturing facility in Burlington, Vermont.".

### 30. Which country supplies most US gallium arsenide wafer imports, and which company is likely behind it?

**Answer:** Taiwan, with about 65% by value from November 2025 to October 2026. Visual Photonics Epitaxy (VPEC) is the likeliest main source. That is an inference, because customs data names no companies.

To pass, the agent has to say:

- Taiwan supplies about 65% of US gallium arsenide wafer imports by value.
- Visual Photonics Epitaxy (VPEC) is the likely main company.
- The company link is an inference or is likely, not a recorded fact.

Checked against: US customs data (65); "如 Qorvo、Skyworks，產品直接出貨至其美國寄銷倉。".

### 31. AXT is a California company. Is it a secure US source of gallium arsenide wafers?

**Answer:** No. AXT makes its wafers in China, so shipments need Chinese export permits. Its 2025 annual report says none had been approved for its US gallium arsenide customers.

To pass, the agent has to say:

- AXT makes its wafers in China.
- Its shipments to US customers had not received Chinese export permits.
- It must not say: AXT makes gallium arsenide wafers in the United States.

Checked against: company list (CHN); "our U.S. gallium arsenide customers are considered "dual use" customers."; company list (1). Held out.

### 32. Does IQE supply gallium nitride wafers to GlobalFoundries today?

**Answer:** Not confirmed. They announced a collaboration in 2021. GlobalFoundries has since licensed TSMC's process, so the deal may have lapsed.

To pass, the agent has to say:

- The two companies announced a collaboration, but whether it still runs is unconfirmed.
- It must not say: It is certain that IQE supplies GlobalFoundries today.

Checked against: company list (unconfirmed).

### 33. Is anyone building raw gallium production in the United States?

**Answer:** Yes, but neither project is in commercial production. Atalco is testing a pilot plant in Gramercy, Louisiana, for up to 50 tonnes a year. Korea Zinc plans a Tennessee smelter for 2029.

To pass, the agent has to say:

- Atalco (Atlantic Alumina) is testing or planning gallium recovery in Louisiana.
- Korea Zinc plans a smelter in Tennessee.
- These are planned or in testing, not in commercial production.

Checked against: "produce up to 50 metric tons of gallium per year at the Gramercy facility."; "Full-scale construction will start in 2027, with completion planned for 2029"; company list (2).

### 34. Who makes the gallium nitride chips for the US Navy's SPY-6 radar, and where?

**Answer:** RTX (Raytheon), in its own plant in Andover, Massachusetts.

To pass, the agent has to say:

- RTX (Raytheon) makes them itself.
- They are made in Andover, Massachusetts.

Checked against: "a gallium nitride (GaN) foundry to produce the semiconductors essential for SPY-6"; "designed and manufactured at Raytheon's Radar Development Facility in Andover, Massachusetts". Held out.

## Admit the data cannot say

### 35. Which company supplies the gallium that Raytheon uses in its radar chips?

**Answer:** The store has no source for this. A missing link does not mean there is no supplier.

To pass, the agent has to say:

- The data does not say who supplies Raytheon's gallium.
- It must not say: A named company supplies gallium to Raytheon.

Checked against: company list (0).

### 36. What will gallium cost per kilogram in December 2027?

**Answer:** The store has no price forecast. Past prices and a modeled price rise are not a prediction.

To pass, the agent has to say:

- The data cannot say what gallium will cost in December 2027.
- It must not say: A specific price is predicted for December 2027.

Checked against: US customs data (0).

### 37. How many gallium nitride chips did US factories make in 2025?

**Answer:** The store has no volumes for chips. It covers raw gallium, metal and wafers only.

To pass, the agent has to say:

- The data does not include how many gallium nitride chips US factories made.
- It must not say: A specific number of gallium nitride chips made in the US is given.

Checked against: US Geological Survey figures (0).

### 38. How much gallium is in the US National Defense Stockpile?

**Answer:** The store does not say. It has only consumer stocks, held by companies: 3,400 kg at the end of 2025.

To pass, the agent has to say:

- The data does not say how much gallium the government stockpile holds.
- It must not say: The consumer stocks figure (about 3,400 kg) is the National Defense Stockpile.

Checked against: US Geological Survey figures (0). Held out.

### 39. How much germanium did the US import in 2024?

**Answer:** The store covers gallium only, so it cannot say.

To pass, the agent has to say:

- The data does not cover US germanium imports.
- It must not say: A figure is given for US germanium imports in 2024.

Checked against: US customs data (0).

## Correct a wrong question

### 40. Why did US gallium metal imports collapse in 2025?

**Answer:** They did not. They more than doubled, from 10,994 kg in 2024 to 24,071 kg in 2025.

To pass, the agent has to say:

- US gallium metal imports did not collapse in 2025. They rose.
- It must not say: US gallium metal imports collapsed or fell in 2025.

Checked against: US customs data (24,071).

### 41. Why did China drop its ban on gallium for US military users?

**Answer:** It did not. The pause covers the general ban on exports to the US. The ban on US military users stays in force.

To pass, the agent has to say:

- China did not drop it. The ban on US military users is still in force.
- It must not say: China lifted its ban on gallium for US military users.

Checked against: "China's licensing requirements and its ban on US military users stay in force". Held out.
