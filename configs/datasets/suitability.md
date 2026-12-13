# Dataset suitability records (§27 protocol)

Decision per candidate family before any causal use. `INCLUDED` = loaded
and usable; `CANDIDATE` = registry spec exists, endpoint/access unverified;
`FIXTURE` = labelled synthetic, pipeline demonstration only.

| Dataset | Source | Decision | Frequency / geography | Why / caveats |
|---|---|---|---|---|
| CPI (base 2024=100) | MoSPI eSankhyiki | INCLUDED | monthly; country+states; rural/urban/combined; division→item | Factual anchor for inflation. YoY null for 2025 on this base series (absent ≠ 0). Oct-2026 provisional. |
| Rainfall (monthly) | — (synthetic) | FIXTURE | monthly; All India | Deterministic seed-42 fixture demonstrating connector + compatibility + causal pipeline. **Never cite as official.** |
| RBI DBIE macro/financial | RBI | **INCLUDED** (`rbi_economic_indicators`, see update below) | monthly; country | Verified live via RBIH data API 2026-12-11 |
| IMD rainfall (official) | IMD | CANDIDATE (`imd_rainfall`) | daily; grid/station | Would replace the fixture for real weather tests. Grid→district mapping needs an explicit, recorded aggregation. |
| AGMARKNET mandi prices | DMI (Agmarknet 2.0 API) | **STRUCTURE BUILT, activation pending token** | daily; market→state monthly | Connector implemented + tested (arrival-weighted modal ₹/quintal→₹/kg); price endpoint captcha-gated (TOKEN_OR_CAPTCHA_REQUIRED probed live 2026-12-11) — set AGMARKNET_CAPTCHA_TOKEN or DATA_GOV_IN_API_KEY in env/.env to activate |

Selection protocol for any future inclusion (§27): conceptual relevance to
the mechanism, source credibility + access rights (verified endpoint),
indicator definition, frequency/coverage overlap with CPI, geography
alignment, units, missingness/revision history, sample size, plausible
lag, confounder/mediator/outcome role. No high-dimensional indiscriminate
causal discovery.

## External web acquisition (separate path, never official)

When IR identifies data it needs but does not have, it records an
`acquisition_trigger` and (on opt-in `acquire_external`) Layer 1 runs:
web search → page fetch → typed extraction (Jev by TypeSafe when
`TYPESAFE_API_KEY` is set — noul relevance + choice value-kind +
score source-quality questions against `POST /v1/systemone`; deterministic
regex extractor otherwise) → corroboration clustering across independent
domains → noisy-or credibility (cap 0.92, base by domain tier).

Only clusters with ≥3 independent agreeing domains may be cited, always
labelled "external corroborated estimate (not official data)" and stored
in `external_observation`, never merged into official observations.
Known limit: without Jev semantic gating, price-list pages can form
spurious clusters around individual model prices; the average-stating
bonus and spread checks mitigate but do not eliminate this.

## Update 2026-12-11 (production hardening)

| Dataset | Decision now | Evidence |
|---|---|---|
| IMD rainfall, Tamil Nadu (manual daily stations) | **INCLUDED** (`imd_rainfall_tn_monthly`, 138 months 2015-01..2026-06) | NWIC CKAN package `08e42783` chunks 2015-2019/2020-2024/2025-2026 downloaded and aggregated live (244MB → station-month sums → state mean); snapshot manifest in ingestion lineage |
| IMD rainfall, national (district daily file) | **INCLUDED** (`imd_rainfall_state_monthly`, Aug-2026→present, grows monthly) | NWIC CKAN `rainfall-daily-imd` verified live; historical national monthly exists only as per-state telemetry packages (36+ packages, fragmented schemas) or mausam.imd.gov.in registration-gated district monthly CSV — backfill via those routes when credentials/accounts available |
| RBI selected economic indicators | **INCLUDED** (`rbi_economic_indicators`, 1,214 obs, 37 indicators, Jan-2024→Sep-2026) | RBIH read-only data API `data-api.dbie.rbihub.in` verified live (paginated wide table unpivoted; % groups → percent units) |
| AGMARKNET mandi prices | **DISABLED — evidence recorded** | data.gov.in catalog has the dataset, but its API requires a registered data.gov.in API key (no key available in this environment); NWIC CKAN search `agmarknet` = 0 packages. Spec stays disabled until a key is provisioned — never guessed |
| Synthetic rainfall fixture | **REMOVED from live/production DBs** | Kept only as an explicit test-seeding spec (`trust_status: fixture`, skipped by default ingest); golden complementary cases now use recorded real IMD TN values |

## Update 2026-12-11 (MH/KA historical IMD + AO recompile)

| Dataset | Decision now | Evidence |
|---|---|---|
| IMD Maharashtra manual daily | **INCLUDED** (`imd_rainfall_mh_monthly`, 57 months 2021-01..2026-10) | NWIC CKAN package e562d51d chunks 2021-2025 + 2026-2030 aggregated live in container; sparse source months honestly absent (e.g. Jan-2025 not in source → abstention) |
| IMD Karnataka manual daily | **INCLUDED** (`imd_rainfall_ka_monthly`, 132 months 2015-01..2025-12) | NWIC CKAN package fde650de chunks 2015-2025 aggregated live in container |
| AO semantic layer | **RECOMPILED LIVE** | reset deleted layer (133 rows), first compile failed on container DNS (ingestion container restarted → NVIDIA reachable), recompile succeeded (11 terms/122 attrs restored, verified via export) |

## Update 2026-12-11 (all-state IMD onboarding)

29 additional states onboarded via NWIC manual-daily packages (CWC/state
SW packages verified live via CKAN, state-name filtered chunks ≥2015):
AP, Arunachal, Assam, Bihar, Chhattisgarh, Goa, Gujarat, Haryana, HP, J&K,
Jharkhand, Kerala, MP, Manipur, Meghalaya, Mizoram, Nagaland, Delhi,
Odisha, Puducherry, Punjab, Rajasthan, Sikkim, Telangana, Dadra/Daman-Diu,
Tripura, UP, Uttarakhand, West Bengal (+ TN/MH/KA earlier = 32 weather
datasets in container DB). Aggregation hardened after live failures:
timestamp dedupe, cumulative-counter detection, >6000mm station-month
outlier exclusion, normalized-geography grouping. **No ≥2015 manual-daily
package found on NWIC CKAN for: Andaman & Nicobar, Chandigarh, Ladakh,
Lakshadweep** — those remain unonboarded with this evidence recorded.
The synthetic demo rainfall fixture spec/dataset has been deleted;
tests/evals seed only recorded real IMD TN data.

## Update 2026-12-11 (remaining UTs)

| UT | Decision now | Evidence |
|---|---|---|
| Chandigarh | **INCLUDED** (`imd_rainfall_chandigarh_monthly`, 62 months 2008-01..2026-12 sparse) | Punjab SW telemetry hourly chunks (1991-2020/2021-2025/2026-2030) verified via NWIC CKAN package 83507a8e, aggregated live in container |
| Andaman & Nicobar | **COVERED (current season)** via national district file (`imd_rainfall_state_monthly`, Aug-2026+) | NWIC CKAN searches 2026-12-11 (`Andaman rainfall`, `Andaman telemetry rainfall`): no rainfall package exists (only groundwater CGWB); national file covers it from Aug-2026 |
| Ladakh | **COVERED (current season)** via national file | CKAN searches (`Ladakh rainfall`, `Ladakh telemetry rainfall`, `Leh rainfall data`): no Ladakh rainfall package (only groundwater); national file covers Aug-2026+ |
| Lakshadweep | **COVERED (current season)** via national file | CKAN searches (`Lakshadweep rainfall`, `Lakshadweep telemetry rainfall`): no rainfall package (only water-quality CPCB); national file covers Aug-2026+ |

## Update 2026-12-11 (UT gridded decision)

- **Andaman & Nicobar + Lakshadweep: INCLUDED via IMD Pune 0.25° gridded**
  (`imd_rainfall_*_gridded_monthly`, 120 months 2015-2024, bounding-box
  areal means, ocean-inclusive, method labelled per record). Jul-2023
  sanity: Andaman 380.8mm (Port Blair normal ~350mm), Lakshadweep 271.8mm
  (Minicoy normal ~250mm) — representative.
- **Ladakh: gridded bounding-box REJECTED after live evidence** — Leh grid
  cell is UNDEF (-999) in the IMD product and box means are dominated by
  wet non-Ladakh fringe cells (473mm "July" vs Leh's ~15mm normal).
  Dataset deleted from DB, spec removed. Ladakh coverage = national
  district file (Aug-2026+, station-based). No NWIC station package for
  Ladakh exists (CKAN probes 2026-12-11: only groundwater packages).

## Update 2026-12-11 (data.gov.in probe + UT evidence completion)
- data.gov.in CKAN API (`/api/3/action/package_search?q=ladakh+rainfall`) redirects to `page_not_found` (200 HTML, no JSON) as of 2026-12-11 — no unauthenticated programmatic catalog access; dataset pages require the portal/API key.
- Andaman & Nicobar / Ladakh / Lakshadweep historical station series: NWIC CKAN searches (2026-12-11: "Andaman rainfall", "Port Blair rainfall IMD", "Kargil rainfall", "Leh Ladakh rainfall IMD", "Kavaratti rainfall", "Minicoy rainfall Lakshadweep", plus CWC package resource audit of 92 resources) return **no rainfall station package for these UTs** (only groundwater/water-quality). Coverage: national IMD district file Aug-2026+ (all UTs) + IMD Pune gridded 2015-2024 areal estimates for Andaman & Lakshadweep (labelled method). Ladakh historical UT series remains unavailable from public NWIC sources — recorded, not approximated.

## Update 2026-12-11 (subdivision series + Andaman evidence)

- **Lakshadweep**: official IMD Pune subdivision page exists
  (`subdivrainfall/lakshadweep.html`, ACTL 1901-2026) — onboarded as
  `imd_subdivision_lakshadweep_monthly` (141 months 2015+), **replacing**
  the gridded bounding-box estimate (deleted from DB + spec removed).
- **Jammu & Kashmir incl. Ladakh**: IMD subdivision #16 is the combined
  "Jammu & Kashmir and Ladakh" subdivision (no separate Ladakh series
  exists anywhere searched) — onboarded as `imd_subdivision_jk_monthly`
  labelled with the combined subdivision name. Ladakh-specific historical
  series: **not publicly available** (NWIC CKAN searches + CWC package
  audit 2026-12-11; IMD subdivisions list Ladakh only inside #16).
- **Andaman & Nicobar**: subdivision #1 exists in IMD lists, but its Pune
  HTML page slug could not be located (index 403; candidate slugs 404:
  andaman, andamannicobarislands, andamanandnicobar, andamanislands,
  nicobar, %26 variants) and data.gov.in file download is WAF-403.
  Gridded bounding-box estimate (2015-2024, method labelled) remains the
  historical source for A&N until the page/file becomes reachable.

## Update 2026-12-11 (AGMARKNET captcha evidence + DSP probe)

- **AGMARKNET 2.0 API** (`api.agmarknet.gov.in/v1`): metadata endpoints are
  public (states/commodities verified live, 200), but the price endpoint
  `GET /prices-and-arrivals/date-wise/specific-commodity?year&month&stateId&commodityId`
  returns **HTTP 400 `TOKEN_OR_CAPTCHA_REQUIRED`** ("Captcha key and captcha
  value are required") — probed live 2026-12-11 with the exact contract from
  public scraper code. The alternate data.gov.in resource API
  (`9ef84268-...`) requires a registered `api-key`. **Activation requires
  either a data.gov.in API key or a captcha-token service — user action.**
  Spec `agmarknet_mandi` remains disabled with this evidence; no values
  are fabricated in its place (external-estimate path covers price asks).
- **IMD DSP portal** (`dsp.imdpune.gov.in/home_ogd_rainfall.php`): JS-driven
  region form (postback selects, no static file links); Andaman subdivision
  page slug undiscoverable after probing (index 403; candidate slugs 404).
  Andaman historical coverage therefore remains the labelled IMD Pune
  gridded bounding-box estimate (2015-2024) + national file (2026-08+).

## Update 2026-12-14 (data.gov.in key received — mandi prices LIVE)

- Registered data.gov.in API key received and verified live: valid on
  `api.data.gov.in/resource/*` (200 with key, 400 without). Agmarknet 2.0
  portal API still returns `TOKEN_OR_CAPTCHA_REQUIRED` with the key
  (captcha-token gated by design) — that connector remains built/tested
  but inactive.
- **Activated instead:** the data.gov.in Agmarknet resource
  `9ef84268-d588-465a-a308-a864a43d0070` ("Current Daily Price of Various
  Commodities from Various Markets (Mandi)") via new
  `DatagovMandiConnector` (`datagov_mandi_monthly`): 9,237 market records
  for arrival_date 13/12/2026; Onion aggregated per state as mean modal
  price ₹/quintal→₹/kg (17 states, e.g. Tamil Nadu ₹53.98/kg over 320
  markets). Resource semantics: rolling current-day snapshot — monthly
  periods accumulate only via repeated daily ingests, no historical
  backfill exists in this resource (recorded honestly in spec/connector).
- IR routing verified: "onion modal price in Tamil Nadu in December 2026"
  answers from `datagov_mandi_monthly` with ₹/kg value + evidence bundle.
