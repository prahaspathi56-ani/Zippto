# Zippto Night Owl: Night-Time Demand, Profitability & Free-Delivery Experiment

**Data Analyst project report | Zippto Night Owl v1.1**  
**Analysis period:** 3 Aug–22 Nov 2026 (16 weeks); night launch from 28 Sep 2026 00:00 IST  
**Night definition:** 00:00–03:59 IST

## Executive summary

Zippto recorded **316,981 cleaned delivered orders** across the 16-week dataset. Since night launch, 51,866 delivered orders were recorded, of which **16.91%** were night orders. Night service has a higher on-time rate than day service (79.67% vs 67.00%), but lower AOV (₹474.36 vs ₹575.10) and a higher refund rate (2.61% vs 1.93%).

The unit economics are the central issue: fully-loaded contribution is **-₹186.33 per night order**, compared with **+₹97.09 per day order**. This includes ₹20,60,800 of night-store fixed costs across 16 enabled stores and 56 nights, including one store-night with zero orders.

The free-delivery experiment generated more night demand: 0.2222 night orders per assigned user vs 0.1952 in control, a **13.81% lift**. Conversion increased by 0.79 percentage points. However, free delivery reduced fully-loaded contribution per order by ₹27.16 and contribution per assigned user by ₹10.66. AOV did not change significantly. The recommendation is not to scale free delivery broadly until the cost base and offer economics are redesigned.

## M1 — Data quality and cleaning audit

| Issue | Raw rows | After deduplication | Cleaning decision |
|---|---:|---:|---|
| Raw order rows | 340,249 | 336,547 unique order IDs | Removed 3,702 repeated order rows using `order_id`; retained the app copy when both app and legacy POS copies existed. |
| Non-canonical city labels | 102,359 | 101,201 rows among deduplicated IDs | Trimmed whitespace, lowercased, then mapped Bombay/mumbai → Mumbai; Bangalore/BLR/bengaluru → Bengaluru; Gurgaon/gurugram → Gurugram; Hyd/hyderabad → Hyderabad. |
| UTC-stamped timestamps | 102,224 | 100,367 retained after deduplication | Converted `Z`-suffixed legacy POS timestamps from UTC to IST (+05:30). Naive app timestamps were already IST. Conversion was done before assigning Night/Day. |
| Refund rows | 10,128 | 10,005 unique refund IDs | Kept as separate negative-GMV records, deduplicated, stripped `-R`, and linked to the original order. Not counted as delivered orders. |
| Test orders | 917 | 900 unique test orders | Excluded `is_test=True` rows. Of the 900, 870 were delivered and 30 cancelled. |
| Delivered test orders | 886 | 870 | Excluded before all delivered-order metrics. |

Status bridge after deduplication: **336,547** unique order IDs comprise delivered, refunded and cancelled records. After excluding refund rows and test orders, the all-period cleaned delivered set contains **316,981** orders. Non-delivered and test orders are excluded from the 12 business answers. The raw UTC row count requested in Q11 is **102,224** (not the post-dedup count).

**Why timestamp cleaning matters:** A UTC order at 20:30Z is 02:00 IST on the next calendar day. Without conversion first, it would be assigned to the wrong hour band and possibly the wrong night/store-night cost date.

## M2 — Unit economics

The supplied cost sheet specifies:

- Net revenue = `0.22 × (GMV − discount) + delivery_fee`
- Variable contribution = `net revenue − rider_cost − ₹7 packaging`
- Fully-loaded contribution = `variable contribution − night-store cost`

Rider cost is hour-specific. Night store cost is **₹2,300 per night-enabled store per night**. There are 16 night-enabled stores over 56 calendar nights: 896 store-nights and a fixed-cost pool of **₹20,60,800**. One store-night has zero orders; its ₹2,300 is still included in the pool. For store-nights with orders, cost is spread across that store-night’s orders. The one zero-order store-night cannot be spread over its own orders, so its ₹2,300 is allocated across all night orders in that city. This ensures row-level and experiment margin totals reconcile to the entire fixed-cost pool.

| Band | Orders | Net revenue | Rider cost | Packaging | Night store cost | CM/order |
|---|---:|---:|---:|---:|---:|---:|
| Night | 8,769 | ₹9,96,868.53 | ₹5,08,602.00 | ₹61,383.00 | ₹20,60,800.00 | **-₹186.33** |
| Day | 43,097 | ₹59,86,775.42 | ₹15,00,642.00 | ₹3,01,679.00 | ₹0 | **+₹97.09** |

Night city contribution margin per order:

| City | Night orders | Night store cost pool | CM/order |
|---|---:|---:|---:|
| Hyderabad | 1,549 | ₹5,15,200 | **-₹281.42** |
| Gurugram | 1,592 | ₹5,15,200 | -₹277.81 |
| Mumbai | 2,693 | ₹5,15,200 | -₹142.09 |
| Bengaluru | 2,935 | ₹5,15,200 | -₹127.11 |

The hourly-by-city table is in `outputs/hourly_city_unit_economics.csv`; the dashboard allows filtering by city, hour, band and week. Night orders are not margin-positive under the supplied full-cost definition.

## M3 — Answers to the 12 business questions

| # | Answer | Result | Query / calculation |
|---:|---|---:|---|
| 1 | Cleaned delivered orders, all 16 weeks | **316,981** | `COUNT(*)` from cleaned delivered orders. |
| 2 | Net GMV by city since launch | Bengaluru ₹9,534,485.35; Mumbai ₹8,651,365.70; Hyderabad ₹5,109,788.25; Gurugram ₹5,062,052.38 | `SUM(gmv) - SUM(refund_gmv)` grouped by canonical city, descending. |
| 3 | Night share since launch | **16.91%** | Night delivered orders / all delivered orders since launch × 100. |
| 4 | Average GMV / AOV | Night **₹474.36**; Day **₹575.10** | `AVG(gmv)` grouped by Night/Day. |
| 5 | On-time delivery | Night **79.67%**; Day **67.00%** | `AVG(delivered_minutes <= promised_minutes)` × 100 by band. |
| 6 | Fully-loaded contribution margin/order | Night **-₹186.33**; Day **+₹97.09** | Net revenue less rider, packaging and full night store-cost pool, divided by orders. |
| 7 | Most negative night CM city | **Hyderabad: -₹281.42/order** | City-level night variable contribution less all city store-night costs, divided by night orders. |
| 8 | Night repeat rate | **39.27%** | Customers with 2+ night orders / customers with 1+ night order × 100. |
| 9 | Refund rate | Night **2.61%**; Day **1.93%** | Refund GMV / GMV × 100 by original order's band. |
| 10 | Duplicate order rows removed | **3,702** | Raw row count − distinct `order_id` count. |
| 11 | Raw rows with UTC timestamps | **102,224** | Count raw `created_at` values ending in `Z`. |
| 12 | Night orders per assigned user | Free delivery **0.2222**; Control **0.1952**; lift **+13.81%** | Night orders in each group / all assigned users in that group; lift = (treatment/control − 1) × 100. |

SQL for the questions is included in `sql/analysis_queries.sql`; machine-readable results are in `outputs/twelve_answers.json`.

## M4 — Experiment readout

### Randomisation and denominator

There are **42,000 assigned customers**: 21,098 free-delivery and 20,902 control. All assigned customers remain in user-level denominators, including users with zero night orders. City mix is balanced (chi-square p = **0.4925**); there is no detectable city imbalance in the assignment data.

### Treatment effect

| Metric | Free delivery | Control | Difference / interpretation |
|---|---:|---:|---|
| Night conversion | 13.96% | 13.17% | +0.79 percentage points; 95% CI +0.13 to +1.45 pp; Welch p=0.0177. |
| Night orders / assigned user | 0.2222 | 0.1952 | +0.02696; 95% CI +0.0150 to +0.0388; p=4.21×10⁻⁶. |
| AOV | ₹472.57 | ₹476.42 | -₹3.85; customer-cluster bootstrap 95% CI -₹13.42 to +₹5.91; not statistically clear. |
| Fully-loaded CM / order | -₹198.97 | -₹171.81 | -₹27.16; cluster-bootstrap 95% CI -₹34.48 to -₹21.02. |
| Fully-loaded CM / assigned user | -₹44.21 | -₹33.55 | -₹10.67; 95% CI -₹13.22 to -₹8.07; Welch p=2.43×10⁻¹⁶. |

The conversion and frequency improvements are real in this sample, but they do not translate into better economics. Free delivery lowers the fee component of net revenue and reduces contribution. Margin per assigned user is the more decision-relevant experiment metric than order lift alone.

### Novelty effect

Weekly night order-per-assigned-user lift was +44.7%, +28.8%, +6.6%, +16.6%, +12.6%, +7.1%, +9.1%, then -11.2%. A simple linear trend across these eight weekly observations has a slope of **-5.86 percentage points per week** (p=0.0056). This is suggestive of a novelty/decay pattern, but the regression has only eight aggregate observations and the last week reverses; treat it as exploratory, not conclusive causal evidence.

## M5 — Dashboard

`dashboard/app.py` is a Streamlit dashboard with filters for city, hour band, week, experiment group and hour of day. It displays delivered orders, GMV, AOV, contribution margin/order, repeat rate and on-time percentage, plus weekly trend, city economics, experiment comparison and store/order drill-down. Run:

```bash
python src/pipeline.py
streamlit run dashboard/app.py
```

## M6 — CFO decision memo

**Decision: Do not scale free night delivery broadly yet.** Keep a controlled pilot only after changing the night cost base and offer design. The three decision facts are: (1) night CM is -₹186.33/order vs +₹97.09 day; (2) night delivery service is better than day (79.67% on-time), so operations are not the only constraint; and (3) free delivery increases orders/user by 13.81% but reduces CM by ₹27.16/order and ₹10.67 per assigned user. Review Hyderabad and Gurugram first, test minimum basket thresholds/capped incentives, and rerun the experiment with contribution per assigned user as the primary outcome. Risks include fixed-cost allocation assumptions, refund timing/matching, only 56 post-launch nights and possible novelty decay. The one-page memo is `reports/CFO_memo.pdf` and `.md`.

## M7 — AI judgment and validation

AI assisted with code scaffolding, SQL drafting, statistical-test setup and narrative structure. The analysis was checked by rerunning the pipeline from the raw ZIP, reconciling raw and deduplicated counts, checking the cost-sheet formula, and comparing independent group-level aggregations. One early AI-generated result was wrong: it materially understated the fixed night-store cost allocated to night orders and overstated repeat rate. The corrected full night-store pool is ₹20,60,800, giving -₹186.33 CM/order; the repeat rate is 39.27%, not the earlier estimate. This error is documented rather than hidden.

## Reproducibility

Run `python src/pipeline.py` from the repository root. The script reads the original dataset in `data/` and regenerates all outputs. See `README.md` for setup, dashboard deployment and repository structure.


## Bonus analyses

### Do night users order more during the day too?

No, not in this descriptive cohort comparison. Customers with at least one night order averaged **1.05 day orders per customer** (5,697 night users), while customers with no night orders averaged **1.82 day orders per customer** (20,448 customers). 56.54% of night users also placed a day order, compared with 100% of the no-night cohort (by definition, they had at least one delivered order and none at night). Difference in mean day orders is -0.77 (95% bootstrap CI -0.81 to -0.74; Welch p<0.001). This is observational and partly reflects cohort definitions/engagement; it does not show that night ordering reduces daytime demand.

### Four-week night demand forecast

A simple linear trend on the eight weekly night-order totals (1,203; 1,166; 1,092; 1,073; 1,034; 1,084; 1,078; 1,039) has a slope of -19.65 orders per week (p=0.0138). It forecasts **1,008, 988, 968 and 949** night orders in the next four weeks. Approximate 95% prediction intervals are respectively 893–1,123; 865–1,111; 836–1,101; and 806–1,091. With only eight weekly observations, no seasonal cycle, and a changing experiment effect, this is a transparent baseline rather than a reliable operational forecast.
