# Dataset suitability records (§27 protocol)

Decision per candidate family before any causal use. `INCLUDED` = loaded
and usable; `CANDIDATE` = registry spec exists, endpoint/access unverified;
`FIXTURE` = labelled synthetic, pipeline demonstration only.

| Dataset | Source | Decision | Frequency / geography | Why / caveats |
|---|---|---|---|---|
| CPI (base 2024=100) | MoSPI eSankhyiki | INCLUDED | monthly; country+states; rural/urban/combined; division→item | Factual anchor for inflation. YoY null for 2025 on this base series (absent ≠ 0). Oct-2026 provisional. |
| Rainfall (monthly) | — (synthetic) | FIXTURE | monthly; All India | Deterministic seed-42 fixture demonstrating connector + compatibility + causal pipeline. **Never cite as official.** |
| RBI DBIE macro/financial | RBI | CANDIDATE (`rbi_dbie_macro`) | mixed; country | Interest/exchange/credit context. Verify endpoint, series codes, licence. Mixed frequencies must be aligned per series. |
| IMD rainfall (official) | IMD | CANDIDATE (`imd_rainfall`) | daily; grid/station | Would replace the fixture for real weather tests. Grid→district mapping needs an explicit, recorded aggregation. |
| AGMARKNET mandi prices | AGMARKNET | CANDIDATE (`agmarknet_mandi`) | daily; market | Commodity supply/price signals for food CPI. Needs explicit daily→monthly aggregation with coverage. |

Selection protocol for any future inclusion (§27): conceptual relevance to
the mechanism, source credibility + access rights (verified endpoint),
indicator definition, frequency/coverage overlap with CPI, geography
alignment, units, missingness/revision history, sample size, plausible
lag, confounder/mediator/outcome role. No high-dimensional indiscriminate
causal discovery.
