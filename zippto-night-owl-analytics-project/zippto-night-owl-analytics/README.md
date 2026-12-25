# Zippto Night Owl Analytics

**Night-time demand, unit economics and free-delivery experiment analysis**  
Dataset: Zippto Night Owl v1.1 | Analysis window: 28 Sep–22 Nov 2026

## Executive conclusion

Night orders represent **16.91%** of delivered orders since launch. Night delivery performance is stronger than day delivery (79.67% vs 67.00% on-time), and night users show repeat demand. However, fully-loaded night contribution margin is **-₹186.33 per order**, compared with **+₹97.09** during the day. The ₹2,300 night-store cost must be charged for every night-enabled store-night, including zero-order nights.

The free-delivery experiment increased night conversion by **0.79 percentage points** and night orders per assigned user by **13.81%**, but reduced fully-loaded contribution margin by **₹27.16 per order** versus control. AOV did not show a statistically clear change. Recommendation: do not roll out free delivery broadly until unit economics are redesigned.

## Repository contents

```text
├── data/                         # Original supplied ZIP dataset
├── src/pipeline.py               # Reproducible cleaning + metrics + inference
├── notebooks/analysis_walkthrough.ipynb
├── sql/analysis_queries.sql      # Q1–Q12 and experiment SQL
├── dashboard/app.py              # Interactive Streamlit dashboard
├── outputs/                      # Audits, clean data, answer tables and metrics
└── reports/                      # Full report + one-page CFO memo
```

## Run locally

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python src/pipeline.py
streamlit run dashboard/app.py
```

The pipeline reads the original ZIP in `data/`, writes cleaned CSVs and audit tables to `outputs/`, and produces the twelve-answer and experiment-inference files. It regenerates the all-period clean extract (not committed because it is large). Run the pipeline before launching the dashboard.

The public-facing report is `reports/zippto_analysis_report.pdf`; the one-page CFO memo is `reports/CFO_memo.pdf`.

## Data definitions and cleaning decisions

- Night is **00:00–03:59 IST**; day is all other hours.
- Since launch means timestamps at or after **28 Sep 2026 00:00 IST**.
- A `Z` timestamp is UTC and is shifted by +05:30; naive app timestamps are already IST. Time conversion happens **before** the night/day split.
- Duplicate business records are identified by `order_id`; the app row is retained when the legacy POS mirror exists. 3,702 duplicate rows are removed.
- City strings are trimmed, lowercased and mapped to Bengaluru, Mumbai, Gurugram and Hyderabad.
- Refund rows have negative GMV and `-R` IDs. They are deduplicated, linked to the base order ID, and attached to the original delivered order for refund-rate/net-GMV calculations. They are not counted as delivered orders.
- Test orders and non-delivered orders are excluded from delivered-order metrics.

## Unit economics

The supplied cost sheet defines:

`Net revenue = 22% × (GMV − discount) + delivery fee`

`Variable contribution = net revenue − rider cost − ₹7 packaging`

`Fully-loaded contribution = variable contribution − allocated night-store cost`

Rider cost varies by hour. The night-store pool is ₹2,300 × 16 night-enabled stores × 56 calendar nights = **₹20,60,800**. The pool includes one store-night with zero orders. Store-night cost is allocated across orders at that store on that night. The one zero-order store-night cost is spread across all night orders in that city so row-level and experiment margins reconcile to the full fixed-cost pool.

## Experiment method

The assignment unit is the customer. All 42,000 assigned customers are retained in user-level conversion/frequency/margin calculations, including users with zero night orders. Confidence intervals are customer-cluster bootstrap intervals. Welch tests are reported for user-level conversion, frequency and contribution per assigned user. AOV and order-level margin intervals resample customers, not individual order rows. Weekly novelty analysis uses a fixed assigned-user denominator and is treated as exploratory.

## Results files

- `outputs/data_quality_audit.csv`
- `outputs/twelve_answers.json`
- `outputs/contribution_by_band.csv`
- `outputs/night_contribution_by_city.csv`
- `outputs/hourly_city_unit_economics.csv`
- `outputs/experiment_summary.csv`
- `outputs/experiment_inference.json`
- `outputs/experiment_weekly.csv`

## AI judgment

AI assisted with drafting transformation code, SQL, statistical test scaffolding and report structure. The outputs were checked against raw row counts, independent groupby calculations, the supplied cost sheet and SQL expressions. One early AI-generated result was wrong: it materially understated night-store fixed-cost allocation and overstated night repeat rate. The final pipeline was rerun from the raw ZIP; the corrected values are in the output files. This is why AI-generated numbers were treated as hypotheses until independently recomputed.

## Deployment

- **GitHub:** create a public repository named `zippto-night-owl-analytics`, upload this folder, and ensure the report PDF is committed.
- **Streamlit Community Cloud:** connect the public repo, set main file path to `dashboard/app.py`, and deploy. Ensure `requirements.txt` is at the repository root.
- Put the public GitHub URL and deployed dashboard URL in the submission form after deployment.


## Bonus analyses

- **Daytime crossover:** among customers with at least one night order, daytime orders average 1.05 per customer; customers with no night orders average 1.82 daytime orders. This is an observational cohort comparison, not a causal result. Results: `outputs/bonus_daytime_crossover.json`.
- **Four-week night demand baseline:** a linear trend fitted to the eight weekly night-order totals forecasts 1,008, 988, 968 and 949 night orders for the next four weeks. 95% prediction intervals are wide; this is a simple baseline, not a production forecast. Results: `outputs/night_demand_forecast_4w.csv`.
