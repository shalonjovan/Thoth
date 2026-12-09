# MASTER PROJECT HANDBOOK --- AI-FIRST STATISTICAL INTELLIGENCE PLATFORM

**Consolidated on:** 9 December 2026\
**Purpose:** Single working context for architecture, requirements,
decisions, research, implementation and evaluation.\
**Project focus:** MoSPI CPI (base 2024=100) as the initial
demonstrator; extensible to multi-source official statistical
intelligence.

> **How to use this document** - This is a consolidated handover, not a
> claim that every proposed feature has been implemented. - The detailed
> project context and PRD are preserved later in this file as reference
> appendices. - The newest design decisions and proposals are
> consolidated first in this master section. - Labels: **\[CONFIRMED\]**
> means supported by assignment/meeting/report; **\[DECIDED\]** means a
> design decision reached in project discussions; **\[PROPOSED\]** means
> a recommendation not yet implemented or formally approved;
> **\[OPEN\]** means requires verification or a decision. - Where source
> material conflicts with later design discussion, preserve the original
> requirement and state the later proposal separately rather than
> silently rewriting history.

------------------------------------------------------------------------

# PART I --- EXECUTIVE PROJECT CONTEXT

## 1. Vision

Build an AI-first statistical intelligence platform that accepts a topic
or natural-language question, discovers and collects relevant official
data from multiple trusted sources, processes and stores it, creates
machine-usable semantic and causal context, and answers questions with
traceable evidence.

The platform has three layers:

1.  **Layer 1 --- Data Foundation:** acquire, validate, standardise,
    store, catalogue and refresh datasets.
2.  **Layer 2 --- Semantic Intelligence:** build and maintain ontology,
    discover/evaluate relationships, and integrate them into a unified
    knowledge graph.
3.  **Layer 3 --- Information Retrieval (IR):** interpret questions,
    plan data/graph retrieval, execute statistical operations, reason
    over evidence, and generate validated answers.

The system is AI-first, not AI-everywhere. LLMs are useful for language
understanding, planning, schema interpretation and explanation.
Deterministic software should handle ingestion, validation,
transformations, SQL execution, calculations, provenance, access
controls and claim checks.

## 2. Initial scope and platform scope

-   **\[CONFIRMED\]** Initial demonstrator is MoSPI CPI, base year
    2024=100.
-   **\[CONFIRMED\]** CPI is the factual foundation for inflation
    questions.
-   **\[CONFIRMED\]** CPI alone cannot establish why inflation changed.
    Complementary datasets are needed for explanations and causal
    investigation.
-   **\[CONFIRMED\]** The meeting encouraged identifying one or two
    useful complementary datasets, particularly from MoSPI, to
    demonstrate richer reasoning.
-   **\[DECIDED\]** The longer-term architecture should support multiple
    official and trusted external sources, not be hard-coded around CPI.
-   **\[PROPOSED\]** Build a generic statistical data model and source
    onboarding framework, then demonstrate it with a small number of
    datasets. Do not attempt to ingest every possible source during the
    initial prototype.

## 3. What the platform must ultimately do

Given a topic or question, it should: 1. Understand what is being asked.
2. Identify relevant indicators, datasets, concepts, geographies, time
periods and measurement definitions. 3. Discover available datasets and
identify missing data. 4. Acquire missing data through approved source
connectors where possible. 5. Validate and standardise the data. 6.
Publish new data and notify semantic integration. 7. Retrieve exact
observations and execute calculations. 8. Retrieve relevant ontology and
causal evidence. 9. Distinguish hierarchy, association, prediction and
causal influence. 10. Generate an answer with numbers, sources, release
status, methodology and caveats. 11. Abstain, qualify or ask a
clarification when evidence is insufficient.

------------------------------------------------------------------------

# PART II --- REQUIREMENTS AND NON-NEGOTIABLE PRINCIPLES

## 4. Assignment requirements

**\[CONFIRMED from assignment PDF\]** - Build a working slice on MoSPI
data in approximately one week. - Start with CPI, base 2024=100. - Depth
beats breadth. - Demonstrate agentic AI through agents, skills, typed
tools, planning, checking and recovery. - Use the right model for each
task; use plain code where an LLM adds no value. - Demonstrate
evaluation, guardrails and failure handling. - Show how the chosen layer
fits the full platform. - CPI factual values must be reproducible from
eSankhyiki. - CPI alone cannot prove causation; use complementary data
and label hypotheses honestly. - If focusing on B or C, data ingestion
can be lightweight for the prototype; do not spend the week building
unrelated infrastructure. - Report source quirks and explain design
choices. - AI coding assistants are allowed; disclose their use.

The assignment's benchmark values as of 3 December 2026 are recorded in
the detailed context and PRD appendices. Treat those as historical
assignment benchmarks, not necessarily current latest values.

## 5. Product and scientific principles

1.  **CPI is the factual anchor, not a causal explanation.**
2.  **Do not confuse correlation, predictive precedence and causation.**
3.  **A graph path is not proof of a causal chain.**
4.  **Do not infer causality from Granger causality alone.**
5.  **Do not infer a confounder merely because two nodes share a
    neighbour.** Check causal direction, temporal ordering, mediators,
    colliders and domain structure.
6.  **Do not compare incompatible series.** Validate geography, period,
    frequency, unit, base year, population, classification and
    measurement definition.
7.  **Do not silently aggregate or interpolate data.** Record every
    transformation and its assumptions.
8.  **Do not overwrite source data or revisions.** Preserve immutable
    raw snapshots and release history.
9.  **Do not treat missing, unknown, not applicable, not released and
    zero as equivalent.**
10. **Do not claim every source has an API.** Verify actual access
    method and terms.
11. **Do not add datasets indiscriminately.** More variables can worsen
    causal discovery through missingness, overfitting, confounding and
    multiple testing.
12. **Every answerable numerical claim must be traceable to observations
    and reproducible calculations.**
13. **Every causal claim must be traceable to relationship evidence,
    scope and assumptions.**
14. **Human review is required for source onboarding, uncertain schema
    mappings, quality failures and publication where appropriate.**
15. **Version artifacts and preserve provenance independently.**

------------------------------------------------------------------------

# PART III --- LAYER 1: DATA FOUNDATION

## 6. Purpose

Layer 1 is responsible for data acquisition, source/dataset discovery,
ingestion, validation, standardisation, storage, cataloguing, refresh
and provenance.

It must support: - MoSPI datasets. - External official datasets. -
Structured, semi-structured and unstructured sources where justified. -
Scheduled refresh. - Event-triggered refresh. - Query-triggered
acquisition. - Controlled manual onboarding. - Incremental updates and
revisions.

The original project idea described structured data as database-ready
tables; semi-structured data as structured fields plus
text/images/documents with references; and unstructured data as content
that may be indexed for semantic retrieval. Treat vector storage as an
option for document retrieval, not a mandatory store for all
unstructured content. Keep structured observations in a relational
store.

## 7. Data acquisition model: federated connectors

**\[PROPOSED\]** Use a federated acquisition model: - Each
institution/source has a dedicated connector or connector
configuration. - All connectors publish into common raw-ingestion,
validation and canonical-data workflows. - The source-specific connector
handles authentication, pagination, rate limits, formats, retries and
source quirks. - A common ingestion framework handles idempotency, raw
snapshots, run status, validation, staging and publication.

### 7.1 Source groups

**MoSPI / eSankhyiki** - CPI --- primary outcome series. - WPI, where
available through the relevant official portal/source. - IIP. - National
Accounts Statistics. - PLFS. - ASI. - Household Consumption Expenditure
Survey and other relevant surveys. - Other official statistical datasets
discovered through the catalogue.

Do not assume all datasets are at monthly frequency or available at the
geography needed for a specific causal question. Annual/quarterly data
may provide structural context but cannot automatically explain monthly
changes.

**Other Indian official institutions** - RBI / DBIE: interest rates,
exchange rates, monetary and credit indicators, macro-financial
series. - IMD: rainfall, temperature, weather anomalies and gridded
weather products. - Agriculture / AGMARKNET: mandi prices, arrivals,
commodity-market observations. - Department of Consumer Affairs:
retail/wholesale prices for monitored essential commodities. - PPAC:
petroleum and energy statistics. - Other ministries and agencies after
access, licensing, quality and relevance checks.

**International sources for later expansion** - World Bank, IMF, FAO and
other authoritative sources for global commodity, energy, food and
macroeconomic indicators. - International data must be aligned carefully
to Indian reference periods, currencies, units and geography.

**Important:** a source being listed in a catalogue does not guarantee a
stable API. Verify each resource's actual endpoint, access terms,
authentication, update schedule, pagination, data format and operational
reliability. Where API access is unavailable, use approved downloads or
controlled manual ingestion.

### 7.2 Acquisition mechanisms

  -----------------------------------------------------------------------
  Mechanism                           Use
  ----------------------------------- -----------------------------------
  Documented API                      Preferred for repeatable machine
                                      ingestion

  Scheduled file download             For official CSV/Excel/JSON or
                                      other periodic releases

  Incremental retrieval               When source supports date ranges,
                                      pagination or change markers

  Controlled manual upload            For reports, irregular releases or
                                      sources without an automated
                                      endpoint

  Query-triggered acquisition         When IR identifies a required but
                                      unavailable dataset

  Human-approved onboarding           For new sources, uncertain mappings
                                      or restricted data
  -----------------------------------------------------------------------

### 7.3 Refresh strategy

Refresh cadence must follow the source's publication frequency and
release calendar: - CPI: check around official release schedule. - Daily
market prices: daily where a reliable endpoint is available. - Weather:
according to the selected IMD product. - RBI: per-series frequency. -
Annual surveys: check for new releases, not daily polling.

Support: 1. Scheduled source checks. 2.
Source-announcement/event-triggered checks. 3. Query-triggered
acquisition. 4. Human-triggered acquisition or reprocessing.

Distinguish: - `NO_NEW_RELEASE` --- source checked successfully; no new
data. - `RETRYABLE_FAILURE` --- transient network/provider problem. -
`SCHEMA_CHANGE` --- source structure changed. - `QUALITY_FAILURE` ---
data fetched but failed checks. - `ACCESS_DENIED` ---
authentication/permission issue. - `PARTIAL_LOAD` --- some pages/files
succeeded, others failed. - `SUCCESS` --- fetched, validated and
staged/published according to policy.

Never represent "nothing new" as an ingestion failure.

## 8. Canonical statistical data model

**\[PROPOSED --- priority design work following internship feedback\]**

The database should not be designed only around CPI's current schema.
Use a generic observation model that can represent indicators from
different sources, frequencies, geographies, units and releases.

### 8.1 Logical entities

1.  `DATA_SOURCE`
    -   `source_id`
    -   organisation/publisher
    -   source name and URL
    -   access method
    -   licence/terms
    -   authentication reference (never store secrets directly)
    -   contact/owner
    -   trust/approval status
2.  `DATASET`
    -   `dataset_id`
    -   `source_id`
    -   title and description
    -   subject/domain
    -   indicator family
    -   frequency
    -   supported geography level
    -   units and measurement definitions
    -   coverage start/end
    -   update schedule
    -   access method
    -   schema/spec version
    -   status
3.  `DATASET_RELEASE`
    -   `release_id`
    -   `dataset_id`
    -   source release identifier
    -   publication/release date
    -   reference period covered
    -   release status (provisional/final/revised/etc.)
    -   `revision_of`
    -   raw snapshot/file hash
    -   ingestion run ID
    -   publication/approval state
4.  `INDICATOR`
    -   canonical `indicator_id`
    -   name and definition
    -   measurement type (index, rate, count, price, quantity, share,
        etc.)
    -   unit/scale
    -   calculation definition where applicable
    -   source-specific indicator codes and aliases
    -   base year where relevant
    -   classification context
5.  `OBSERVATION`
    -   `observation_id`
    -   `release_id`
    -   `indicator_id`
    -   `geography_id`
    -   `period_id`
    -   numeric/text value as appropriate
    -   `unit_id`
    -   dimensions/classification keys
    -   observation status/quality flags
    -   source record identifier
    -   nullable reason/status where value absent
6.  `GEOGRAPHY`
    -   stable internal geography ID
    -   name and type
    -   parent relationship where applicable
    -   external source codes and aliases
    -   valid-from / valid-to dates
    -   boundary/version metadata
    -   geometry reference where spatial operations are needed
7.  `TIME_PERIOD`
    -   period ID
    -   start/end
    -   frequency
    -   label
    -   calendar convention
    -   timezone where relevant
8.  `UNIT`
    -   unit ID
    -   label and symbol
    -   dimension (mass, currency, index points, length, etc.)
    -   conversion rules where valid
    -   scale
9.  `CLASSIFICATION`
    -   classification system and version
    -   nodes/codes/labels
    -   parent-child relationships
    -   validity dates
    -   crosswalks between classification versions
10. `INGESTION_RUN`
    -   run ID
    -   source/dataset
    -   connector/spec version
    -   request parameters
    -   start/end times
    -   status
    -   fetched/accepted/rejected counts
    -   errors and retry history
    -   payload hashes
    -   operator/agent identity
11. `RAW_SNAPSHOT`
    -   immutable raw response/file location
    -   content hash
    -   retrieval timestamp
    -   source URL/request identifier
    -   format and metadata
    -   retention/access controls
12. `TRANSFORMATION`
    -   transformation ID and version
    -   input release/snapshot IDs
    -   output dataset/release IDs
    -   code/config version
    -   operation and parameters
    -   aggregation/interpolation/mapping assumptions
    -   execution time and validation results
13. `DATASET_RELATION` / `CROSSWALK`
    -   source and target datasets/geographies/classifications
    -   relation/mapping type
    -   mapping method
    -   confidence/quality
    -   validity interval
    -   evidence/provenance
14. `APPROVAL`
    -   entity/release being approved
    -   reviewer
    -   decision
    -   timestamp
    -   comments
    -   approval policy version
15. `EVIDENCE_ITEM`, `QUERY_RUN`, `EVALUATION_CASE`
    -   for query-level evidence, execution trace and repeatable
        evaluation.

These are logical entities. A practical PostgreSQL design can combine
tables where appropriate and use JSONB for genuinely variable
source-specific dimensions. Do not put every core field into a JSON
blob.

### 8.2 Observation grain and keys

Define the grain of every dataset explicitly. A logical observation key
may include: - indicator - reference period - geography -
sector/population - classification/item - other dimensions -
release/version

Keep release identity separate from the logical observation dimensions
so revisions can be preserved. Define unique constraints appropriate to
each dataset's actual grain.

### 8.3 Temporal alignment

Preserve native frequency and original observations. Derived
aggregations are separate derived series: - daily rainfall → monthly
accumulated rainfall, monthly mean, rainy-day count (these are different
measures). - daily mandi prices → monthly mean/median/modal price or
volatility, with market coverage and weighting choices recorded. - daily
fuel prices → monthly average or end-of-month price, with chosen method
recorded.

Never silently interpolate, forward-fill, or aggregate. Record
transformation code/version, parameters, input release, output release
and assumptions. Do not pretend a quarterly or annual variable is
monthly merely to make it fit a causal model.

### 8.4 Geographic harmonisation

Geography levels may differ: - country - state/UT - district -
market/mandi - grid cell / station / coordinates

Use stable internal IDs, external code crosswalks, aliases, boundary
versions and validity dates. District boundaries/names change.
Grid-based weather observations do not automatically map to districts.
If spatial aggregation is used, record the method and weights.

### 8.5 Units and measurement definitions

Distinguish index points, inflation rates, commodity prices, physical
quantities, rainfall, rates and shares. Store unit and measurement
definition explicitly. A CPI index and CPI year-on-year inflation are
separate measures. A unit conversion must be explicit and dimensionally
valid.

### 8.6 Release vintage and revisions

Store both: - `reference_period`: what time the observation describes. -
`release_date`: when it became available.

Preserve provisional, final and revised values. Provide: - a
current/latest approved view; - an as-of-date view for historical
information availability; - release-to-release comparison.

A final release supersedes provisional in the current view but does not
erase it.

### 8.7 Raw, staging and curated zones

Recommended logical zones: 1. **Raw:** immutable original
payloads/files. 2. **Staging:** parsed, mapped and validated candidate
records. 3. **Curated:** approved canonical observations. 4.
**Derived:** transformed/aggregated indicators with lineage.

### 8.8 Storage strategy

**\[PROPOSED\]** - PostgreSQL for canonical observations, metadata,
releases, source registry, ingestion runs, provenance and query
records. - Object/file storage for immutable raw files and large
documents. - Optional pgvector/full-text search for official document
retrieval only when it demonstrably helps. - Graph representation can
initially be PostgreSQL edge tables or a graph database; choose based on
traversal needs and deployment constraints. - Do not introduce a
separate vector database for numeric statistical observations.

## 9. Layer 1 components

1.  Source Registry.
2.  Dataset Registry / Catalogue.
3.  Connector Framework.
4.  Raw Data Repository.
5.  Parsing and Standardisation Engine.
6.  Validation and Quality Engine.
7.  Canonical Statistical Store.
8.  Provenance and Version Manager.
9.  Dataset Discovery Service.
10. Scheduling / Event / Query-triggered Acquisition.
11. Human Approval and Quarantine.

**Dataset Discovery Service vs Connector Framework:** discovery
determines what dataset is required and where it may be found; connector
framework actually obtains it.

## 10. Layer 1 ingestion workflow

``` text
REGISTER / DISCOVER SOURCE
  -> LOAD SOURCE SPEC
  -> DISCOVER DATASET METADATA
  -> PROPOSE SCHEMA / CODE MAPPING
  -> HUMAN APPROVAL IF REQUIRED
  -> PLAN FETCH (BOUNDS, DATE RANGE, PAGINATION)
  -> FETCH API / FILE
  -> STORE IMMUTABLE RAW SNAPSHOT
  -> PARSE
  -> NORMALISE TO CANONICAL MODEL
  -> VALIDATE SCHEMA / VALUES / GRAIN / COVERAGE
       |-- PASS -> STAGE RELEASE -> APPROVAL/PUBLISH -> CURATED STORE
       |-- RETRYABLE FAILURE -> RETRY WITH BACKOFF
       |-- SCHEMA CHANGE -> QUARANTINE + REVIEW
       |-- QUALITY FAILURE -> QUARANTINE + REVIEW
       |-- NO NEW RELEASE -> RECORD NO-CHANGE
  -> UPDATE DATASET CATALOGUE
  -> NOTIFY LAYER 2 / INVALIDATE AFFECTED SEMANTIC ARTIFACTS
```

## 11. Source specification

Use declarative, versioned source specifications rather than embedding
API details in prompts. A spec should describe: - source and dataset
IDs - publisher and URL - API endpoint or file location - method and
parameters - authentication secret reference - pagination - rate limits
and retry policy - expected format/envelope/schema - update schedule -
release status policy - validation checks - mapping rules -
licence/access constraints

An illustrative spec is in the PRD appendix. Verify live endpoint
contracts before implementation; never treat an example endpoint as a
confirmed current API.

------------------------------------------------------------------------

# PART IV --- LAYER 2: SEMANTIC INTELLIGENCE

## 12. Purpose and components

Layer 2 gives datasets machine-readable meaning and relationships. It
has three components:

A. Ontology Generation and Management.\
B. Causal Relationship Discovery and Verification.\
C. Knowledge Graph Integration.

**\[DECIDED\]** The final output of Component C is the Unified Knowledge
Graph.

## 13. Component A --- Ontology Generation and Management

**\[DECIDED\]** Use NVIDIA Auto Ontology as the foundation. Do not
redesign Component A for now. Its generated ontology requires validation
and targeted manual refinement because it is not assumed to be perfectly
accurate.

Workflow: 1. Receive dataset schema, metadata, sample data and existing
ontology. 2. Analyse tables, columns, types, keys and descriptions. 3.
Run NVIDIA Auto Ontology. 4. Generate concepts, attributes, metrics,
hierarchies and semantic relationships. 5. Map concepts to physical
tables/columns/codes. 6. Validate missing concepts, wrong mappings,
inconsistent definitions and relationships. 7. Refine targeted areas;
involve domain expert when needed. 8. Publish a validated ontology model
with canonical concept IDs and provenance.

Example mappings (illustrative): - Observation Period ↔ month. - Index
Value ↔ index_value. - Sector ↔ sector. - CPI Item ↔ item_code.

Output: validated ontology definitions, canonical concept IDs, physical
schema mappings, semantic relationships, metric definitions and
provenance.

Do not confuse ontology structure with economic causality.

## 14. Component B --- Causal Relationship Discovery and Verification

### 14.1 Purpose

Discover candidate relationships between statistical variables, test and
assess evidence, and publish structured relationship artifacts with
uncertainty and provenance.

### 14.2 Candidate tools

-   `pgmpy`: Bayesian networks and causal discovery methods such as
    PC/GES, subject to assumptions and data suitability.
-   `statsmodels`: time-series/econometric tests such as ADF/KPSS,
    cointegration, Granger, VAR and regression methods.
-   `pandas` / NumPy: data preparation and transformations.
-   Custom Python modules: evidence aggregation, validation, provenance
    and status classification.
-   NetworkX optional for in-memory graph operations; final unified
    graph construction remains Component C.
-   LangGraph optional for orchestration only if it adds useful
    state/retry/human-review behaviour; deterministic Python workflow is
    acceptable.

Do not use all algorithms indiscriminately. Select methods according to
sample size, variable type, time frequency, assumptions and research
question.

### 14.3 Workflow

1.  **Dataset selection:** CPI and plausible complementary variables;
    check coverage, frequency, geography, units, measurement definitions
    and sample length.
2.  **Data preparation:** align periods, geography and frequency; handle
    missingness, outliers, seasonality and transformations; record lags;
    do not fabricate frequency.
3.  **Expert knowledge integration:** plausible/forbidden edges,
    temporal ordering and domain constraints; expert knowledge is not
    proof.
4.  **Causal discovery:** PC/GES or other suitable method; retain
    partially directed/uncertain edges where direction is not
    identifiable.
5.  **Statistical/econometric verification:** choose suitable tests.
    Granger indicates predictive precedence, not real-world causation.
6.  **Enhanced Evidence Assessment:** include statistical evidence,
    expert knowledge, confounder assessment, robustness, effect
    estimation if identifiable, temporal/lag properties and data
    quality.
7.  **Relationship classification:** keep relation type separate from
    evidence status.
8.  **Publish causal relationship artifacts:** endpoints, canonical IDs,
    relation type, evidence, scope, assumptions, limitations, methods
    and provenance.

### 14.4 Relationship types and evidence statuses

Proposed relation types: - `PART_OF`: structural
hierarchy/composition. - `CORRELATED_WITH`: statistical association. -
`PREDICTS`: predictive relationship. - `INFLUENCES`: candidate causal
influence. - `CAUSES`: causal effect supported under defensible
identification assumptions.

Proposed evidence statuses: - `REJECTED` - `ASSOCIATION_SUPPORTED` -
`CAUSAL_HYPOTHESIS` - `CAUSAL_EFFECT_SUPPORTED`

Relation type describes what kind of relationship is asserted; evidence
status describes how strongly it is supported. Do not conflate them.

### 14.5 Four evidence-assessment enhancements

These were accepted in discussion as extensions of the existing Evidence
Assessment stage, not new top-level components.

**A. Confounder assessment** - Identify plausible common causes using
graph structure, direction, time ordering and domain knowledge. - A
common neighbour is only a candidate confounder. - A shared effect,
mediator or collider must not be automatically treated as a
confounder. - Record candidate confounders, adjustment decision and
unresolved concerns.

**B. Robustness / stability testing** Evaluate candidate relationships
across: - different time windows; - different geographies where data
permit; - reasonable lag choices; - alternative model specifications; -
bootstrap/resampling or sample splits.

Record stability, sensitivity, sample sizes and failed specifications.
Do not treat repeated correlated tests as independent evidence.

**C. Causal effect estimation** Where identification is defensible,
estimate effect size and uncertainty using an appropriate design: -
regression adjustment; - difference-in-differences; - instrumental
variables; - structural causal models; - counterfactual analysis.

Do not run every method by default. Select according to design and
assumptions. Record estimate, uncertainty interval, method, assumptions,
diagnostics, limitations and why estimation was or was not attempted.

**D. Temporal and lag-aware relationships** Record: - lag value and
unit; - observation frequency; - temporal ordering; -
effective/reference period; - contemporaneous vs delayed relationship; -
geography and population scope.

### 14.6 Evidence dimensions

Each candidate relationship should carry: - statistical evidence; -
expert/domain evidence; - confounder assessment; -
robustness/stability; - causal effect estimate if identifiable; -
temporal and lag assessment; - data quality and coverage; - methods,
parameters and assumptions; - provenance and version.

### 14.7 Illustrative relationship record

``` json
{
  "source": "fuel_prices",
  "target": "transport_inflation",
  "relation_type": "INFLUENCES",
  "evidence_status": "CAUSAL_HYPOTHESIS",
  "properties": {
    "lag": {"value": 2, "unit": "months"},
    "temporal_scope": "2025-01_to_2026-10",
    "geography": "India"
  },
  "evidence_assessment": {
    "statistical": "supported",
    "expert_knowledge": "supported",
    "confounders": "unresolved",
    "robustness": "partially_stable",
    "causal_effect": {
      "estimated": false,
      "reason": "Identification assumptions not established"
    }
  },
  "constraints": {"causal_claim_allowed": false}
}
```

Illustrative only; final schema requires validation.

## 15. Component C --- Knowledge Graph Integration

Purpose: integrate the validated ontology model and causal relationship
artifacts into one Unified Knowledge Graph.

**\[DECIDED\]** Do not maintain two separate production graphs and merge
them later. A and B produce validated graph/model artifacts; C
reconciles and materialises the unified graph.

Workflow: 1. Receive ontology artifact from A and causal relationship
artifacts from B. 2. Match endpoints using canonical concept IDs. 3.
Create/reuse nodes. 4. Add ontology and causal relationships. 5. Merge
same-meaning relationships while preserving multiple evidence/provenance
records. 6. Keep different meanings as distinct typed edges. 7. Preserve
conflicts; do not silently overwrite. 8. Attach evidence, methods,
scope, assumptions, limitations and provenance. 9. Validate unresolved
references, duplicates, conflicts and structural inconsistencies. 10.
Publish a new Unified Knowledge Graph version.

Graph naming: - Component A output: **Ontology Graph** / ontology
model. - Component B output: **Causal Graph** / causal relationship
artifact. - Intermediate conceptual combination: **Integrated Semantic
Graph**. - Component C output: **Unified Knowledge Graph**.

Example: - `Transport CPI PART_OF Headline CPI` is structural. - A
distinct `Transport Costs INFLUENCES Transport CPI` edge may coexist if
supported. - Do not reinterpret hierarchy as causality.

### 15.1 Incremental updates

When new dataset D arrives: 1. A maps new concepts and aligns them to
existing canonical concepts. 2. B evaluates new-new and new-existing
relationships. 3. Existing old-old relationships are not rediscovered by
default. 4. Selectively reassess old-old edges if new variables reveal
confounding or change interpretation. 5. C incrementally updates the
Unified Knowledge Graph. 6. Preserve graph history and provenance. 7.
Notify IR that the semantic version changed.

## 16. Semantic versioning and provenance

Version independently: - ontology model / Ontology Graph; - causal
analysis / Causal Graph artifact; - Unified Knowledge Graph.

Each graph version records parent version, input ontology version,
causal analysis version, changes, validation and publication state.

Two distinct histories: - **Artifact versioning:** which state/version
is current. - **Evidence provenance:** which datasets, source releases,
transformations, algorithms, parameters, assumptions and reviewers
produced it.

Potential tooling: - Git for code/config/schemas. - DVC for file-based
artifacts if useful. - PostgreSQL registry for versions, dependencies,
provenance and publication state. - Graph snapshots/exports or
graph-native versioning for graph state. DVC does not automatically
version a live graph database.

------------------------------------------------------------------------

# PART V --- LAYER 3: INFORMATION RETRIEVAL

## 17. Purpose

Turn natural-language questions into precise, reproducible,
evidence-grounded answers.

The IR layer must not be treated as only vector RAG or text-to-SQL. It
requires: - ontology retrieval; - dataset discovery; - SQL/API access; -
deterministic statistical computation; - graph traversal; - evidence and
claim validation; - grounded answer generation.

## 18. Existing NVIDIA Auto Ontology foundation

**\[CURRENT DESIGN BASIS --- verify against exact repository version\]**
The existing NVIDIA Auto Ontology retrieval foundation includes
ontology-aware retrieval, a ReAct answering workflow, SQL tools such as
retrieval/run/submit stages, and answerability checks. The project A/B
report identifies relevant code paths including
`auto_ontology/retrieval/text_to_sql/react/`, `run_sql.py`,
`prompts.py`, and causal validation logic.

Do not assume the current checked-out repository has exactly the same
files, function signatures or tool registration interfaces as public
documentation or the experiment worktree. Inspect the exact repo commit
before editing.

**\[DECIDED\]** Customise/extend the existing IR foundation rather than
replacing the whole engine without evidence.

## 19. Proposed improved IR architecture

Five main components:

1.  Query Understanding and Intent Classification.
2.  Statistical Query Planning and Dataset Retrieval.
3.  Data Retrieval and Statistical Execution.
4.  Semantic and Causal Reasoning.
5.  Evidence Assembly, Answer Generation and Validation.

### 19.1 Component 1 --- Query Understanding

Classify intents: - `LOOKUP` - `COMPARISON` - `TREND` - `EXPLANATION` -
`CAUSAL_ANALYSIS` - `PREDICTION` - `METHODOLOGY` - `DATA_QUALITY` /
`AVAILABILITY` as needed.

Extract: - indicator and category; - geography and geographic level; -
period and comparison period; - frequency; - measurement (index, YoY,
MoM, absolute price, rate); - sector/population; - base year; -
provisional/final/release vintage; - requested explanation or prediction
scope.

Resolve ambiguity. Example: "Did inflation increase in June?" does not
specify YoY vs MoM. Ask or use explicit prior context; do not silently
assume.

### 19.2 Component 2 --- Statistical Query Planner

This is a key custom addition.

The planner converts the parsed question into a typed, machine-checkable
plan: - required indicators/concepts; - datasets and release
requirements; - filters/dimensions; - statistical operations; - required
graph traversal; - expected output; - validation requirements; -
missing-data policy.

Example:

``` json
{
  "intent": "COMPARISON",
  "indicator": "CPI_INFLATION",
  "category": "FOOD_AND_BEVERAGES",
  "geography": "ALL_INDIA",
  "sector": "COMBINED",
  "period": {"start": "2025-01", "end": "2025-06"},
  "measurement": "YOY_INFLATION",
  "required_datasets": ["CPI"],
  "operations": [
    "retrieve_monthly_observations",
    "compare_periods",
    "calculate_change"
  ],
  "semantic_traversal_required": false
}
```

Illustrative only. The schema must be implemented and validated.

The planner should: 1. Determine datasets and concepts. 2. Check
source/catalogue availability, coverage, frequency and grain. 3. Select
deterministic tools. 4. Decide whether Layer 2 graph evidence is
required. 5. Request missing datasets from Layer 1. 6. Produce a typed
execution plan before running tools.

### 19.3 Component 3 --- Context/Data Retrieval and Statistical Execution

Retain NVIDIA ontology retrieval and safe SQL tools where possible, and
extend with: - dataset catalogue lookup; - source/release selection; -
SQL/API observation retrieval; - deterministic statistical functions; -
graph evidence retrieval tool.

Separate: A. Ontology retrieval --- concepts, definitions, mappings,
metrics, join paths. B. Dataset retrieval --- actual observations and
release versions. C. Graph evidence retrieval --- nodes, edges,
statuses, temporal scope, provenance.

Use deterministic tools for: - filtering and aggregation; - CPI
inflation calculations; - period comparisons; - percentage changes; -
trend analysis; - appropriate statistical tests; - forecasting only when
supported.

The LLM chooses the operation and interprets results; it does not invent
numerical outputs.

### 19.4 Component 4 --- Semantic and Causal Reasoning

For causal/explanatory questions: 1. Retrieve relevant Unified Knowledge
Graph paths. 2. Identify relationship type and evidence status for every
edge. 3. Retrieve edge evidence, confounder assessment, robustness,
effect estimates, lag and scope. 4. Check geography and period match the
question. 5. Retrieve actual observations for the variables. 6. Compare
temporal movement and graph evidence. 7. Preserve uncertainty and
unresolved confounding.

Do not treat a graph path as proof of a causal chain. A candidate
`INFLUENCES` edge with `CAUSAL_HYPOTHESIS` status cannot be phrased as
an established cause.

### 19.5 Component 5 --- Evidence Assembly and Answer Validation

Validators: - **Data validator:** correct observations, periods,
geography, units, base year, release status and compatibility. -
**Statistical validator:** calculations, transformations, comparison
logic and method assumptions. - **Claim validator:** each numerical,
explanatory and causal claim supported by evidence of appropriate
strength.

Evidence bundle should include: - dataset and source; - release/version
and status; - observation identifiers; - SQL/API query; - calculations
and transformations; - ontology and graph versions; - graph edge IDs and
evidence; - limitations and uncertainty.

Answer contract: - direct answer; - values and units; -
time/geography/measurement context; - sources and release status; -
method/calculation; - graph evidence where used; -
caveats/limitations; - abstention or clarification where evidence is
insufficient.

## 20. Recommended way to customise NVIDIA IR

**\[PROPOSED\]** Use a custom orchestration layer around Auto Ontology
first. Avoid rewriting the full ReAct retrieval engine until repository
inspection shows it is necessary.

Retain where useful: - ontology `retrieve`; - SQL schema/table/column
validation; - `run_sql`; - `submit`; - answerability check; - existing
ReAct tool loop.

Add: - richer statistical intent schema; - typed statistical query
planner; - dataset availability/catalogue tool; - Layer 1 acquisition
handoff; - deterministic calculation tools; - Unified Knowledge Graph
traversal tool; - evidence-bundle assembler; - statistical and causal
claim validators.

Suggested responsibility boundary: - NVIDIA: ontology-aware retrieval
and grounded database interaction. - Custom orchestration: statistical
intent, query planning, dataset acquisition coordination, graph
evidence, deterministic statistics and answer validation.

Do not create one LLM agent for every box. Use LLMs for query
interpretation, planning and answer wording; use deterministic tools for
data retrieval, calculations, graph constraints and validation.

## 21. IR example workflow

Question: "Why did food inflation in India increase between January and
June 2025, and which factors contributed the most?"

1.  Parse intent as trend + explanation + factor assessment.
2.  Resolve measurement (YoY or MoM); ask if unclear.
3.  Identify geography, category and period.
4.  Find CPI and candidate complementary datasets.
5.  Check frequency, geographic grain, units, period coverage and
    release status.
6.  Request missing data from Layer 1 if needed.
7.  Retrieve observations and compute inflation changes.
8.  Retrieve graph paths and evidence statuses.
9.  Check temporal alignment and plausible lag.
10. Compare observations with candidate explanations.
11. Rank contributions only if a defensible causal
    attribution/effect-estimation method supports it.
12. Validate every number and causal claim.
13. Generate answer with sources and caveats.

"Biggest price movement" is not the same as "largest causal
contribution."

------------------------------------------------------------------------

# PART VI --- CROSS-LAYER DATA AND CONTROL FLOW

## 22. Normal query

``` text
User question
  -> IR: understand and plan
  -> IR: retrieve dataset/metadata from Layer 1 catalogue
  -> IR: retrieve observations
  -> IR: calculate
  -> IR: retrieve graph evidence from Layer 2 if needed
  -> IR: validate values and claims
  -> grounded answer
```

## 23. Missing dataset / on-demand acquisition

``` text
IR identifies missing dataset
  -> Dataset Discovery Service searches registered sources/catalogues
  -> source connector acquires data
  -> raw snapshot preserved
  -> normalisation and validation
  -> release staged and approved
  -> canonical store/catalogue updated
  -> Layer 2 receives dataset update
  -> A maps ontology concepts
  -> B evaluates new-new and new-existing relationships
  -> C publishes new Unified Knowledge Graph version
  -> IR resumes original query using new data/graph version
```

If source discovery, access or validation fails, IR must explain the gap
and not silently proceed as if the dataset existed.

## 24. Incremental updates and invalidation

New data may affect: - current observations; - derived series; -
ontology mappings; - causal relationship evidence; - graph paths; -
cached query plans/answers.

Use dependency tracking to identify affected artifacts. Recompute only
affected transformations/edges by default. Reassess old-old
relationships selectively when a new variable may reveal confounding or
change interpretation.

------------------------------------------------------------------------

# PART VII --- DATASET STRATEGY FOR CPI / INFLATION

## 25. Candidate complementary data families

These are candidates, not a claim that every source is already
integrated or causally useful.

  ---------------------------------------------------------------------------------------
  Dataset family       Potential source  Potential role              Main caveats
  -------------------- ----------------- --------------------------- --------------------
  CPI                  MoSPI             Outcome and category/item   Release status,
                                         inflation                   hierarchy, weights,
                                                                     base year

  WPI                  Official WPI      Upstream/wholesale price    Different basket,
                       publisher /       context                     coverage and
                       eSankhyiki where                              frequency
                       available                                     

  IIP                  MoSPI             Industrial production       Monthly, but not a
                                         context                     direct price driver

  National Accounts    MoSPI             Output, consumption and     Quarterly/annual
                                         macro context               grain

  PLFS                 MoSPI             Labour market and           Periodicity and
                                         employment context          survey design

  HCES                 MoSPI             Household consumption       Survey period, not
                                         structure/weights/context   necessarily monthly

  Rainfall/weather     IMD               Agricultural supply         Spatial resolution,
                                         conditions                  daily/grid to
                                                                     district/state
                                                                     mapping

  Mandi                AGMARKNET         Commodity market prices and Market coverage,
  prices/arrivals                        supply                      daily observations,
                                                                     missingness

  Retail/wholesale     Department of     Commodity price signals     Definitions/market
  essential prices     Consumer Affairs                              coverage differ from
                                                                     CPI

  Fuel/energy          PPAC / official   Energy and transport cost   National vs local
                       price sources     context                     prices; product
                                                                     definitions

  Monetary/financial   RBI DBIE          Interest rates, exchange    Mixed frequencies
                                         rates, credit and macro     and causal direction
                                         context                     

  Global commodities   World Bank / FAO  External supply and price   Currency, lags,
                       / IMF etc.        shocks                      global-to-local
                                                                     transmission
  ---------------------------------------------------------------------------------------

## 26. Initial practical source subset

**\[PROPOSED\]** For a demonstrator, begin with: 1. CPI from MoSPI. 2.
One food-market dataset (AGMARKNET or another verifiable official
commodity price source). 3. One weather dataset (IMD rainfall) if its
spatial/time resolution can be aligned. 4. Optionally fuel prices or WPI
after source access and scope are confirmed.

This is a demonstration scope, not a scientifically complete inflation
model. Pick variables according to a clearly stated mechanism, not just
availability.

## 27. Dataset selection protocol for causal work

Before including a dataset, assess: - conceptual relevance to the causal
mechanism; - source credibility and access rights; - indicator
definition; - temporal frequency and coverage; - geographic
resolution; - units and measurement; - missingness and revision
history; - sufficient sample size; - compatibility with CPI outcome; -
plausible lag; - potential confounders; - whether the variable is a
mediator, confounder, outcome or proxy; - whether the proposed causal
effect is identifiable.

Maintain a dataset suitability record with inclusion/exclusion
rationale. Avoid high-dimensional indiscriminate causal discovery.

------------------------------------------------------------------------

# PART VIII --- TECHNOLOGY AND IMPLEMENTATION GUIDANCE

## 28. Candidate stack

The PRD proposes a Python-first architecture. The exact choices remain
proposals until tested against the existing repository and deployment
constraints.

-   Python.
-   FastAPI for service/API.
-   PostgreSQL for observations, metadata, versions, provenance and
    query runs.
-   Pydantic and Pandera (or equivalent) for typed contracts and tabular
    validation.
-   NVIDIA Auto Ontology for ontology generation/retrieval foundation.
-   pgmpy for selected causal discovery methods.
-   statsmodels for selected time-series/econometric methods.
-   pandas / NumPy for transformations.
-   Neo4j or PostgreSQL edge tables for graph representation; choose
    based on real traversal needs.
-   LangGraph only if explicit state, retry, branching and human
    interrupts justify it.
-   FastMCP or equivalent typed tool interface where appropriate.
-   pgvector/full-text for documents only if semantic retrieval
    demonstrates value.
-   Model router for a small model and stronger fallback, based on
    evaluation.

Do not add infrastructure for appearance. Start with a simple
operational topology and expand only when required.

## 29. Model boundary

LLM is suitable for: - natural-language intent understanding; - concept
and schema interpretation suggestions; - query planning with constrained
output; - selecting tools; - summarising evidence; - answer wording.

Deterministic code is preferred for: - API/file acquisition; -
pagination, retries and rate limits; - schema/value validation; -
deduplication/idempotency; - SQL execution; - statistical
calculations; - unit conversions; - graph edge/status constraints; -
numerical verification; - provenance/versioning; - access control.

Human approval: - new source registration; - uncertain field mappings; -
quality/schema failures; - publication where required; - high-impact or
unsupported causal interpretation.

## 30. Suggested repository structure

The PRD appendix contains a more detailed proposed tree. A conceptual
structure:

``` text
project/
  apps/
    api/
    ui/
  layers/
    data/
      source_registry/
      connectors/
      ingestion/
      standardisation/
      validation/
      catalogue/
      provenance/
    semantic/
      ontology/
      causal_discovery/
      evidence_assessment/
      graph_integration/
      versioning/
    ir/
      query_understanding/
      query_planning/
      retrieval/
      statistical_execution/
      graph_reasoning/
      answer_validation/
  tools/
  schemas/
  configs/
    sources/
    datasets/
    models/
  tests/
    unit/
    integration/
    golden/
    failure_injection/
  evals/
  docs/
```

------------------------------------------------------------------------

# PART IX --- EVALUATION, GUARDRAILS AND OPERATIONS

## 31. Data-layer evaluation

-   Schema validity.
-   Completeness and expected coverage.
-   Duplicate logical keys.
-   Correct release/version handling.
-   Correct geography and classification codes.
-   Unit validity.
-   Missingness and outlier checks.
-   Idempotent repeat ingestion.
-   No-new-release vs failure distinction.
-   Pagination completeness.
-   Retry/rate-limit handling.
-   Raw payload hash and provenance.
-   Revision preservation.
-   Derived-data reproducibility.

## 32. Semantic-layer evaluation

-   Ontology concept accuracy.
-   Physical mapping accuracy.
-   Hierarchy correctness.
-   Duplicate/alias resolution.
-   Canonical ID alignment.
-   Edge-type correctness.
-   Causal discovery stability.
-   Confounder assessment quality.
-   Lag/temporal validity.
-   Effect-estimation diagnostics where attempted.
-   Evidence/provenance completeness.
-   Graph consistency and incremental update correctness.

## 33. IR evaluation

Test: - factual lookup; - comparisons; - trends; - hierarchy; -
ambiguity; - methodology; - data-quality; - causal explanation; -
missing data; - unsupported causal claims; - release revisions; - wrong
unit/geography/frequency; - prediction where data are insufficient.

Metrics: - query-plan accuracy; - dataset retrieval precision/recall; -
SQL correctness; - numerical accuracy; - evidence relevance; - causal
claim correctness; - refusal/clarification accuracy; - provenance
completeness; - latency and tool/model cost.

Compare baseline NVIDIA IR with modified IR using same questions, data,
model, settings and controlled runtime. Avoid concurrency asymmetry,
hidden retries, stale vectors and semantic-index contamination.

## 34. Failure injection

Test: - API timeout; - rate limit / 429; - partial pagination; -
malformed file; - schema drift; - duplicate release; - changed
classification code; - missing period; - missing geography; -
conflicting provisional/final records; - stale semantic vectors; - graph
node without ontology mapping; - graph edge with rejected evidence; -
unsupported causal answer; - database unavailable; - model unavailable.

The system should retry, quarantine, ask, qualify or abstain according
to failure type. It should not silently fabricate or skip.

------------------------------------------------------------------------

# PART X --- EXPERIMENTAL RESULTS AND LESSONS

## 35. Causal Semantic Layer A/B experiment

The detailed final report is preserved in Appendix D. Key facts:

-   30 questions; same `mospi_ab` database with 11 physical tables
    including five causal tables.
-   Baseline: 6 semantic terms, 37 attributes, 8 semantic FKs.
-   Treatment: baseline plus 5 causal terms, 122 attributes, 10 semantic
    FKs.
-   Models: NVIDIA Nemotron 3.5 Lightning 30B A3B, Embed 1B, Rerank 8B.
-   Original run: both 18/30 strict correct.
-   After-fix rerun: baseline 16/30 (53.3%), treatment 19/30 (63.3%).
-   Paired exact McNemar p=0.5811; not statistically significant.
-   Seven new causal questions: baseline 2/7, treatment 4/7; p=0.5; not
    statistically significant.
-   Only one relationship was classified `CAUSAL_HYPOTHESIS`; none
    `CAUSES`.
-   Granger-supported edges and Pearson associations were tracked as
    distinct populations.
-   Five of eight `PREDICTS` edges were unstable across sample halves.
-   Stationarity evidence was weak; 8/39 log-change series passed ADF.
-   138 focused tests passed for relevant fixes.

### 35.1 Critical engineering lessons

1.  Stale semantic vectors can leak terms across baseline/treatment
    configurations even after catalogue deletion.
2.  Automatic semantic recompilation at startup can contaminate an
    experimental arm.
3.  Deleting catalogue rows must also delete corresponding semantic
    vectors.
4.  Causal relation type and evidence status must remain distinct.
5.  `q_value` is an adjusted significance measure, not association
    strength.
6.  Granger predictive precedence is not proof of causation.
7.  Do not combine counts from different populations (468 ordered-pair
    Granger tests vs 21 total supported mixed records).
8.  Small evaluation samples and few discordant pairs cannot support
    strong significance claims.
9.  Experiment isolation, fixed runtime and reproducible configuration
    are essential.

### 35.2 Honest interpretation

The treatment's score improved numerically in the rerun, but the
experiment did not establish a statistically significant accuracy
improvement. It evaluates adding causal semantic information to the
IR/text-to-SQL configuration, not the entire three-layer architecture.
Treat it as an engineering and evaluation lesson, not proof that the
full system is successful.

------------------------------------------------------------------------

# PART XI --- PROJECT STATUS, DECISIONS AND OPEN QUESTIONS

## 36. Decisions reached

-   CPI base 2024=100 is the initial factual anchor.
-   The architecture has three layers: Data Foundation, Semantic
    Intelligence, IR.
-   NVIDIA Auto Ontology remains the foundation for Component A for now.
-   Component B's evidence assessment is extended with confounder,
    robustness, effect-estimation and temporal/lag capabilities.
-   These are extensions within Evidence Assessment, not four new
    top-level agents/components.
-   Component C integrates ontology and causal artifacts into one
    Unified Knowledge Graph.
-   Incremental semantic updates should avoid rediscovering all old-old
    edges by default.
-   Version ontology, causal analysis and unified graph independently.
-   IR should retain NVIDIA retrieval foundations where useful and add
    statistical planning, graph retrieval, deterministic execution and
    evidence validation.
-   Data model should be generic and multi-source rather than CPI-only.
-   Data acquisition should be federated across MoSPI and external
    official sources.
-   Source access methods must be verified individually.
-   Preserve original data, releases, provenance and transformations.
-   LLMs plan and interpret; deterministic tools retrieve, calculate and
    validate.

## 37. Not established as implemented

Unless current code proves otherwise, do not claim these are
completed: - full federated connector framework; - generic canonical
statistical schema; - all external source connectors; - automated source
discovery; - automated on-demand data acquisition; - enhanced causal
evidence assessment; - robustness testing; - causal effect estimation; -
temporal/lag-aware graph edges; - unified graph incremental
versioning; - complete modified IR workflow; - production-grade answer
validation.

The A/B experiment has concrete code changes and tests as described in
its report; do not generalise those changes to the entire proposed
architecture.

## 38. Open questions

### Data

-   Which source datasets are actually required for the first causal
    demonstration?
-   Which MoSPI endpoints and external endpoints are currently
    accessible?
-   What are the access terms, licence and rate limits?
-   Which datasets have sufficient overlapping monthly coverage?
-   Which geographic levels can be aligned?
-   How will raw files and large documents be stored?
-   Which data needs human approval before publication?
-   Which dataset has a stable unique observation grain?

### Data model

-   Which fields belong in canonical relational columns vs
    source-specific JSONB?
-   How will classification versions and geography boundary changes be
    handled?
-   How will multiple measures from one dataset be represented?
-   How will quality flags and missing-value reasons be standardised?
-   How will release-vintage queries be exposed?
-   How will derived series be distinguished from original observations?

### Causal discovery

-   Which target question/mechanism is the first demonstration?
-   What is the minimum sample size and frequency?
-   Which methods are statistically defensible for the available data?
-   How are expert constraints reviewed?
-   How are confounders, mediators and colliders represented?
-   When is effect estimation considered identifiable?
-   How are edge confidence and evidence statuses calibrated?

### IR

-   What exact NVIDIA repository commit/version is being modified?
-   What are the exact function signatures and tool registration points?
-   Can query planning be added around the existing ReAct engine without
    forking?
-   How are graph retrieval and statistical tools exposed?
-   What is the typed query-plan schema?
-   What evidence bundle is required for each answer type?
-   What are the refusal thresholds?

### Operations

-   What is the deployment target?
-   What secrets/authentication mechanism is available?
-   What monitoring and audit logs are required?
-   What is the source connector failure policy?
-   What needs human approval?
-   What are the expected concurrency and latency requirements?

------------------------------------------------------------------------

# PART XII --- RECOMMENDED BUILD ORDER

## 39. Immediate next steps

1.  **Inspect the exact NVIDIA Auto Ontology repository and commit.**
    Map current IR modules, ReAct workflow, retrieval tools, SQL
    validation, semantic compilation and vector lifecycle. Do not guess
    at internal code paths.
2.  **Review current PostgreSQL schema and CPI tables.** Document actual
    physical tables, keys, data grain, dimensions, source codes and
    release semantics.
3.  **Choose one causal demonstration question.** Example: a specific
    food CPI category and geography over a defined monthly period, with
    one plausible complementary variable family.
4.  **Create a dataset inventory.** For each candidate source record
    publisher, URL, access method, frequency, geography, unit, period
    coverage, release schedule, licence and quality concerns.
5.  **Define canonical schema v1.** Implement source, dataset, release,
    indicator, geography, time, unit, observation, ingestion run, raw
    snapshot and transformation/provenance.
6.  **Onboard CPI into the canonical model.** Preserve raw data and
    release status; validate assignment benchmark values.
7.  **Add one complementary dataset.** Choose based on accessible data
    and matching frequency/geography, not convenience alone.
8.  **Extend Component B evidence assessment.** Add confounder review,
    robustness, effect estimation where identifiable and lag-aware
    properties.
9.  **Implement Component C incremental integration.** Preserve
    ontology, causal and unified graph versions.
10. **Map NVIDIA IR extension points.** Implement typed statistical
    query plan, dataset discovery, deterministic calculation, graph
    retrieval and answer validators.
11. **Build a golden evaluation set.** Include factual, comparison,
    trend, ambiguity, causal, missing-data and refusal cases.
12. **Run controlled baseline-vs-modified evaluation.** Record accuracy,
    failure types, evidence correctness, latency and cost.
13. **Document limitations and demo end-to-end.**

## 40. Recommended first milestone

A realistic first vertical slice:

-   CPI loaded and versioned in the canonical observation model.
-   One external/MoSPI complementary dataset onboarded through a
    repeatable connector.
-   Temporal/geographic/unit compatibility checked.
-   Component B produces a small set of candidate relationships with
    explicit evidence status and lag.
-   Component C publishes a versioned Unified Knowledge Graph.
-   IR answers one factual question and one explanation question.
-   The explanation clearly distinguishes observed movement from
    candidate causal influence and cites underlying data/evidence.

This is stronger than a broad demo with many datasets but no reliable
evidence.

------------------------------------------------------------------------

# PART XIII --- REFERENCE APPENDICES

The appendices below preserve the earlier detailed project context, PRD,
original project idea, meeting transcripts and causal A/B report so that
this file can function as a single handover. Some sections overlap with
the consolidated master sections above; the master sections state the
latest design position, while appendices preserve the original detail
and wording.

# APPENDIX A --- Earlier consolidated project context

# AI-First Statistical Intelligence Platform

## Project Context, Architecture Decisions, and Progress So Far

**Context snapshot:** 8 December 2026\
**Purpose:** A handover document capturing the assignment, project
vision, meeting guidance, architecture designed so far, key decisions,
unresolved questions, and current progress.

> **Status note:** This document records the architecture and design
> work completed in discussion. It does not claim that the proposed
> platform, agents, databases, graphs, or workflows have already been
> implemented. The distinction between *designed*, *proposed*, and
> *implemented* is important.

------------------------------------------------------------------------

# 1. Project overview

The project is an **AI-First Statistical Intelligence Platform**
intended to turn India's official statistics into answers people can
trust.

At a high level, a user provides a topic or asks a question. The
platform obtains the relevant data, gives that data semantic meaning,
and uses the data and semantic relationships to answer
questions---including questions that require analysis or investigation
rather than a simple database lookup.

The platform is organised into three layers:

1.  **Layer 1 --- Data Foundation:** discovers, acquires, validates,
    processes, stores, and refreshes data.
2.  **Layer 2 --- Semantic Intelligence:** gives data meaning through an
    ontology and knowledge graph, including carefully qualified
    relationships between concepts and variables.
3.  **Layer 3 --- Information Retrieval (IR):** understands questions,
    plans retrieval and analysis, uses the data and knowledge graph, and
    produces grounded answers.

The intended system is AI-first, but that does **not** mean using an LLM
for every operation. LLMs should be used where language understanding,
planning, or flexible reasoning adds value. Data validation, SQL
execution, calculations, version checks, and other deterministic
operations should be handled by ordinary code wherever possible.

## 1.1 Core example

A straightforward question might be:

> What was India's CPI General inflation in October 2026?

This should be answered by retrieving the correct observation and
reporting its geography, period, base, release status, and source.

A deeper question might be:

> Why did food inflation increase, and what factors may have
> contributed?

CPI provides the factual inflation measurements, but CPI alone cannot
establish the causes. The system may need complementary datasets---such
as wholesale prices, fuel prices, crude oil prices, rainfall, or other
relevant economic indicators---and must evaluate whether those datasets
are sufficiently compatible and whether the evidence supports an
explanation.

------------------------------------------------------------------------

# 2. Assignment brief and constraints

The uploaded assignment document is titled **"Pitch a Layer of an
AI-First Intelligence Platform."**

## 2.1 Assignment expectations

-   Build a **working slice** of one or more layers using MoSPI data in
    approximately one week.
-   Start with **MoSPI eSankhyiki CPI, base 2024 = 100**.
-   Choose the layer or layers where the work can make the biggest
    difference.
-   Demonstrate depth rather than attempting three shallow
    implementations.
-   Use agents, skills, tools, and suitable models where they add value.
-   Include evaluation, guardrails, failure handling, and human approval
    where appropriate.
-   Explain where AI coding assistants were used.
-   Pitch the work as a proposal for the larger platform, with a working
    demo.

## 2.2 Competencies being assessed

1.  Ground-up solutioning.
2.  Agentic AI thinking: agents plan, act, check their work, and
    recover.
3.  Choosing the right model or plain code for each task.
4.  Evaluation and guardrails, including knowing when to stop or
    abstain.
5.  Pitching the prototype and explaining how it fits the larger
    platform.

## 2.3 Important dates in the assignment

-   Briefed: **3 December 2026**
-   Design check-in: **7 December 2026** (15 minutes)
-   Submission: **14 December 2026, 23:59 IST**
-   Pitch: **15 December 2026** (10-minute pitch/demo + 5-minute Q&A)

## 2.4 Required CPI benchmark values

The assignment says the system should reproduce the following eSankhyiki
API values as they stood on **3 December 2026**:

  -----------------------------------------------------------------------
  Geography   Category    Month / release           Index       Inflation
  ----------- ----------- --------------- --------------- ---------------
  All India · CPI         Oct 2026                 110.05           6.09%
  Combined    (General)   (provisional)                   

  All India · CPI         Sep 2026                 109.49           5.54%
  Combined    (General)   (final)                         

  All India · Food and    Oct 2026                 112.78           8.51%
  Combined    beverages                                   

  Tamil Nadu  CPI         Oct 2026                 111.01           7.29%
  · Combined  (General)                                   
  -----------------------------------------------------------------------

**Release-status requirement:** October 2026 was provisional at the time
of the assignment and was expected to become final in the next release
due on 14 December 2026. A reliable system must preserve and communicate
provisional/final status rather than treating every observation as
equally final.

These values are assignment-provided benchmarks. They should still be
checked against the source API during implementation and evaluation.

## 2.5 CPI hierarchy and granularity discussed in the meeting

The meeting clarified that CPI data is not just a small flat table:

-   It has All-India-level observations.
-   It distinguishes rural, urban, and combined sectors.
-   It has broad categories and subcategories.
-   State-level data can go down to item-level detail.
-   The classification hierarchy includes multiple levels, down to
    individual items such as potatoes, tomatoes, or footwear.

The system must resolve the correct level and context. For example, a
question about onion inflation in Tamil Nadu over six months requires
the appropriate state, item, period, sector/series, and measure---not a
broad national headline value.

## 2.6 Assignment guidance on causal explanation

-   CPI should remain the factual foundation.
-   CPI alone cannot prove causes.
-   Complementary datasets may be used to investigate potential
    explanations.
-   The meeting suggested looking for one or two useful supporting
    datasets, potentially from MoSPI or other credible sources.
-   Examples discussed included WPI, fuel prices, crude oil prices, GDP,
    IIP, agriculture-related data, and survey data.
-   The assignment explicitly allows non-MoSPI data if needed to
    demonstrate the causal-analysis concept.
-   Relationships must be labelled honestly: correlation or a hypothesis
    must not be presented as proven causation.

------------------------------------------------------------------------

# 3. Meeting guidance captured from the transcripts

The two uploaded meeting transcripts were reviewed as part of this
summary.

## 3.1 AI-first approach

The project team described an AI-first approach across all three layers:

-   Automated data acquisition.
-   Ability to explore for additional data based on the context of a
    user query.
-   Automated or semi-automated ontology creation and maintenance.
-   Question decomposition and accurate retrieval.
-   Agents and tools with explicit responsibilities.
-   Validation and verification of outputs.

## 3.2 Semantic layer is a major innovation area

The meeting described the semantic layer as complex and potentially a
major area for innovation. The team encouraged exploration of existing
ontology tools and automation rather than assuming everything must be
built manually.

The meeting specifically mentioned NVIDIA Auto Ontology as something to
investigate. The speaker said it had been deployed in production and
described its accuracy as approximately 70--80%, with remaining gaps
requiring refinement. This is a statement made during the meeting, not
an independently verified benchmark in this document.

The suggested direction was to use the automated ontology output as a
starting point and refine it based on results.

## 3.3 LLM role in retrieval

The meeting distinguished two broad query types:

**Factual question** - Understand the requested measure, geography,
category, and period. - Identify the correct table or dataset. -
Construct a query plan and SQL or equivalent retrieval operation. -
Execute deterministic tools. - Validate the returned result. - Return
the answer with traceability.

**Reasoning / causal-investigation question** - Understand the user's
context, such as India/Tamil Nadu, a category, or an individual item. -
Identify potentially relevant complementary datasets. - Use the data
catalogue and semantic context to select datasets. - Check temporal and
geographical granularity. - Retrieve and analyse relevant datasets,
potentially in parallel. - Evaluate evidence and communicate
uncertainty.

The meeting specifically warned that a dataset with annual observations
may not be suitable to explain a monthly CPI movement. The system should
recognise such mismatches and say when the evidence is not adequate.

## 3.4 Scope and prototype advice

The meeting reinforced that the prototype should be ring-fenced around
inflation/CPI while keeping the architecture extensible to the wider
macroeconomic domain.

The eventual platform may need to handle roughly 200--300 macroeconomic
indicators, but the internship prototype should demonstrate a coherent
end-to-end slice rather than attempt the entire universe.

The meeting also clarified that: - If focusing on IR, a meaningful
amount of semantic-layer work is needed. - If focusing on semantic work,
the data layer can be kept simpler. - For the prototype, data can be
loaded into PostgreSQL, Excel, or another simple store if the chosen
focus is not the data layer. - The team wanted a high-level design,
selected focus, intended components, and success criteria for the design
check-in.

## 3.5 Internship details stated in the meeting

The meeting described the internship as expected to start with two
months, with possible extension after review. It was described as paid
and hybrid, with a likely early-January start subject to approvals.
These were meeting statements and should be reconfirmed with the
organisers if needed.

------------------------------------------------------------------------

# 4. Overall architecture

``` text
                 USER / TOPIC / QUESTION
                           |
                           v
              +---------------------------+
              | Layer 3: Information      |
              | Retrieval (IR)             |
              | Understand, plan, retrieve,|
              | reason, validate, answer   |
              +-------------+-------------+
                            |
               uses semantic knowledge
                            |
                            v
              +---------------------------+
              | Layer 2: Semantic          |
              | Intelligence               |
              | Ontology + causal analysis |
              | + graph integration        |
              +-------------+-------------+
                            |
                  consumes data/catalogue
                            |
                            v
              +---------------------------+
              | Layer 1: Data Foundation   |
              | Discover, acquire, validate|
              | process, store, refresh    |
              +---------------------------+
                            |
                            v
              OFFICIAL / COMPLEMENTARY DATA
```

The layers are connected but have distinct responsibilities:

  -----------------------------------------------------------------------
  Layer                   Main responsibility     Main output
  ----------------------- ----------------------- -----------------------
  1\. Data Foundation     Acquire and maintain    Validated datasets,
                          trustworthy datasets    metadata, catalogue,
                                                  provenance

  2\. Semantic            Give datasets shared    Unified Knowledge Graph
  Intelligence            meaning and represent   and associated semantic
                          relationships           artifacts

  3\. Information         Turn questions into     Answer with traceable
  Retrieval               grounded analysis and   data, evidence, and
                          answers                 limitations
  -----------------------------------------------------------------------

------------------------------------------------------------------------

# 5. Layer 1 --- Data Foundation

## 5.1 Purpose

Discover, acquire, validate, process, standardise, store, catalogue, and
refresh statistical datasets.

The data layer should support repeatable and safe loads. It should
preserve source information, release status, revisions, and provenance.

## 5.2 Current high-level component flow

The Data Layer flowchart supplied by the user establishes this
structure:

1.  **External / Official Data Sources**
    -   MoSPI
    -   RBI
    -   IMD
    -   Other sources
2.  **Dataset Discovery & Acquisition**
    -   Discover relevant datasets.
    -   Acquire them from the appropriate source.
    -   Support on-demand acquisition initiated by the IR layer.
3.  **Data Validation**
    -   Validate schema and values.
    -   Check completeness and consistency.
    -   Route validation failures back for correction/re-acquisition.
4.  **Data Processing & Standardisation**
    -   Standardise data into usable forms.
    -   Preserve units, dates, categories, geography, and other
        dimensions.
5.  **Metadata & Provenance**
    -   Record source, dataset details, release information, and
        transformations.
6.  **Data Storage / Dataset Catalogue**
    -   Store the validated data.
    -   Maintain a catalogue that downstream layers can inspect.
7.  **Downstream access**
    -   Semantic Layer (Layer 2)
    -   IR Layer (Layer 3)
8.  **Updates / Revisions**
    -   Track new releases or revisions and feed them into the
        acquisition/update workflow.

## 5.3 On-demand dataset acquisition

A key design decision discussed is that the IR layer may discover it
needs a dataset that is not currently available.

The IR layer should request it from Layer 1. Layer 1 then: 1. Discovers
a suitable source/dataset. 2. Acquires it. 3. Validates it. 4. Processes
and stores it. 5. Publishes its metadata/catalogue entry. 6. Notifies
Layer 2 so the new dataset can be semantically integrated. 7. Allows the
original IR query to resume once the required data and semantic updates
are ready.

This means Layer 1 cannot be treated only as a one-time static loader.
It must support both scheduled refreshes and query-triggered
acquisition.

## 5.4 Data types from the original project idea

The user's initial project idea described three broad data forms:

-   **Structured:** tabular data that can be stored and queried in a
    relational database.
-   **Semi-structured:** data with structured fields and associated
    unstructured content (for example text, images, or documents), where
    structured records may reference the unstructured content.
-   **Unstructured:** content such as text, images, or videos.

The initial idea proposed embeddings/vector storage for unstructured
content and references from semi-structured records. This is an early
concept, not yet a final technology decision. The assignment itself
starts with official statistical datasets, especially CPI, so a vector
database should only be added if the chosen prototype actually needs
document or semantic retrieval.

## 5.5 Current diagram status

A clean horizontal Data Layer diagram has been generated in the
requested visual style. The user's preferred style is described in
Section 12.

------------------------------------------------------------------------

# 6. Layer 2 --- Semantic Intelligence

## 6.1 Purpose

The Semantic Layer gives statistical data meaning beyond the physical
database schema.

A relational database can represent tables, columns, keys, and stored
records. The semantic layer represents what the concepts mean, how they
are classified, how datasets map to those concepts, and what
relationships may exist between variables.

The layer is designed around three components:

-   **Component A --- Ontology Generation and Management**
-   **Component B --- Causal Relationship Discovery and Verification**
-   **Component C --- Knowledge Graph Integration**

The most important architectural decision is that Components A and B
produce structured semantic outputs independently, while Component C
constructs and maintains the integrated graph.

------------------------------------------------------------------------

## 6.2 Component A --- Ontology Generation and Management

### Purpose

Generate, validate, and maintain an ontology that describes statistical
concepts, attributes, metrics, hierarchies, and semantic relationships.

### Foundation

Use **NVIDIA Auto Ontology** as the starting point rather than
rebuilding an ontology-generation system from scratch. The generated
output must be checked and refined; it should not be accepted blindly.

### Workflow

1.  **Dataset onboarding**
    -   Receive datasets, schemas, metadata, and data connections from
        Layer 1.
    -   For incremental updates, receive a newly acquired or updated
        dataset plus the existing ontology model.
2.  **Schema and metadata analysis**
    -   Identify tables, columns, data types, keys, descriptions, and
        available metadata.
3.  **Ontology generation**
    -   Use NVIDIA Auto Ontology to generate concepts, attributes,
        metrics, hierarchies, and semantic relationships.
4.  **Semantic mapping**
    -   Map ontology concepts to physical database tables, columns, and
        values.
    -   Example mappings: Observation Period → `month`; Index Value →
        `index_value`; Sector → `sector`; CPI Item → `item_code`.
    -   These are illustrative field names; actual mappings must use the
        real dataset schema.
5.  **Ontology validation and refinement**
    -   Check missing concepts, incorrect relationships, inconsistent
        definitions, and mapping errors.
    -   Refine or regenerate affected parts rather than rebuilding
        everything unnecessarily.
    -   Use human/domain review where automated validation cannot
        resolve an issue.
6.  **Publish validated ontology model**
    -   Publish ontology definitions, canonical concept IDs, mappings,
        semantic relationships, metrics, and provenance.

### Output

A **validated ontology model**. It is the semantic representation used
by later components.

### Graph naming

The graph representation associated with Component A is called the
**Ontology Graph**.

### Important distinction

Ontology generation describes concepts and semantic structure. It does
not automatically establish economic causation between statistical
variables.

------------------------------------------------------------------------

## 6.3 Component B --- Causal Relationship Discovery and Verification

### Purpose

Discover candidate relationships between statistical variables and
evaluate the evidence before those relationships are added to the
integrated knowledge graph.

The causal component is not simply another ontology generator. It
investigates whether changes in one variable may influence another, and
how strong the available evidence is.

### Proposed tools

  ---------------------------------------------------------------------
  Tool                               Intended use
  ---------------------------------- ----------------------------------
  **pgmpy**                          Causal discovery, Bayesian
                                     networks, conditional independence
                                     tests, expert knowledge
                                     constraints

  **statsmodels**                    Time-series/econometric analysis,
                                     stationarity tests, cointegration,
                                     Granger causality, VAR

  **pandas**                         Data preparation and
                                     transformations

  **Custom Python modules**          Evidence assessment, relationship
                                     classification, provenance and
                                     integration records

  **NetworkX**                       Optional in-memory graph
                                     operations if needed; final graph
                                     materialisation is deferred to
                                     Component C
  ---------------------------------------------------------------------

These are proposed tools, not all confirmed implementation choices. Each
method must be selected based on data properties and the question being
tested.

### Workflow

1.  **Dataset selection**
    -   Select relevant datasets and variables based on the relationship
        being investigated.
    -   Consider CPI, WPI, crude oil, fuel prices, transportation costs,
        rainfall, and other relevant variables.
    -   Check period coverage, frequency, units, geography, and source
        quality.
2.  **Data preparation**
    -   Align time periods, frequencies, units, and geography.
    -   Handle missing values and duplicates.
    -   Apply appropriate transformations.
    -   Check sample size, seasonality, outliers, and potential lags.
    -   Do not fabricate a higher-frequency series from lower-frequency
        data.
3.  **Expert knowledge integration**
    -   Incorporate domain knowledge and constraints.
    -   Examples: plausible temporal order, required/forbidden edges,
        known mechanisms.
    -   Expert knowledge guides discovery; it is not proof that a
        relationship is causal.
4.  **Causal discovery**
    -   Use suitable pgmpy algorithms, initially considering PC and GES.
    -   PC uses conditional-independence information; GES is
        score-based.
    -   Preserve uncertain or partially directed relationships where
        direction is not identifiable. Do not force every candidate into
        a fully directed causal claim.
5.  **Statistical and econometric verification**
    -   Use appropriate methods from pgmpy and statsmodels.
    -   Possible methods include conditional-independence tests, ADF,
        KPSS, cointegration, Granger causality, VAR, and
        stability/resampling checks.
    -   Not every test is suitable for every dataset or relationship.
    -   Granger causality indicates predictive precedence, not
        necessarily real-world causation.
6.  **Evidence assessment**
    -   Evaluate the meaning and limitations of all available evidence.
    -   Consider statistical results, expert knowledge, data
        suitability, possible confounding, direction, identification
        assumptions, and uncertainty.
    -   Do not merely count how many tests passed. Multiple tests using
        the same data are not necessarily independent evidence.
    -   Failure to detect confounding does not prove that no unobserved
        confounders exist.
7.  **Relationship classification**
    -   Assign a relationship type and evidence-based status.
    -   Example relationship vocabulary:
        -   `PART_OF` --- hierarchical or compositional relationship.
        -   `CORRELATED_WITH` --- statistical association.
        -   `PREDICTS` --- predictive relationship.
        -   `INFLUENCES` --- candidate causal influence.
        -   `CAUSES` --- causal effect supported under defensible
            identification assumptions.
    -   These labels are proposed vocabulary and should be formally
        defined and reviewed.

    Example statuses:
    -   `REJECTED`
    -   `ASSOCIATION_SUPPORTED`
    -   `CAUSAL_HYPOTHESIS`
    -   `CAUSAL_EFFECT_SUPPORTED`
8.  **Publish causal relationship artifacts**
    -   Publish source and target concept IDs, relation type, evidence,
        provenance, methods, period/geography, assumptions, limitations,
        and status.

### Example evidence record

``` json
{
  "source": "fuel_prices",
  "target": "transport_inflation",
  "relationship": "INFLUENCES",
  "status": "CAUSAL_HYPOTHESIS",
  "constraints": {
    "causal_claim_allowed": false,
    "direction": "candidate",
    "scope": "observed_period_only"
  },
  "evidence": {
    "expert_knowledge": "supported",
    "pgmpy": "association_found",
    "granger_test": "predictive_relationship_found",
    "confounding": "unresolved"
  }
}
```

This is an illustrative schema, not an observed result.

### Output

A structured collection of evaluated causal relationship artifacts,
ready for integration.

### Graph naming

The graph representation associated with Component B is called the
**Causal Graph**.

### Important scientific guardrail

Association, prediction, Granger causality, and expert plausibility do
not independently prove real-world causation. A `CAUSES` claim requires
a defensible causal identification strategy and documented assumptions.

------------------------------------------------------------------------

## 6.4 Component C --- Knowledge Graph Integration

### Purpose

Combine the validated ontology model and evaluated causal relationship
artifacts into one integrated and maintained knowledge graph.

### Key design decision: graph construction is postponed until integration

We explicitly discussed whether Component A should construct an ontology
graph and Component B should construct a causal graph independently,
then merge them later.

The agreed design is:

-   Component A publishes a validated ontology model / ontology graph
    representation.
-   Component B publishes causal relationship artifacts / causal graph
    representation.
-   Component C aligns and integrates these outputs and materialises the
    unified graph.

The first two components need not each maintain a separate production
graph database. They can publish structured outputs; Component C
performs the physical graph integration.

### Workflow

1.  **Receive component outputs**
    -   Validated ontology model from A.
    -   Evaluated causal relationship artifacts from B.
2.  **Concept alignment**
    -   Match concepts using canonical IDs.
    -   Ensure the same concept is not duplicated merely because it came
        from a different dataset.
3.  **Node construction**
    -   Create new nodes or reuse existing nodes.
4.  **Relationship integration**
    -   Add ontology relationships and causal relationships.
    -   Keep relationship types distinct when their meanings differ.
5.  **Relationship reconciliation**
    -   Merge records when they represent the same relationship meaning,
        preserving multiple evidence/provenance records.
    -   Keep separate typed edges when the meanings differ.
    -   Preserve conflicts; do not silently overwrite them.
6.  **Evidence and provenance attachment**
    -   Attach supporting evidence, data sources, methods, scope,
        assumptions, and limitations.
7.  **Graph validation**
    -   Check unresolved references, duplicate concepts, conflicting
        relationships, and structural consistency.
8.  **Publish unified knowledge graph**
    -   Persist the integrated graph for Layer 3.

### Output

The **Unified Knowledge Graph**, containing: - Statistical concepts and
definitions. - Semantic relationships and hierarchies. - Mappings to
physical tables and columns. - Evaluated causal relationships. -
Evidence, provenance, assumptions, and interpretation constraints.

### Important distinction: ontology relation vs causal relation

For example: - `Transport CPI PART_OF Headline CPI` describes the CPI
aggregation/classification structure. - A relationship expressing that a
change in transport prices contributes to a change in headline inflation
has a different meaning and requires appropriate evidence.

`PART_OF` is not itself a causal relationship.

------------------------------------------------------------------------

## 6.5 Incremental semantic updates when new datasets arrive

A major design decision was made after discussing on-demand acquisition
in Layer 1.

**The semantic layer should support incremental updates rather than
rebuilding the entire ontology and causal model whenever a new dataset
arrives.**

### Example

Assume datasets A, B, and C already exist and have been semantically
integrated. A user asks a question that requires dataset D, which is not
currently available.

1.  Layer 3 identifies that dataset D is needed.
2.  Layer 1 discovers, acquires, validates, and stores D.
3.  Layer 2 is notified that D has been added.
4.  Component A generates and validates the ontology additions for D and
    maps them to existing concepts where appropriate.
5.  Component B investigates relationships:
    -   between variables in D and other variables in D;
    -   between variables in D and relevant existing variables.
6.  Component C integrates the new ontology and causal artifacts into
    the existing Unified Knowledge Graph.
7.  Layer 3 resumes the original query using the updated data and graph.

### Avoid unnecessary rediscovery

The default should be to investigate new-to-new and new-to-existing
relationships, rather than rediscovering every old-to-old relationship.

However, old-to-old relationships must **not** be permanently excluded
from reassessment. A new variable may reveal a potential confounder or
change the interpretation of an existing relationship. In that case,
selectively reassess the affected existing relationships.

### Incremental update principle

Preserve the existing semantic model, add new concepts and
relationships, and selectively revise old records only when new evidence
warrants it.

------------------------------------------------------------------------

# 7. Semantic artifact naming

The following names were agreed for clarity:

  -----------------------------------------------------------------------
  Stage / component     Name                  Meaning
  --------------------- --------------------- ---------------------------
  Component A           **Ontology Graph**    Concepts, definitions,
                                              hierarchies, semantic
                                              mappings and ontology
                                              relationships

  Component B           **Causal Graph**      Candidate/evaluated
                                              relationships between
                                              variables and their
                                              evidence

  Logical combination   **Integrated Semantic The combined ontology and
                        Graph**               causal relationship
                                              representation before final
                                              reconciliation/validation

  Component C output    **Unified Knowledge   The reconciled, validated,
                        Graph**               persisted graph used by
                                              Layer 3
  -----------------------------------------------------------------------

The phrase **Integrated Semantic Graph** can describe the logical
combination of the ontology and causal graph outputs. **Unified
Knowledge Graph** refers to the final integrated artifact after
reconciliation and validation.

------------------------------------------------------------------------

# 8. Versioning strategy

## 8.1 Decision

Version the major semantic artifacts independently---not only the final
graph.

The three versioned artifacts are:

1.  Ontology model / Ontology Graph versions.
2.  Causal analysis / Causal Graph artifact versions.
3.  Unified Knowledge Graph versions.

The final graph version should record exactly which ontology and
causal-analysis versions it depends on.

## 8.2 Example dependency record

``` json
{
  "graph_version": "2.0",
  "ontology_version": "1.1",
  "causal_analysis_version": "1.1",
  "previous_graph_version": "1.0",
  "changes": [
    "Added new statistical concepts",
    "Added evaluated causal relationships",
    "Updated existing relationship evidence"
  ]
}
```

This is an illustrative example.

## 8.3 Two kinds of history

-   **Artifact versioning:** Which version of the ontology, causal
    analysis, or unified graph existed?
-   **Evidence provenance:** Which datasets, transformations,
    algorithms, parameters, assumptions, and source releases produced a
    relationship?

A version tells us which state we are viewing. Provenance tells us how
that state was produced.

## 8.4 Proposed tooling

The proposed lightweight stack is:

  ---------------------------------------------------------------------
  Tool                               Responsibility
  ---------------------------------- ----------------------------------
  **Git**                            Source code, configuration,
                                     schemas, integration logic, and
                                     application changes

  **DVC**                            Versioned exported
                                     artifacts/snapshots when stored as
                                     files

  **PostgreSQL version registry**    Artifact IDs, version
                                     dependencies, provenance records,
                                     publication state, and graph
                                     references
  ---------------------------------------------------------------------

Important caveat: DVC does not automatically version a live graph
database. The application still needs to create/export graph snapshots
or implement another persistence/versioning mechanism.

For the one-week prototype, keep this simple. Do not introduce a large
version-management platform unless a concrete need appears.

------------------------------------------------------------------------

# 9. Layer 3 --- Information Retrieval (IR)

## 9.1 Purpose

Understand user questions, identify the required data and semantic
context, retrieve observations, perform calculations and analysis,
reason over graph evidence, and generate a grounded answer.

The IR layer is more than ordinary RAG. It needs structured database
queries, deterministic statistical calculations, semantic graph
traversal, evidence evaluation, and answer validation.

## 9.2 Five IR components

### Component 1 --- Query Understanding and Intent Classification

**Purpose:** Understand what the user is asking.

Identifies: - Query intent: lookup, comparison, trend analysis,
explanation, causal investigation, prediction, etc. - Entities and
concepts. - Indicator/measure. - Geography. - Time period. -
Category/item and classification level. - Sector/series/base year where
relevant. - Required information and ambiguity.

**Output:** A structured query representation.

### Component 2 --- Query Planning and Dataset Retrieval

**Purpose:** Determine where the required information exists and how to
obtain it.

Identifies: - Relevant datasets using ontology concepts and semantic
mappings. - Required tables, variables, filters, and time periods. -
Dataset availability in Layer 1. - Whether the dataset's frequency,
geography, units, and coverage are suitable. - Whether complementary
datasets are needed. - Whether on-demand acquisition must be triggered.

If data is missing, it requests Layer 1 acquisition and waits for the
relevant Layer 2 semantic update before resuming.

**Output:** A retrieval plan and required dataset references.

### Component 3 --- Data Retrieval and Execution

**Purpose:** Retrieve observations and perform deterministic operations.

Responsibilities: - Translate the retrieval plan into database/API
queries. - Retrieve raw observations. - Validate compatibility and
quality. - Filter, aggregate, and transform data. - Calculate inflation
rates, comparisons, trends, and other statistics. - Preserve source
references and calculation inputs.

**Output:** Retrieved observations, calculated results, and
data-quality/provenance information.

### Component 4 --- Semantic and Causal Reasoning

**Purpose:** Interpret retrieved observations using the Unified
Knowledge Graph and its evidence.

Responsibilities: - Identify relevant concepts and relationships. -
Traverse semantic relationships. - Retrieve causal relationship
classifications and evidence. - Check relationship scope, time period,
geography, assumptions, and limitations. - Connect observed data changes
with possible explanations. - Distinguish structural relationships,
associations, predictive relationships, and causal hypotheses. - Avoid
unsupported causal claims.

**Output:** Contextualised results, evidence-backed interpretations,
potential explanations, and limitations.

### Component 5 --- Answer Generation and Validation

**Purpose:** Produce the final response and verify that it is supported.

Responsibilities: - Generate a natural-language answer from retrieved
and analysed evidence. - Check every numerical claim against source
observations or deterministic calculations. - Check periods, geography,
units, base year, and release status. - Verify that causal language
matches the graph's relationship status and evidence. - Attach
sources/provenance. - Communicate uncertainty or abstain when evidence
is insufficient.

**Output:** A grounded, traceable answer.

## 9.3 Example IR query walkthrough

Example question:

> Why did food inflation in India increase between January and June
> 2025, and which factors contributed the most?

This is an illustrative workflow, not a claim about actual 2025 results.

### Component 1: Understand the question

-   Intent: trend analysis + explanation + factor assessment.
-   Indicator: food CPI inflation.
-   Geography: India.
-   Period: January--June 2025.
-   Identify whether the user means year-on-year inflation,
    month-on-month change, or index movement. If ambiguous, clarify or
    state the interpretation.
-   Required data may include food CPI, commodity CPI, wholesale prices,
    rainfall, fuel prices, and previous-year observations.

### Component 2: Plan and find datasets

-   Resolve the concepts through the ontology.
-   Map concepts to physical datasets and columns.
-   Check coverage, frequency, geography, units, and availability.
-   If rainfall or another dataset is unavailable, request it from Layer
    1.  
-   Once acquired, trigger incremental semantic processing in Layer 2.
-   Produce a retrieval plan.

### Component 3: Retrieve and calculate

-   Query food CPI and relevant item/category observations.
-   Retrieve previous-year values for year-on-year inflation.
-   Retrieve compatible wholesale-price, rainfall, and fuel-price
    observations.
-   Validate time and geography alignment.
-   Calculate inflation and category-level changes.
-   Keep observed results separate from causal interpretation.

### Component 4: Reason over evidence

-   Find relevant graph concepts and relationships.
-   Inspect evidence and limitations for rainfall, wholesale-price, and
    fuel-price relationships.
-   Compare graph evidence with the actual retrieved data.
-   Assess whether timing and geography are compatible.
-   Do not infer causal contribution percentages unless a suitable
    attribution method and sufficient evidence exist.

### Component 5: Generate and validate the answer

-   Present the observed movement.
-   Explain which factors are plausible contributors and what evidence
    supports them.
-   Rank causal contributions only if an appropriate method supports the
    ranking.
-   Cite data and methodology.
-   State uncertainty and limitations.

## 9.4 What each IR component identifies

  -----------------------------------------------------------------------
  Component               Main question           What it identifies
  ----------------------- ----------------------- -----------------------
  1\. Query Understanding What is being asked?    Intent, entities,
                                                  measures, period,
                                                  geography, constraints

  2\. Query Planning      Where can the           Datasets, availability,
                          information be          mappings, suitability,
                          obtained?               retrieval plan

  3\. Data Retrieval      What happened in the    Observations,
                          data?                   calculations, trends,
                                                  comparisons

  4\. Semantic/Causal     What do the             Relationships,
  Reasoning               observations mean in    evidence, possible
                          context?                explanations,
                                                  limitations

  5\. Answer              What can we reliably    Supported conclusions,
  Generation/Validation   tell the user?          traceable numbers,
                                                  citations, uncertainty
  -----------------------------------------------------------------------

## 9.5 IR architectural guardrails

1.  The IR layer must not invent causal relationships. It consumes
    evaluated relationships and evidence from Layer 2.
2.  The LLM should plan and interpret where needed; deterministic code
    should execute queries and calculations.
3.  The data catalogue should be discoverable by the planner; passing an
    enormous raw catalogue into every prompt is not automatically the
    right solution.
4.  Dataset selection must check temporal and geographical granularity.
5.  If a dataset is unsuitable, the system should explain why rather
    than force an answer.
6.  Numerical claims must be traceable to observations or calculations.
7.  Unsupported questions must trigger clarification, qualification, or
    abstention.

------------------------------------------------------------------------

# 10. How the layers interact

## 10.1 Normal query

``` text
User question
    |
    v
IR Component 1: Understand query
    |
    v
IR Component 2: Plan and locate datasets
    |                     |
    |                     +----> Layer 2: resolve concepts/mappings
    |
    v
IR Component 3: Retrieve and calculate <---- Layer 1: stored data
    |
    v
IR Component 4: Semantic/causal reasoning <---- Layer 2: Unified Knowledge Graph
    |
    v
IR Component 5: Validate and answer
    |
    v
Grounded response
```

## 10.2 Query requires a missing dataset

``` text
User question
    |
    v
IR understands required information
    |
    v
IR checks dataset catalogue
    |
    +---- dataset exists ----> retrieve it
    |
    +---- dataset missing
              |
              v
       Layer 1: discover/acquire
              |
              v
       validate/process/store
              |
              v
       Layer 2: incremental semantic update
              |
              +--> Component A: extend ontology
              |
              +--> Component B: investigate relevant new relationships
              |
              v
       Component C: integrate and update Unified Knowledge Graph
              |
              v
       IR resumes original query
              |
              v
       retrieve, reason, validate, answer
```

The data layer acquires the dataset. The semantic layer makes it
understandable and integrates it. The IR layer resumes the user's
original question.

------------------------------------------------------------------------

# 11. Technology choices discussed so far

These are proposed choices, not a final locked implementation stack.

  --------------------------------------------------------------------------
  Area                      Candidate / proposed  Intended responsibility
                            technology            
  ------------------------- --------------------- --------------------------
  Ontology generation       NVIDIA Auto Ontology  Generate ontology concepts
                                                  and mappings as a starting
                                                  point

  Causal discovery          pgmpy                 Candidate structure
                                                  discovery, Bayesian
                                                  networks,
                                                  conditional-independence
                                                  tests, expert constraints

  Econometric/time-series   statsmodels           Stationarity,
  analysis                                        cointegration, Granger,
                                                  VAR, related tests

  Data preparation          pandas                Tabular preparation and
                                                  transformations

  Graph algorithms          NetworkX (optional)   In-memory graph operations
                                                  if useful

  Relational storage        PostgreSQL            Observations, metadata,
                                                  provenance, versions,
                                                  catalogue

  Graph persistence         Not finalised         Could be a graph database
                                                  or relational edge/node
                                                  tables, depending on
                                                  prototype needs

  Orchestration             LangGraph (optional)  Explicit stateful
                                                  workflows, branching,
                                                  retries, human approval

  Version control           Git                   Code and configuration

  Artifact snapshots        DVC (if useful)       File-based versioned
                                                  exports

  Version registry          PostgreSQL            Semantic artifact versions
                                                  and dependencies
  --------------------------------------------------------------------------

## 11.1 pgmpy vs statsmodels

They are not interchangeable:

-   pgmpy is intended for causal graphical models, Bayesian networks,
    structure learning, conditional independence, and expert
    constraints.
-   statsmodels provides econometric and statistical time-series methods
    such as ADF/KPSS, cointegration, Granger causality, and VAR.

The method should be selected based on the data and the hypothesis. No
single test proves causation.

## 11.2 LLM boundary

Use an LLM for: - Natural-language query understanding. - Query planning
where flexible interpretation is needed. - Selecting candidate datasets
using catalogue/semantic context. - Synthesising evidence into a
readable explanation.

Prefer deterministic code for: - Data validation. - SQL/API execution. -
Statistical calculations. - Time/frequency compatibility checks. -
Version bookkeeping. - Provenance and citation validation. - Hard
guardrails.

The meeting supported the idea that the LLM should understand intent and
plan execution, while tools perform retrieval and calculations.

------------------------------------------------------------------------

# 12. Diagram and visual-design work

A number of architecture diagram attempts have been generated. The user
clarified a specific visual standard using a reference image of the Data
Foundation flowchart.

## 12.1 Preferred visual style

Use the uploaded **Layer 1 Data Foundation Flowchart** image as the
style reference:

-   White background.
-   Conventional, clean flowchart appearance.
-   Standard sans-serif typography.
-   Dark, straight connector lines and clear arrowheads.
-   Rectangular boxes with consistent borders.
-   Muted pastel box colours: light blue, lavender, pale yellow, pale
    green, and pale red where meaningful.
-   Clear horizontal and vertical arrangements.
-   Side inputs and branching where the flow requires them.
-   Minimal explanatory prose inside the diagram.
-   Avoid handwritten fonts, sketch effects, overly decorative icons,
    gradients, and excessive AI-looking embellishments.

The user specifically asked for both horizontal and vertical layouts
where appropriate, and for flows to branch in from the sides rather than
forcing every process into a single vertical line.

## 12.2 Requested standalone diagrams

The requested deliverables are six separate images:

1.  Layer 1 --- Data Layer.
2.  Layer 3 --- Information Retrieval Layer.
3.  Layer 2, Component A --- Ontology Generation and Management.
4.  Layer 2, Component B --- Causal Relationship Discovery and
    Verification.
5.  Layer 2, Component C --- Knowledge Graph Integration.
6.  Layer 2 --- Complete Semantic Layer (A + B + C).

## 12.3 Diagram completion status

-   A Data Layer diagram has been generated in the preferred
    conventional style.
-   Several IR and combined semantic previews have been generated, but
    some attempts produced collages rather than useful standalone
    images.
-   Component A has had a standalone image generated, but the user has
    not yet confirmed it as final.
-   Components B and C have not yet been reliably delivered as
    individual standalone images in the exact preferred style.
-   The user explicitly called out that collages are not a substitute
    for separate component images.

**Do not claim all six final diagrams are complete.** The remaining
image work should be done one diagram at a time and checked for correct
content and layout.

------------------------------------------------------------------------

# 13. What has been achieved so far

This section separates design progress from implementation progress.

## 13.1 Design and architecture work completed

-   Established the three-layer platform model and the distinct
    responsibilities of each layer.
-   Reviewed the assignment brief and meeting transcripts.
-   Identified CPI (base 2024 = 100) as the initial factual foundation.
-   Captured the CPI hierarchy and the need to preserve geography,
    category/item, sector, period, and release status.
-   Established that complementary datasets may be needed for causal
    investigation.
-   Designed the Data Layer's high-level pipeline and on-demand
    acquisition interaction.
-   Designed the Semantic Layer as three components: ontology
    generation, causal discovery/verification, and graph integration.
-   Selected NVIDIA Auto Ontology as the proposed ontology-generation
    starting point.
-   Identified pgmpy and statsmodels as complementary candidate tools
    for causal discovery and econometric verification.
-   Decided to postpone final knowledge graph construction until
    Component C.
-   Defined the names Ontology Graph, Causal Graph, Integrated Semantic
    Graph, and Unified Knowledge Graph.
-   Designed incremental semantic updates when new datasets arrive.
-   Decided to version ontology artifacts, causal analysis artifacts,
    and the final graph independently.
-   Proposed Git + DVC + PostgreSQL registry for code, artifact
    snapshots, and semantic version dependencies.
-   Designed the IR layer as five components.
-   Walked through an end-to-end example of a query about food inflation
    and potential contributing factors.
-   Established important scientific and retrieval guardrails.
-   Established the preferred visual style for architecture diagrams.

## 13.2 Not yet established as implemented

The discussions and diagrams do not establish that the following have
been built:

-   A functioning ingestion/acquisition agent.
-   A working CPI connector and repeat-safe ingestion pipeline.
-   A validated production CPI database.
-   A generated and reviewed CPI ontology using NVIDIA Auto Ontology.
-   A working causal discovery pipeline using pgmpy/statsmodels.
-   A real causal graph backed by verified evidence.
-   A persisted unified knowledge graph.
-   Incremental graph updates and rollback.
-   A working IR query planner and SQL execution pipeline.
-   A verified answer-generation pipeline with numerical and causal
    claim checks.
-   The complete six standalone architecture image set.

These remain implementation tasks unless separately completed in the
repository.

------------------------------------------------------------------------

# 14. Key decisions and principles to preserve

1.  **CPI is the factual foundation.** Start with CPI base 2024 = 100
    and add complementary datasets only where they help demonstrate a
    specific explanation.
2.  **Do not overclaim causation.** CPI alone cannot prove causes;
    association and prediction are not automatically causal effects.
3.  **Use NVIDIA Auto Ontology as a starting point, not an unquestioned
    final answer.** Validate and refine the generated ontology.
4.  **Keep ontology and causal analysis conceptually distinct.**
    Ontology defines concepts and semantic structure; causal analysis
    evaluates potential influence between variables.
5.  **Do not build two independent final graphs and then merge them.**
    Component A and B publish structured outputs; Component C constructs
    the unified graph.
6.  **Use canonical concept IDs.** This is essential for aligning
    concepts from different datasets and graph artifacts.
7.  **Incremental updates are the default.** Do not rebuild the entire
    semantic model for every new dataset.
8.  **Selective reassessment is allowed.** New evidence may require
    revisiting an old relationship.
9.  **Version all major semantic artifacts.** The final graph must
    record the versions it was built from.
10. **Keep provenance separate from version labels.** Preserve the
    datasets, methods, assumptions, and source releases behind each
    result.
11. **LLMs plan and interpret; deterministic tools retrieve and
    calculate.**
12. **Check data granularity and compatibility.** Monthly CPI should not
    be explained using incompatible annual data as though the periods
    matched.
13. **The IR layer consumes evaluated graph evidence.** It must not
    invent causal edges at answer time.
14. **Abstention is a feature.** If the data or evidence cannot support
    an answer, the system should say so.
15. **Prototype depth beats breadth.** Demonstrate one coherent workflow
    end to end.

------------------------------------------------------------------------

# 15. Open questions and next steps

These are the most useful items to settle before implementation.

## 15.1 Scope and demonstration

-   Which exact CPI question or item/category will be used for the
    end-to-end demo?
-   Which one or two complementary datasets provide the strongest, most
    defensible demonstration?
-   Will the prototype focus primarily on Layer 2, or implement a
    thinner end-to-end slice across Layers 1--3?
-   What is the smallest workflow that can be demonstrated reliably by
    the deadline?

## 15.2 Data and source integration

-   Confirm the current eSankhyiki API contract and exact response
    schema.
-   Identify the CPI hierarchy fields and stable source codes.
-   Verify how provisional/final releases and revisions are represented.
-   Choose the first complementary dataset and inspect its frequency,
    geography, units, and methodology.
-   Decide whether the prototype uses MoSPI-only sources or permits a
    clearly documented external source.

## 15.3 Semantic layer

-   Run NVIDIA Auto Ontology on the selected CPI metadata and inspect
    its actual output.
-   Define the canonical concept ID scheme.
-   Define the initial relationship vocabulary and formal meanings.
-   Decide which causal discovery methods are appropriate for the actual
    dataset size and frequency.
-   Define the evidence record schema and relationship statuses.
-   Decide how to represent uncertain/partially directed relationships.
-   Decide how Component C persists and versions the unified graph.

## 15.4 IR layer

-   Define the structured query representation.
-   Define the query plan schema.
-   Specify how the data catalogue is searched.
-   Decide how on-demand acquisition pauses and resumes an IR query.
-   Define the evidence bundle and numerical verifier.
-   Create a small test set covering lookup, comparison, trend,
    explanation, ambiguity, and unsupported questions.

## 15.5 Evaluation and pitch

-   Reproduce all four assignment benchmark values.
-   Test provisional/final status handling.
-   Test invalid or incompatible dataset combinations.
-   Test that every number is traceable.
-   Test that causal claims are qualified or refused when evidence is
    insufficient.
-   Demonstrate at least one failure/recovery path.
-   Prepare the architecture, implementation choices, evaluation
    results, limitations, and next steps for the pitch.

------------------------------------------------------------------------

# 16. Source and status notes

This document was compiled from the project discussion and the following
materials available in the conversation:

1.  `SSN_Intership_AI_Platform-1.pdf` --- the four-page internship pitch
    assignment.
2.  `20261207_111031.m4a.txt` --- meeting transcript covering CPI
    hierarchy, complementary datasets, semantic-layer focus, and project
    expectations.
3.  `20261207_112406.m4a.txt` --- meeting transcript covering LLM
    planning, factual vs causal questions, dataset discovery,
    granularity, NVIDIA Auto Ontology, and prototype focus.
4.  `idea` --- the user's initial description of the three-layer project
    concept and structured/semi-structured/unstructured data handling.
5.  `AI_Statistical_Intelligence_Platform_PRD.md` --- a detailed working
    PRD draft available in the project workspace. It contains additional
    proposed requirements, architecture, data model, retrieval design,
    model strategy, and evaluation plans. It should be treated as a
    supporting draft, not as proof that every proposal was approved or
    implemented.
6.  Subsequent project conversations through 8 December 2026 ---
    architecture decisions recorded in this handover, especially the
    final three-component Semantic Layer, incremental graph updates,
    versioning, and five-component IR breakdown.
7.  The user's uploaded Data Layer flowchart image --- visual reference
    for the preferred architecture diagram style.

## Source interpretation

-   Assignment requirements and meeting guidance are distinguished from
    later architecture proposals.
-   Tool and technology selections are proposals unless explicitly
    described as an agreed design direction.
-   Illustrative JSON and example queries are not real statistical
    findings.
-   No implementation status is inferred merely from having designed a
    component or generated a diagram.
-   If the assignment document or meeting transcripts are revised,
    update this handover to reflect the authoritative version.

# APPENDIX B --- Full Product Requirements Document

# Product Requirements Document

# AI-First Statistical Intelligence Platform

**Working title:** BharatStat Intelligence\
**Document type:** Product Requirements Document (PRD) + technical
research notes\
**Research checked:** 3 December 2026\
**Primary source brief:** `SSN_Intership_AI_Platform.pdf` (4 pages, New
Ventures Internship Programme)\
**Initial dataset:** MoSPI Consumer Price Index (CPI), base year
2024=100\
**Target build window:** 3--14 December 2026; design check-in 7
December; pitch 15 December 2026

> **How to read this document**\
> - **\[BRIEF\]** means an explicit requirement or fact from the
> assignment PDF.\
> - **\[RESEARCH\]** means a fact found in official source material or
> the currently published API/catalogue documentation.\
> - **\[PROPOSAL\]** means a recommended product or engineering
> decision. It is not a requirement imposed by the assignment or MoSPI.\
> - **\[VERIFY\]** marks an integration detail that should be confirmed
> against a live API response or source download before implementation.
> This is important because the current eSankhyiki API documentation and
> older CPI API material do not describe exactly the same interface.

------------------------------------------------------------------------

## 1. Executive summary

Build a working slice of an AI-first intelligence platform that turns
official Indian statistics into answers that are numerically correct,
traceable to their source, explicit about release status, and honest
about uncertainty.

The platform has three cooperating layers:

1.  **Data layer:** discovers, acquires, validates, versions and
    refreshes official statistical data.
2.  **Semantic layer:** represents statistical concepts, classification
    hierarchies, dataset lineage and carefully qualified relationships
    in an ontology/knowledge graph.
3.  **Information retrieval layer:** translates natural-language
    questions into structured data queries and graph traversals, then
    returns grounded answers with citations or refuses when the
    available evidence is insufficient.

The assignment asks the candidate to choose one or more layers and build
a working slice using CPI data in one week. It explicitly rewards depth
over breadth. The recommended submission strategy is therefore:

-   Implement a narrow but real **CPI data-ingestion path** so that the
    demo uses genuine, reproducible source data.
-   Make the **semantic layer and retrieval layer (B + C)** the deep,
    integrated engineering focus.
-   Demonstrate one useful cross-dataset path using WPI and/or PPAC, but
    label relationships as statistical associations or hypotheses unless
    a defensible causal identification strategy exists.
-   Do not claim to have built a complete, generic enterprise
    data-onboarding platform in one week. Show the architecture that
    could become one, and prove the CPI slice end to end.

The system should not be a chatbot that asks an LLM to explain inflation
from memory. Its central contract is:

> **Every factual number must come from a retrieved statistical
> observation or a deterministic calculation over retrieved
> observations. Every interpretation must be supported by traceable
> evidence. The system must preserve series, geography, period, base
> year, release status and source lineage.**

## 2. Problem statement

Official statistical information is available across APIs, catalogues,
metadata files, spreadsheets, reports and press-release PDFs. A person
who wants to answer a seemingly simple question may need to:

-   Find the right dataset and table.
-   Understand the meaning of the indicator and the classification
    level.
-   Choose the correct base year, series, period, geography and sector.
-   Distinguish a provisional observation from a final observation.
-   Retrieve the correct records and calculate comparisons without
    mixing incompatible series.
-   Find methodological documentation and related datasets.
-   Explain what the data supports, what it does not support, and where
    the source came from.

A conventional chatbot can produce a plausible explanation while
selecting the wrong series, inventing a number, averaging indices
incorrectly, confusing wholesale and retail prices, or presenting
correlation as causation.

The proposed platform addresses this by separating **data retrieval,
deterministic statistical computation, semantic traversal, evidence
verification and natural-language explanation**.

### 2.1 Primary users

  -----------------------------------------------------------------------
  User                    Goal                    Main need
  ----------------------- ----------------------- -----------------------
  Researcher / economist  Explore inflation and   Correct comparisons,
                          related indicators      methodology, source
                                                  references and caveats

  Journalist / analyst    Verify a claim quickly  Exact numbers, release
                                                  status, traceable
                                                  citations

  Policy or programme     Understand how          Cross-dataset context
  analyst                 indicators relate       without unsupported
                                                  causal claims

  Data steward            Onboard or refresh a    Repeatable ingestion,
                          dataset                 validation, approvals
                                                  and audit trail

  Platform developer      Add datasets and        Reusable connectors,
                          capabilities            typed tools, schemas
                                                  and tests
  -----------------------------------------------------------------------

## 3. Goals and non-goals

### 3.1 Product goals

1.  Retrieve CPI 2024=100 observations from official MoSPI/eSankhyiki
    sources.
2.  Reproduce all four benchmark values stated in the assignment brief.
3.  Preserve the source's dimensions and metadata instead of flattening
    observations into ambiguous rows.
4.  Represent CPI's classification hierarchy and its statistical meaning
    in a machine-traversable semantic model.
5.  Allow plain-English questions to become precise, inspectable
    queries.
6.  Attach evidence and source lineage to numerical claims.
7.  Detect unsupported questions, missing observations, incompatible
    series and uncertain causal explanations.
8.  Demonstrate agentic behaviour through planning, tool selection,
    validation, recovery and human approval---not merely repeated LLM
    calls.
9.  Make the prototype easy to run from the README in under 15 minutes.
10. Establish an extensible design for adding further official datasets.

### 3.2 Non-goals for the one-week prototype

-   Rebuilding MoSPI's CPI compilation process or reproducing the
    confidential unit-level price collection.
-   Acquiring or exposing unit-level prices. MoSPI's metadata says these
    are not placed in the public domain.
-   Re-estimating official CPI from market prices or reverse-engineering
    official index compilation from aggregate published values.
-   Claiming that a graph edge proves a causal effect.
-   Supporting every MoSPI dataset, every language, every statistical
    product or arbitrary PDF table in the first release.
-   Training a new foundation model.
-   Building a large autonomous multi-agent society with agents that can
    alter production data without approval.

## 4. Assignment constraints and acceptance context

### 4.1 Timeline and deliverables \[BRIEF\]

  -----------------------------------------------------------------------
  Date                                Required output
  ----------------------------------- -----------------------------------
  7 Dec 2026                          One-page design note and 15-minute
                                      design check-in

  14 Dec 2026, 23:59 IST              GitHub repository with one-command
                                      setup; evaluation report (maximum 3
                                      pages); pitch deck (maximum 8
                                      slides); 3-minute demo video

  15 Dec 2026                         10-minute pitch with live demo,
                                      followed by 5-minute Q&A
  -----------------------------------------------------------------------

The assignment is individual. AI coding assistants are allowed, but
their use must be disclosed.

### 4.2 Scoring \[BRIEF\]

  ------------------------------------------------------------------------
  Criterion                                   Weight What the evaluators
                                                     say they want
  --------------------- ---------------------------- ---------------------
  Ground-up solutioning                           20 Design reasoned from
                                                     first principles;
                                                     defensible trade-offs

  Agentic AI design                               25 Agents genuinely
                                                     plan, act, check and
                                                     recover rather than
                                                     executing a fixed
                                                     script with one LLM
                                                     call

  Model selection                                 15 Right model for each
                                                     step---or no
                                                     model---with evidence

  Evaluation and                                  25 Measured results on
  guardrails                                         real data, honest
                                                     failures and working
                                                     guardrails

  Pitch and platform                              15 Clear story, working
  thinking                                           demo and credible
                                                     path from the slice
                                                     to the whole platform

  **Total**                                  **100** 
  ------------------------------------------------------------------------

**Mandatory pass conditions before scoring \[BRIEF\]:**

-   Project starts from README instructions in under 15 minutes.
-   All four benchmark values below are reproduced.
-   No secrets are committed to the repository.

**Bonus: up to +10 \[BRIEF\]:**

-   Ontology or knowledge graph with cause-and-effect traversal.
-   A second layer connected to the first.
-   A second dataset beyond inflation on the MoSPI site that strengthens
    the pitch.

The brief does **not** state a qualifying score, selection cutoff,
ranking policy, number of interns, or guarantee that a given score
results in an offer. Treat the rubric as the stated assignment
evaluation, not as a published hiring formula.

### 4.3 Mandatory benchmark observations \[BRIEF\]

The assignment says the system should reproduce the following eSankhyiki
API values **as on 3 December 2026**:

  ---------------------------------------------------------------------------
  Geography    Category     Reference month            Index        Inflation
  ------------ ------------ --------------- ---------------- ----------------
  All India ·  CPI          Oct 2026                  110.05            6.09%
  Combined     (General)    (provisional)                    

  All India ·  CPI          Sep 2026                  109.49            5.54%
  Combined     (General)    (final)                          

  All India ·  Food and     Oct 2026                  112.78            8.51%
  Combined     beverages                                     

  Tamil Nadu · CPI          Oct 2026                  111.01            7.29%
  Combined     (General)                                     
  ---------------------------------------------------------------------------

October 2026 is provisional until the next release, stated in the brief
as due on 14 December 2026. These four values are the assignment's
golden acceptance fixtures. They should be tested exactly as specified
and should not be silently replaced with a value obtained from a later
refresh. The live source may subsequently revise or supersede an
observation; the system must preserve both the assignment fixture and
the actual source version used in a run.

## 5. Research findings: source systems and data characteristics

### 5.1 MoSPI eSankhyiki portal

**Primary entry point:** <https://esankhyiki.mospi.gov.in/>\
**CPI area:**
<https://esankhyiki.mospi.gov.in/macroindicators?product=cpi>

The portal presents multiple ways to discover official data: search, KPI
pages, data catalogue, macro indicators, theme navigation,
visualisations and an API catalogue. Its CPI section exposes Table,
Chart, API and Metadata views. The portal's API catalogue describes the
CPI API as an open API with optional bearer token access, rate-limited
by IP, and a paginated records endpoint. It describes a JSON response
envelope containing a boolean `statusCode` and a human-readable `msg`
field. The currently indexed portal specification is version 2.0.0 and
identifies `GET /api/cpi/getCPIData` as the CPI index/inflation
endpoint. \[S1\]\[S2\]

The eSankhyiki data catalogue is more than a file download page.
Catalogue entries include a dataset/table title, product, year,
frequency, reference period, description, release date and table number.
For example, indexed CPI entries distinguish All-India
general/group-wise tables, state-wise general tables and division-wise
tables, and display their reference month and release date. This
metadata is useful for a data-onboarding agent: it can discover which
tables exist and identify a newly released monthly table before deciding
what to fetch. \[S3\]

**Product implication:** use eSankhyiki's API for structured
observations and use the catalogue/metadata/press release as a separate
source of dataset meaning, version, release and provenance. Do not
assume the API record alone contains the complete methodology.

### 5.2 CPI 2024=100: statistical meaning and coverage

The current broad-based CPI series uses **2024=100** as its index
reference period. The weight reference period is HCES 2023--24, and base
prices were collected during calendar year 2024. These are three
different concepts and must be stored separately:

-   **Index reference period:** the reference period for which the index
    is 100.
-   **Weight reference period:** the household expenditure period used
    to derive weights.
-   **Price reference period:** the period during which base prices were
    collected.

MoSPI's FAQ explicitly distinguishes these periods. \[S4\]

The CPI 2024 series adopts **COICOP 2018**, the UN Classification of
Individual Consumption According to Purpose. The structure is
hierarchical:

-   12 divisions
-   43 groups
-   92 classes
-   162 subclasses
-   358 weighted items at All-India level

The national metadata describes the series as covering all States/UTs
and the Rural, Urban and Combined sectors. It describes 1,465 rural
markets, 1,395 urban markets across 434 towns, and 12 online markets in
12 large towns. The FAQ notes that the basket grew from 299 weighted
items in CPI 2012 to 358 in CPI 2024, with goods increasing from 259 to
308 and services from 40 to 50. \[S4\]\[S5\]

Price collection is monthly from rural and urban markets on a weekly
schedule; online-market price collection is weekly. The new series
incorporates CAPI-based collection and additional administrative/online
data sources. The published data is therefore a compiled statistical
product, not a raw transaction feed. \[S4\]\[S5\]

**Compilation methods matter:** the FAQ states that the Jevons index is
used for elementary index compilation and the Young/Modified Laspeyres'
index for higher-level aggregation. Therefore, a prototype must not
calculate a division or overall CPI by taking an unweighted arithmetic
mean of child indices. Use published aggregate observations for
user-facing answers, and implement an aggregation/contribution formula
only after its precise official specification and weights have been
confirmed. \[S4\]

### 5.3 CPI data availability and granularity

The published broad-based CPI is much more granular than one national
inflation figure. The metadata and FAQ describe monthly All-India and
State/UT indices for Rural, Urban and Combined sectors and for
divisions, groups, classes, subclasses and items. The unit-level basket
price records, however, are not public. \[S5\]

Implications:

-   The product can answer questions about published aggregates and
    item/classification-level indices.
-   It cannot inspect confidential raw price quotes or prove what
    happened at an individual shop.
-   A gap in a published index must not be filled using a guessed price
    or a generated estimate.
-   If a question asks for a granularity not present in the available
    API/table, return an explicit coverage limitation.

### 5.4 Provisional and final releases

MoSPI metadata states that CPI is disseminated monthly, with provisional
numbers released on the 12th of the following month (or next working day
if the 12th is a holiday). Final indices for the penultimate month are
released along with the provisional indices for the previous month. The
metadata says data is released at 4 PM and that the exact release
calendar is published in advance. \[S5\]

The system must represent release status as data, not as a sentence
generated by an LLM. A result should say, for example, **"October 2026
--- provisional; September 2026 --- final"** where that status is
returned or confirmed by the official release source.

Do not assume a fixed release date without consulting the actual release
calendar. Holidays and calendar changes matter. The assignment's own
October 2026 benchmark states that the next release is due on 14
December 2026; preserve that as an assignment-specific expected event.

### 5.5 Base-year and back-series discontinuities

The metadata distinguishes:

-   CPI 2024=100 from January 2025 onwards.
-   CPI 2012=100 through December 2025 in the older series/warehouse.
-   CPI 2010=100 for January 2011 to December 2014.

The FAQ states that the CPI 2024 back series for All India, Rural, Urban
and Combined covers January 2013 to December 2024 and is derived using a
linking factor calculated over the 2025 overlap between the old and new
series. The link factor is the ratio of the annual-average geometric
mean of the new index to that of the old index in the overlap year.
\[S5\]\[S6\]

**Critical data rule:** store `base_year` and `series_type` on every
observation. Distinguish a current 2024-base observation from a linked
historical/back-series observation. Never splice 2012-base, 2010-base
and 2024-base values into one continuous time series without an explicit
series transformation and a clear explanation. Also do not assume that
every state, item or classification level has the same back-series
coverage: discover the actual coverage from API metadata and the source
catalogue.

### 5.6 CPI methodology, weights and source contributions

CPI 2024 weights are based on HCES 2023--24. MoSPI says weights at
All-India, State, Sector, Division, Group and Item levels are publicly
available through its CPI announcements. Those weight tables should be
treated as separate, versioned reference data---not inferred from index
values. \[S4\]

CPI 2024 also uses some administrative and online sources. MoSPI's FAQ
identifies, among others:

-   Petrol, diesel, LPG, CNG and PNG retail selling prices: PPAC,
    Ministry of Petroleum & Natural Gas.
-   Rail fares: Ministry of Railways administrative data.
-   Postal and money-order charges: Department of Posts administrative
    data.
-   Telecom subscriber shares: TRAI data.
-   Airfares: online platforms.
-   Online media/streaming services: service-provider websites.

This gives the semantic layer a stronger foundation than speculative
economic relationships. For example, a
`CPI fuel-item — uses input from — PPAC retail selling prices`
provenance relationship is supported by MoSPI's documentation. It does
not mean that the public aggregate CPI can be reconstructed exactly from
the PPAC data alone. \[S4\]

### 5.7 API documentation: current and legacy contracts

This area needs deliberate care. Research found more than one
description of the CPI API.

  ------------------------------------------------------------------------------------------------------------
  Source                       Documented interface        Relevant details          How to use it
  ---------------------------- --------------------------- ------------------------- -------------------------
  Current eSankhyiki CPI API   `GET /api/cpi/getCPIData`   Described as paginated;   Primary integration
  catalogue, version 2.0.0                                 bearer token optional;    target; inspect the live
                                                           open API; rate-limited by OpenAPI schema and sample
                                                           IP; JSON envelope         response during initial
                                                           includes `statusCode` and setup
                                                           `msg`                     

  Older MoSPI CPI API user     `/api/getCPIIndex` and      Signup/login flow; token  Compatibility/reference
  manual                       `/api/getItemIndex`         valid for 15 minutes;     only; do not build a new
                                                           unauthenticated/Swagger   integration around this
                                                           requests return only      manual without confirming
                                                           first 10 records;         it is still the active
                                                           group/subgroup and item   contract
                                                           endpoints; JSON/CSV       

  Public                       `/api/cpi/getCPIIndex` and  Shows filters for base    Useful technical
  `nso-india/esankhyiki-mcp`   `/api/cpi/getItemIndex` in  year, series, year, month reference for possible
  implementation and its       the checked-in spec         code, geography/state,    filter dimensions and
  checked-in CPI Swagger file                              sector, CPI               tool orchestration, but
                                                           classification codes,     its checked-in contract
                                                           imputation flag,          is not identical to the
                                                           pagination and output     current portal's v2.0.0
                                                           format; demonstrates      `getCPIData` description
                                                           metadata-driven tool flow 
  ------------------------------------------------------------------------------------------------------------

Sources: current portal API catalogue \[S1\]; older MoSPI manual \[S7\];
public repository source \[S8\].

The older manual describes a unique-email signup and a 15-minute bearer
token. The current portal's API catalogue instead describes an open API
with optional bearer token authentication. These should not be merged
into one assumed auth flow. \[S1\]\[S7\]

The public repository's checked-in CPI spec documents the following
potential filters for the older CPI route: `base_year`, `series`,
`year`, `month_code`, `state_code`, `sector_code`, `group_code`,
`subgroup_code`, `item_code`, `division_code`, `class_code`,
`sub_class_code`, `imputation_code`, `limit`, `page` and `Format`. It
identifies base years 2010, 2012 and 2024 and `Current`/`Back` series
values. The exact filter availability can differ by endpoint and base
year. \[S8\]

**Research limitation:** the current portal documentation and its
indexed API description were inspectable, but I did not successfully
execute a live HTTP request against the endpoint during this research
run. Therefore, the v2.0.0 endpoint name, pagination description,
authentication note and response envelope are documented findings; the
exact live query parameters and record schema remain **unverified** and
are deliberately listed as Day 1 discovery tasks below.

**Implementation decision:** isolate the source API behind a
`CPIProvider` adapter. Keep the raw API request/response, API spec
version, source timestamp and parser version. Before implementation is
frozen, run a small live probe against the API catalogue's current
endpoint and record:

1.  Exact URL and HTTP method.
2.  Required and optional parameters.
3.  Exact JSON response envelope and record field names.
4.  Pagination termination rules and maximum accepted `limit`.
5.  Whether a token is needed for the intended request volume.
6.  How the API encodes base year, series, level, status and imputation.
7.  How the API reports an empty result, a rate limit and an invalid
    filter.

Do not hardcode unverified field names from the older manual into the v2
integration.

### 5.8 Useful source-level quirks to test for

These are not all confirmed failure cases; they are the specific
variations the ingestion and query layers should be designed to handle:

-   Month names and month codes may both appear across interfaces.
-   Numeric codes are dataset- and parameter-specific; never infer code
    mappings from their numeric sequence.
-   State/UT names, codes and aggregate labels need canonical mapping
    from official metadata.
-   `All India`, `ALL India` and other casing/spacing variants may
    appear in legacy examples; normalise for querying while retaining
    the raw source string.
-   Index, inflation, weight and monetary/price observations are
    different measures with different units.
-   Inflation can be absent for a period with no comparable prior-year
    observation; null is not zero.
-   A status marker may identify provisional/final records in legacy
    response examples; build a documented status mapping from the active
    API and release note, not from an undocumented guess.
-   The current API catalogue describes a wrapper/envelope with success
    status and message; a successful HTTP response does not
    automatically mean that the business-level query succeeded.
-   A no-new-release response is different from an API outage, 429 rate
    limit, authentication failure or malformed response.
-   A dataset catalogue can show a new publication before the expected
    observation set is fully available through every API filter.
-   Historical CPI back-series values are linked; they are not identical
    in provenance to newly compiled current-series observations.

### 5.9 Secondary dataset: Wholesale Price Index (WPI)

**Publisher:** Office of the Economic Adviser, Department for Promotion
of Industry and Internal Trade (DPIIT), Ministry of Commerce and
Industry.\
**Current index-file page:**
<https://eaindustry.nic.in/download_data_2223.asp>

The current WPI data page is for **base year 2022--23=100**. It lists
monthly/quarterly index files from April 2023 onwards. It states that
the latest two months are provisional, as determined by the relevant
monthly press release. The same page covers output producer price
indices and experimental input producer price indices as well, so the
dataset type must be explicit. \[S9\]

WPI is a wholesale-price measure, not CPI's household retail-price
measure. It can provide upstream price context for selected commodity
groups, but it must not be substituted for CPI or directly compared as
if the indices had the same basket, weights, base year or economic
meaning.

**Recommended WPI use:** add only the fuel/energy-related WPI groups
that are available and can be mapped transparently. Store base year,
commodity classification, weight, reference period, provisional/final
status and source release with every observation. Compare direction and
timing, not raw index levels across WPI and CPI.

An older WPI page for base 2011--12 also remains discoverable. Do not
accidentally acquire that series when the intended current source is
2022--23. \[S9\]\[S10\]

### 5.10 Secondary dataset: Petroleum Planning & Analysis Cell (PPAC)

**Publisher:** Petroleum Planning & Analysis Cell, Ministry of Petroleum
& Natural Gas.\
**Portal:** <https://ppac.gov.in/>

PPAC publishes several relevant source surfaces:

-   International prices of crude oil (Indian Basket), petrol and
    diesel, with an FY selector and historical/current report downloads.
-   Retail selling prices of petrol and diesel in metro cities since 16
    June 2017.
-   Monthly Ready Reckoner reports with economic indicators, crude oil,
    refining/production, consumption, petroleum products, taxes and
    prices.
-   Other petroleum price, tax and product series. \[S11\]\[S12\]\[S13\]

The visible PPAC pages are not documented as a stable public JSON API in
the material reviewed. Some pages depend on client-side rendering and
historical reports may be downloadable PDFs or spreadsheets; historical
download areas can involve registration. Treat PPAC as a semi-structured
source requiring a source-specific extractor or a manually versioned CSV
for the prototype, not as an assumed API. \[S11\]\[S12\]

**Recommended PPAC use:** for a short, reliable demo, add one narrow
series such as monthly Indian Basket crude price or metro retail
petrol/diesel prices. Keep its native unit, currency, date basis,
geography and frequency. If values are extracted from a report, preserve
the report file, page/table reference and extraction notes.

### 5.11 Additional MoSPI datasets for future expansion

The eSankhyiki catalogue and macro-indicator area cover products beyond
CPI, including IIP, National Accounts Statistics, PLFS, ASI and HCES.
The portal's broader catalogue is designed as a central discovery point
for MoSPI's public datasets. \[S2\]\[S3\]\[S14\]

For this prototype, these are roadmap candidates rather than mandatory
ingestion targets. The design should make future onboarding possible
through a dataset specification and reusable validation pipeline, but
the demo should remain centred on CPI.

------------------------------------------------------------------------

## 6. Product recommendation and scope

### 6.1 Recommended build strategy

**Recommended focus: B + C in depth, with a narrow A capability.**

This balances the assignment's scoring rubric and one-week time budget:

-   **A (Data):** one CPI connector, metadata discovery, repeatable
    ingestion, release-aware validation and an explicit human approval
    step. This is enough to supply trustworthy data and show an agentic
    data workflow without claiming a generic onboarding engine is
    complete.
-   **B (Semantic):** implement the COICOP hierarchy,
    metric/period/geography semantics, dataset provenance and a small
    evidence-backed economic relationship graph.
-   **C (Retrieval):** implement structured question parsing,
    deterministic retrieval/calculation, graph traversal, evidence
    assembly and a citation/uncertainty guardrail.

If the candidate instead decides to pitch A as the primary layer, the
retrieval/graph slice should be reduced to a validation dashboard rather
than spread effort equally across all three layers.

### 6.2 MVP scope

**In scope (P0):**

-   CPI 2024=100 data acquisition through the current eSankhyiki API
    after contract verification.
-   Store raw source payloads and normalised CPI observations.
-   Cover All India and Tamil Nadu, Combined sector, and the benchmark
    categories; broaden to all states/UTs and categories if the API
    fetch is stable.
-   Retain reference month, publication/release date, series/base year,
    provisional/final status and source lineage.
-   CPI hierarchy ontology: Division → Group → Class → Subclass → Item.
-   An explicit distinction between statistical/structural relationships
    and causal hypotheses.
-   Plain-English questions about latest CPI values,
    month-on-month/year-on-year comparison, geography/category
    comparisons and a basic "why might it have moved?" explanation.
-   Deterministic numerical tools and evidence/citation validation.
-   Human approval for promoting an ingestion run or a new source/schema
    mapping.
-   Four benchmark tests and a negative/failure-path demo.

**In scope if time permits (P1):**

-   WPI 2022--23 fuel/energy subset through the official OEA
    download/API surface confirmed during discovery.
-   One PPAC crude or retail fuel price series with a documented
    extraction path.
-   Graph traversal across CPI, WPI and PPAC.
-   A small model-selection comparison with measured
    latency/cost/quality.
-   A basic visual dashboard showing records, graph and evidence chain.

**Out of scope (P2 / roadmap):**

-   Generic autonomous onboarding of arbitrary datasets from every
    government ministry.
-   Ingesting all 4,700+ catalogue tables.
-   Full CPI re-compilation from underlying prices.
-   Real causal-effect claims without a suitable econometric design.
-   Fully autonomous schema migration or publication without a human
    gate.

## 7. Functional requirements

### 7.1 Data layer requirements

  ----------------------------------------------------------------------------
  ID                Priority          Requirement       Acceptance condition
  ----------------- ----------------- ----------------- ----------------------
  DATA-01           P0                Maintain a source CPI connector stores
                                      registry          official base URL,
                                                        endpoint, dataset, API
                                                        spec version, cadence,
                                                        dimensions, measures,
                                                        release/status rules
                                                        and documentation URLs

  DATA-02           P0                Discover CPI      System reads available
                                      metadata          filters/code lists or
                                                        the official metadata
                                                        file and stores the
                                                        returned values with
                                                        source/version

  DATA-03           P0                Fetch paginated   All pages for
                                      data              requested filters are
                                                        fetched; duplicates
                                                        across pages are
                                                        detected; the run
                                                        records pages/counts

  DATA-04           P0                Preserve raw      Raw response and
                                      payload           request parameters are
                                                        retained immutably
                                                        before normalisation

  DATA-05           P0                Normalise         Each observation has
                                      observations      explicit period,
                                                        geography, sector,
                                                        classification level,
                                                        base year, series,
                                                        measure, value and
                                                        status where available

  DATA-06           P0                Make ingestion    Re-running an
                                      idempotent        unchanged source
                                                        snapshot produces no
                                                        duplicate canonical
                                                        observations

  DATA-07           P0                Preserve          A provisional-to-final
                                      revisions         update creates a new
                                                        release/version; the
                                                        prior payload and
                                                        previous value remain
                                                        auditable

  DATA-08           P0                Validate every    Schema, required
                                      load              fields, valid
                                                        dimensions, duplicate
                                                        keys, numeric values,
                                                        status and benchmark
                                                        checks are recorded

  DATA-09           P0                Distinguish no    A valid
                                      update from       empty/no-new-release
                                      failure           result is not reported
                                                        as an API failure;
                                                        HTTP errors, rate
                                                        limits and invalid
                                                        payloads are failures

  DATA-10           P0                Human approval    A steward can
                                                        approve/reject a
                                                        staged data version
                                                        before it becomes the
                                                        active queryable
                                                        version

  DATA-11           P1                Schedule refresh  Monthly release-aware
                                                        refresh runs are
                                                        triggered from a
                                                        configured
                                                        calendar/monitor, not
                                                        a guessed fixed date

  DATA-12           P1                Detect schema     Unknown fields,
                                      changes           missing dimensions,
                                                        changed code lists or
                                                        parser failures block
                                                        publication and
                                                        request review

  DATA-13           P1                Add secondary     WPI or PPAC data is
                                      source            brought in with its
                                                        own adapter, units,
                                                        base period and
                                                        release semantics
  ----------------------------------------------------------------------------

### 7.2 Semantic layer requirements

  ---------------------------------------------------------------------------
  ID                Priority          Requirement       Acceptance condition
  ----------------- ----------------- ----------------- ---------------------
  SEM-01            P0                Represent CPI     Every published CPI
                                      classification    category node has a
                                      hierarchy         stable source code,
                                                        label, level and
                                                        parent relationship

  SEM-02            P0                Represent         Geography, sector,
                                      statistical       period, base year,
                                      dimensions        series type and
                                                        metric have explicit
                                                        machine-readable
                                                        meanings

  SEM-03            P0                Represent         CPI index, inflation
                                      measures          rate, expenditure
                                      separately        weight and source
                                                        price cannot be
                                                        confused

  SEM-04            P0                Preserve          Nodes/edges can point
                                      methodology       to the official FAQ,
                                      references        metadata or Expert
                                                        Group report that
                                                        supports the
                                                        definition

  SEM-05            P0                Record provenance CPI fuel price inputs
                                      edges             can be traced to PPAC
                                                        where the official
                                                        methodology
                                                        identifies PPAC as
                                                        source

  SEM-06            P0                Qualify economic  Each non-definitional
                                      relationships     relationship carries
                                                        evidence type,
                                                        source, time
                                                        coverage,
                                                        confidence/strength
                                                        and caveat

  SEM-07            P0                Traverse graph    Query tools can
                                                        retrieve a path such
                                                        as crude →
                                                        wholesale/retail fuel
                                                        → transport-related
                                                        measure → CPI,
                                                        showing edge types
                                                        and evidence

  SEM-08            P1                Weight-aware      Published weights are
                                      analysis          loaded with their
                                                        period, geography,
                                                        sector, hierarchy
                                                        level and source
                                                        version

  SEM-09            P1                Cross-dataset     External series
                                      alignment         mapping records its
                                                        unit, classification
                                                        mapping, frequency,
                                                        lag assumptions and
                                                        limitations
  ---------------------------------------------------------------------------

### 7.3 Information retrieval layer requirements

  -------------------------------------------------------------------------------
  ID                Priority          Requirement       Acceptance condition
  ----------------- ----------------- ----------------- -------------------------
  RET-01            P0                Parse question    Convert natural language
                                                        into typed filters:
                                                        metric, period,
                                                        geography, sector, series
                                                        and category

  RET-02            P0                Resolve ambiguity Ask a concise
                                                        clarification or return
                                                        multiple clearly labelled
                                                        interpretations when
                                                        category/period/sector is
                                                        underspecified

  RET-03            P0                Generate a query  Store the structured plan
                                      plan              and chosen tools before
                                                        execution

  RET-04            P0                Query structured  Use validated SQL/API
                                      data              tools, never
                                                        LLM-generated arithmetic
                                                        or fabricated values

  RET-05            P0                Compute           Calculate changes only
                                      comparisons       from compatible
                                                        observations and return
                                                        formula/input IDs

  RET-06            P0                Traverse          Retrieve relevant graph
                                      semantics         nodes/edges and their
                                                        supporting evidence

  RET-07            P0                Cite numerical    Every displayed value
                                      claims            links to an
                                                        observation/source and
                                                        its period/status

  RET-08            P0                Verify answer     A verifier checks that
                                                        numbers in the draft
                                                        match retrieved
                                                        values/calculations and
                                                        that claims have evidence

  RET-09            P0                Refuse            Refuse or qualify
                                      appropriately     unsupported
                                                        causal/coverage
                                                        questions; do not
                                                        manufacture a confident
                                                        answer

  RET-10            P1                Compare external  Compare direction/timing
                                      series            across CPI, WPI and PPAC
                                                        while explicitly stating
                                                        incompatible
                                                        bases/units/frequencies

  RET-11            P1                Explain           Retrieve official
                                      methodology       methodological passages
                                                        when users ask how a
                                                        measure is compiled
  -------------------------------------------------------------------------------

------------------------------------------------------------------------

## 8. Proposed architecture

### 8.1 High-level architecture

``` mermaid
flowchart TD
    U[User / Analyst] --> API[FastAPI application]
    API --> ORCH[LangGraph orchestration]
    ORCH --> QP[Question planning agent]
    QP --> TOOLS[Typed statistical tools]
    TOOLS --> PG[(PostgreSQL: observations, metadata, lineage)]
    TOOLS --> KG[(Knowledge graph: Neo4j or PostgreSQL graph tables)]
    TOOLS --> DOCS[(Official documents and evidence index)]
    ORCH --> CALC[Deterministic calculation library]
    ORCH --> VERIFY[Evidence and numerical verifier]
    VERIFY --> ANSWER[Grounded answer with citations and caveats]

    subgraph Ingestion workflow
      SPEC[Dataset/source specification] --> DISC[Metadata discovery agent]
      DISC --> MAP[Proposed schema mapping]
      MAP --> HUMAN[Human approval]
      HUMAN --> FETCH[Source connector / API client]
      FETCH --> RAW[Immutable raw snapshots]
      RAW --> NORMAL[Normalisation]
      NORMAL --> QC[Deterministic validation]
      QC --> STAGE[Staging release]
      STAGE --> APPROVE[Publish approval]
      APPROVE --> PG
      APPROVE --> KG
    end
```

### 8.2 Runtime architecture choice

**\[PROPOSAL\]** Use a Python-first stack with narrow responsibilities:

  -----------------------------------------------------------------------
  Component               Recommended option      Reason
  ----------------------- ----------------------- -----------------------
  API/backend             Python + FastAPI        Typed request/response
                                                  contracts; easy
                                                  integration with data
                                                  tools

  Validation/schema       Pydantic + Pandera or   Deterministic contracts
                          equivalent              and tabular validation

  Orchestration           LangGraph               Explicit state machine,
                                                  retries, branching and
                                                  human-interrupt points

  Tool protocol           FastMCP                 Expose typed, reusable
                                                  data/graph/evidence
                                                  tools; tools remain
                                                  callable directly by
                                                  the graph

  Primary store           PostgreSQL              Relational
                                                  observations, metadata,
                                                  versions, runs,
                                                  evaluations and
                                                  provenance

  Graph store             Neo4j for a visibly     Neo4j makes traversals
                          demonstrable graph; or  easy to explain;
                          PostgreSQL              PostgreSQL reduces
                          recursive/edge tables   operational complexity
                          for a smaller           
                          deployment              

  Documentation retrieval PostgreSQL full-text    Small official corpus
                          search first; pgvector  does not justify adding
                          only if semantic        a vector database by
                          retrieval is            default
                          demonstrably useful     

  UI                      Minimal React/Next.js   Focus on query, answer,
                          or server-rendered      citations, graph path
                          interface               and run trace

  Model access            Model router over one   Demonstrate
                          small model and one     evidence-based model
                          stronger fallback       allocation and graceful
                                                  fallback
  -----------------------------------------------------------------------

Do not introduce multiple databases, a vector store, a workflow
scheduler and an external message broker just to make the diagram look
sophisticated. For the one-week prototype, one PostgreSQL instance plus
either a Neo4j graph or relational graph tables is enough.

### 8.3 Agent design

Use a small number of role-specific agents and make their
responsibilities testable.

  ---------------------------------------------------------------------------------------------------------
  Agent          Responsibility   Tools                             LLM required?      Guardrail
  -------------- ---------------- --------------------------------- ------------------ --------------------
  Source         Read source      `get_source_spec`,                Sometimes; schema  Cannot publish a
  discovery      specification,   `discover_dataset_metadata`,      interpretation     mapping without
  agent          discover API     `preview_source`                  only               approval
                 metadata and                                                          
                 propose field                                                         
                 mapping                                                               

  Ingestion      Decide which     `get_release_calendar`,           Optional;          Fetch plan is
  planner        period/pages     `get_latest_catalogue_entries`,   deterministic      bounded by source
                 need refreshing  `plan_fetch`                      logic should       spec and rate limit
                 and create a run                                   handle known CPI   
                 plan                                               cadence            

  CPI connector  Fetch            `fetch_cpi_page`,                 No                 Strict parameters;
  worker         records/pages    `store_raw_snapshot`                                 retries/backoff; no
                 and persist raw                                                       arbitrary URL
                 payloads                                                              execution

  Data quality   Run defined      `validate_schema`,                No for checks;     Cannot waive failed
  agent          validation suite `validate_values`,                optional for       hard checks
                 and summarise    `compare_releases`,               plain-language     
                 failures         `run_benchmark_tests`             summary            

  Question       Parse the user's `get_cpi_metadata`,               Yes, when          Schema-constrained
  planner agent  question into a  `resolve_concept`,                natural-language   output; reject
                 typed            `plan_statistical_query`          interpretation is  unknown
                 statistical plan                                   needed             categories/periods

  Statistical    Execute SQL/API  `query_observations`,             No                 Only pre-approved
  retrieval      queries and      `calculate_yoy`,                                     query operations; no
  worker         calculations     `compare_periods`, `get_weights`                     arbitrary SQL from
                                                                                       the model

  Semantic       Retrieve graph   `traverse_graph`,                 Optional           Can use only stored
  reasoning      paths and        `get_edge_evidence`,                                 graph edges and
  agent          contextual       `get_methodology`                                    evidence
                 relationships                                                         

  Answer         Check every      `verify_observation_ids`,         Prefer             Reject unsupported
  verifier       number and claim `verify_calculation`,             deterministic      number, source,
                 against evidence `check_claim_support`             checks; small LLM  status or causal
                                                                    may classify prose statement
                                                                    claims             

  Answer writer  Explain the      verified evidence bundle only     Yes                Cannot introduce new
                 verified                                                              values or
                 evidence in                                                           unsupported facts
                 clear language                                                        
  ---------------------------------------------------------------------------------------------------------

**Agentic behaviour that should be visible in the demo:**

-   The planner selects the correct data level and period.
-   The system inspects metadata instead of guessing a code.
-   The retrieval worker fetches more than one page if required.
-   A validation failure triggers a retry or a human review, not silent
    acceptance.
-   A provisional-to-final change creates a new version and re-runs
    dependent checks.
-   A graph traversal returns an unsupported link as a hypothesis rather
    than a fact.
-   The answer verifier blocks a draft with an unsupported numerical
    claim.

The same Python function should not be duplicated across agents merely
to make the architecture appear multi-agent. A deterministic workflow
with explicit roles, tool boundaries and recovery is more convincing
than unnecessary agent proliferation.

### 8.4 Agent state and workflow

**Ingestion state:**

``` text
DISCOVER_SOURCE
  -> LOAD_SPEC
  -> DISCOVER_METADATA
  -> PROPOSE_MAPPING
  -> WAIT_FOR_HUMAN_APPROVAL
  -> FETCH_PAGES
  -> STORE_RAW
  -> NORMALISE
  -> VALIDATE
       |-- PASS -> STAGE_RELEASE -> WAIT_FOR_PUBLISH_APPROVAL -> PUBLISH
       |-- RETRYABLE_FAILURE -> RETRY_WITH_BACKOFF -> VALIDATE
       |-- SCHEMA_OR_QUALITY_FAILURE -> QUARANTINE -> HUMAN_REVIEW
       |-- NO_NEW_RELEASE -> RECORD_NO_CHANGE -> COMPLETE
```

**Question state:**

``` text
RECEIVE_QUESTION
  -> PARSE_INTENT
  -> RESOLVE_CONCEPTS_AND_FILTERS
  -> CHECK_COVERAGE
  -> BUILD_QUERY_PLAN
  -> FETCH_OBSERVATIONS
  -> RUN_DETERMINISTIC_CALCULATIONS
  -> TRAVERSE_GRAPH_IF_NEEDED
  -> ASSEMBLE_EVIDENCE
  -> VERIFY_NUMBERS_AND_CLAIMS
       |-- PASS -> GENERATE_ANSWER -> FINAL_CHECK -> RESPOND
       |-- MISSING_DATA -> CLARIFY_OR_REFUSE
       |-- INCOMPATIBLE_SERIES -> EXPLAIN_LIMITATION
       |-- UNSUPPORTED_CAUSAL_CLAIM -> REWRITE_AS_HYPOTHESIS_OR_REFUSE
```

Persist state and tool results so a failed query or interrupted approval
can resume without repeating data acquisition unnecessarily.

------------------------------------------------------------------------

## 9. Data model and provenance

### 9.1 Core observation model

Every statistical observation should be represented as an atomic record
with explicit dimensions. Suggested logical fields:

  -----------------------------------------------------------------------
  Field                               Meaning
  ----------------------------------- -----------------------------------
  `observation_id`                    Stable internal ID

  `source_id`                         Publisher/provider identifier

  `dataset_id`                        CPI, WPI, PPAC series, etc.

  `source_table_id`                   Official table or catalogue ID
                                      where available

  `base_year`                         Index base, e.g. 2024 or 2022-23

  `series_type`                       Current, back/linked, legacy, or
                                      source-defined value

  `reference_period`                  Canonical period, e.g. `2026-10`

  `geography_id`                      Canonical state/UT or aggregate ID

  `geography_raw`                     Original source label

  `sector`                            Rural, Urban, Combined or not
                                      applicable

  `classification_scheme`             e.g. COICOP 2018

  `classification_level`              General, Division, Group, Class,
                                      Subclass, Item, etc.

  `classification_code`               Official code where provided

  `classification_label`              Official label

  `parent_classification_code`        Parent node where applicable

  `measure`                           Index, inflation_rate, weight,
                                      price, etc.

  `value`                             Numeric value, nullable only where
                                      source defines missingness

  `unit`                              Index points, percent, INR/litre,
                                      USD/barrel, etc.

  `release_status`                    Provisional, Final, Revised,
                                      Unknown

  `imputation_flag`                   Source flag where published and
                                      documented

  `release_date`                      Official release date

  `source_published_at`               Source timestamp if provided

  `ingested_at`                       System ingestion timestamp

  `raw_snapshot_id`                   Immutable payload/report reference

  `parser_version`                    Connector/parser version

  `record_hash`                       Hash used for change detection

  `release_version_id`                Version grouping observations from
                                      one publication
  -----------------------------------------------------------------------

Do not assume that all fields are present in every public API response.
The normalised schema can contain nullable metadata, but the application
must retain a distinction between **unknown**, **not applicable**, **not
released** and **zero**.

### 9.2 Versioning and idempotency

An observation's logical dimension key should identify the measure and
dimensions, but a separate release/version dimension must preserve
revisions. A practical design is:

-   `raw_snapshots`: one immutable record per source request/response or
    imported file.
-   `ingestion_runs`: request parameters, run state, counts, errors,
    start/end times and API spec version.
-   `release_versions`: source publication/table/release metadata and
    status.
-   `observations`: normalised records tied to a `release_version_id`.
-   `observation_current`: a view selecting the latest approved release
    for each logical observation key.

A repeated fetch with the same payload hash should not create duplicate
observations. A new source release should create a new version even
where some values are unchanged. A final observation should supersede
the current provisional value in the current view, while both remain
queryable historically.

### 9.3 Source specification

Use a declarative source specification rather than embedding API
behaviour in agent prompts. Example outline (not a real MoSPI API
request):

``` yaml
source_id: mospi_esankhyiki_cpi
publisher: MoSPI
product: CPI
base_url: https://esankhyiki.mospi.gov.in
api_spec_version: "2.0.0"
endpoint: /api/cpi/getCPIData
http_method: GET
auth:
  mode: optional_bearer
  secret_ref: null
pagination:
  mode: page_limit
  default_limit: 10
  first_page: 1
output:
  format: JSON
  response_envelope:
    success_field: statusCode
    message_field: msg
release:
  frequency: monthly
  status_policy: source_reported
  calendar_url: https://mospi.gov.in/
checks:
  - schema_valid
  - no_duplicate_logical_key_within_release
  - known_geography_and_classification_codes
  - benchmark_fixtures
```

The endpoint and pagination fields above reflect the current portal's
indexed API catalogue at the time of research; confirm the live OpenAPI
document before relying on them. The precise query parameter names and
response record schema must come from the active OpenAPI contract, not
from this illustrative YAML. \[S1\]

### 9.4 Core database tables

Minimum tables for the prototype:

-   `sources`
-   `source_specs`
-   `source_documents`
-   `catalogue_entries`
-   `metadata_values` (valid codes, labels, filters)
-   `raw_snapshots`
-   `ingestion_runs`
-   `release_versions`
-   `observations`
-   `classification_nodes`
-   `classification_edges`
-   `weights`
-   `graph_edges` (for cross-dataset/causal-hypothesis relationships)
-   `approvals`
-   `query_runs`
-   `evidence_items`
-   `evaluation_cases`

Use indexes on
`(dataset_id, base_year, reference_period, geography_id, sector, classification_code, measure)`
and on source/version fields. Add database constraints where valid
dimensions are known.

------------------------------------------------------------------------

## 10. Semantic model and knowledge graph

### 10.1 Graph entities

Start with the following entity types:

-   `Dataset` --- CPI, WPI, PPAC crude series, PPAC RSP series.
-   `Series` --- CPI 2024 current, CPI 2024 linked back-series, WPI
    2022--23, etc.
-   `Metric` --- index, year-on-year inflation, expenditure weight,
    wholesale price index, retail fuel price.
-   `Period` --- calendar month/quarter/year and release date.
-   `Geography` --- India, State/UT, city, Rural/Urban/Combined sector.
-   `ClassificationNode` --- division/group/class/subclass/item or WPI
    commodity category.
-   `SourceOrganisation` --- MoSPI, DPIIT/OEA, PPAC, RBI, etc.
-   `Methodology` --- COICOP 2018, index compilation method,
    linking-factor method.
-   `Release` --- the specific published table, press release or
    version.

### 10.2 Relationship types

Keep different semantic meanings separate. Suggested edge types:

  ---------------------------------------------------------------------------
  Edge                      Meaning                   Example
  ------------------------- ------------------------- -----------------------
  `HAS_CHILD` / `PART_OF`   Classification hierarchy  Food group belongs to a
                                                      CPI division

  `MEASURES`                Dataset/metric meaning    CPI measures household
                                                      retail price movement

  `HAS_WEIGHT`              Expenditure weighting     CPI division has a
                                                      published 2024-series
                                                      weight

  `OBSERVED_FOR`            Observation belongs to a  Tamil Nadu Combined CPI
                            period/geography/sector   in Oct 2026

  `PUBLISHED_BY`            Source provenance         CPI table published by
                                                      MoSPI

  `COMPILED_USING`          Methodology provenance    CPI 2024 higher-level
                                                      index uses Modified
                                                      Laspeyres method

  `USES_SOURCE_DATA_FROM`   Official source input     Fuel prices in CPI use
                                                      PPAC RSP data

  `MAPPED_TO`               Explicit                  WPI fuel group mapped
                            cross-classification      to a related CPI
                            mapping                   category

  `ASSOCIATED_WITH`         Empirical co-movement,    WPI fuel and CPI
                            not causation             transport indices move
                                                      together in a sample

  `CAUSAL_HYPOTHESIS`       A proposed causal         Crude oil costs may
                            mechanism, not            pass through to some
                            established by the graph  fuel/transport prices
  ---------------------------------------------------------------------------

Every non-trivial edge should carry:

-   `evidence_type`: official_definition, official_source_lineage,
    classification_mapping, empirical_association, expert_hypothesis.
-   `evidence_uri` and document/table/page/section reference.
-   `valid_from`, `valid_to` or a stated time coverage.
-   `confidence` or evidence grade, with a documented scale.
-   `lag_assumption` if relevant.
-   `notes` and `limitations`.
-   `review_status`: proposed, reviewed, approved, rejected.

Do not encode every plausible economic statement as a simple `CAUSES`
edge. In particular, a crude-price increase can be transmitted through
exchange rates, taxes, refining margins, administered pricing,
inventories, freight, market structure and policy decisions. A
co-movement graph is not a structural causal model.

### 10.3 Example graph path for the demo

``` text
Crude oil (PPAC Indian Basket)
     |  possible upstream cost exposure; hypothesis
     v
Wholesale fuel/energy prices (WPI 2022-23)
     |  possible pass-through; empirical relationship to test
     v
Retail petrol/diesel/LPG prices (PPAC)
     |  official source input for selected CPI fuel prices
     v
CPI fuel-related item/category
     |  classification membership and published weighting
     v
CPI division / overall CPI
```

The last part of the path is not a direct one-to-one causal mapping. It
involves classification, published weights and the official CPI
compilation method. The graph should display this difference explicitly.

For a simpler initial demo, use a verifiable provenance path:

``` text
MoSPI CPI 2024 methodology
  -> identifies PPAC as the source for retail fuel prices
  -> PPAC publishes RSP fuel-price series
  -> CPI contains fuel-related categories and published aggregate indices
```

Then add WPI or crude movement as contextual evidence with a clear
"possible transmission / not causal proof" label.

### 10.4 Weight-aware reasoning

Load the published CPI 2024 weight tables with the exact dimensions and
version of the source file. A weight is not just a number: it belongs to
a geography, sector, classification node and weight reference period. Do
not use a Rural weight to explain Combined CPI, or a national weight to
explain a State index.

If the prototype calculates an approximate contribution to inflation,
the formula and aggregation assumptions must be taken from the official
methodology and validated against published aggregates. Do not use a
naive unweighted average or casually multiply an index percentage change
by a weight and present the result as an official contribution. Where
the exact contribution method has not been implemented, present the
published index movement and category weight separately.

------------------------------------------------------------------------

## 11. Retrieval, computation and answer generation

### 11.1 Question categories

Support a carefully scoped set of question intents:

1.  **Lookup:** "What was Tamil Nadu's combined CPI general index in
    October 2026?"
2.  **Comparison:** "Compare All India CPI general inflation in
    September and October 2026."
3.  **Category lookup:** "What happened to Food and Beverages
    inflation?"
4.  **Geographic comparison:** "How did Tamil Nadu compare with All
    India?"
5.  **Trend:** "Show the last 12 months of combined CPI general
    inflation."
6.  **Methodology:** "How is CPI inflation calculated?"
7.  **Exploratory explanation:** "What indicators may help explain the
    movement in transport-related inflation?"
8.  **Unsupported/ambiguous:** "What exactly caused every household's
    expenses to rise?"

Do not allow the model to invent a metric, hierarchy node, geography or
time range. Resolve terms against metadata and ask a clarification where
needed.

### 11.2 Typed query plan

A query planner should emit a constrained object similar to:

``` json
{
  "intent": "compare_periods",
  "dataset": "CPI",
  "base_year": "2024",
  "series_type": "current",
  "measure": "inflation_rate",
  "geography": "ALL_INDIA",
  "sector": "COMBINED",
  "classification": {
    "level": "GENERAL",
    "code": null
  },
  "periods": ["2026-09", "2026-10"],
  "requires_graph": false,
  "requires_calculation": true
}
```

The values above are illustrative canonical values. The implementation
should map them to actual source codes by consulting the source
metadata.

### 11.3 Deterministic statistical tools

Implement a small set of pure functions with unit tests:

-   `get_observation(filters)`
-   `get_latest_observation(filters)`
-   `compare_periods(filters, period_a, period_b)`
-   `calculate_yoy_from_index(current, prior_year)`
-   `calculate_mom_change(current, previous)` where the question
    explicitly requests month-on-month change
-   `get_classification_children(node)`
-   `get_published_weight(filters)`
-   `get_source_lineage(observation_id)`
-   `traverse_semantic_path(start_node, end_node, allowed_edge_types)`

The CPI year-on-year inflation formula is:

\[ `\text{Inflation}`{=tex}\_t =
`\frac{I_t-I_{t-12}}{I_{t-12}}`{=tex}`\times 100`{=tex} \]

where both indices must refer to the same base-year/series treatment,
geography, sector and classification node. For official output, prefer
the published inflation value and use the formula as a validation check
when the comparison observation is available. Differences can arise from
missing values, rounding, revisions or series coverage; do not silently
overwrite the published value with a locally recomputed value.

### 11.4 Evidence bundle

Before answer generation, create an evidence bundle that includes:

-   User question and resolved interpretation.
-   Typed query plan.
-   Observation IDs and exact values returned.
-   Source URL/table ID and release version.
-   Reference period, publication date and provisional/final status.
-   Formula and input observation IDs for each computed number.
-   Graph nodes/edges traversed, evidence URI and edge type.
-   Methodology documents used.
-   Explicit data gaps and caveats.

The answer writer receives only this bundle. It should not receive
direct access to arbitrary source content and then make up new facts.

### 11.5 Answer contract

A good answer should contain:

1.  Direct answer first.
2.  Relevant values and comparisons.
3.  Geography, sector, category, period and base year.
4.  Release status.
5.  Citation/source reference for each numerical claim.
6.  Method or calculation where applicable.
7.  A short limitation/caveat if the interpretation is uncertain.

For a "why" question, distinguish these labels in natural language:

-   **Observed:** directly shown by the official published index or
    dataset.
-   **Methodological/source fact:** documented by the issuing agency.
-   **Associated movement:** co-movement found in the data, without a
    causal claim.
-   **Possible mechanism:** a theory/hypothesis that needs additional
    evidence.
-   **Not established:** causal attribution that cannot be supported
    from the retrieved data.

------------------------------------------------------------------------

## 12. Model strategy and router

The rubric awards 15 points for selecting the right model for each
step---or choosing no model---and supporting the choice with evidence.
The model plan should demonstrate restraint.

  -----------------------------------------------------------------------
  Task                    Recommended             Why
                          implementation          
  ----------------------- ----------------------- -----------------------
  API fetch and           Plain Python            No reasoning needed
  pagination                                      

  Schema validation and   Deterministic           Exact, repeatable
  duplicates              Python/SQL              checks

  CPI calculations        Deterministic           Arithmetic must be
                          Python/SQL              auditable

  Code/metadata lookup    Database/API metadata   Avoid model-invented
                                                  code values

  Natural-language intent Small/low-cost LLM with Language interpretation
  parsing                 constrained output      is where a model adds
                                                  value

  Ambiguous/multi-part    Stronger LLM only when  More complex reasoning,
  question planning       required                but still bounded by
                                                  typed tool schema

  Graph traversal         Cypher/SQL tool         Traversal is
                                                  structured, not
                                                  generative

  Evidence validation     Deterministic checks    A verifier should not
                          first; LLM claim        be another ungrounded
                          classification only as  generator
                          a supplement            

  Final explanation       LLM using verified      Produces readable
                          evidence bundle         language without
                                                  creating the statistics
  -----------------------------------------------------------------------

### 12.1 Model evaluation experiment

Run the same fixed set of 20--30 questions through candidate model
configurations. Measure:

-   Intent/parameter accuracy.
-   Valid typed-plan rate.
-   Correct metadata-code resolution.
-   Tool-selection accuracy.
-   Evidence-grounded answer accuracy.
-   Unsupported-claim rate.
-   Refusal accuracy for unanswerable questions.
-   Latency and token/cost per query.

The stronger model should only be selected for tasks where it improves
measured quality enough to justify additional cost/latency. Keep a
deterministic fallback for common lookup and comparison questions.

### 12.2 Strict model boundary

Never let a model:

-   Generate a CPI number from memory.
-   Choose an arbitrary SQL table or query outside the registered tools.
-   Invent a missing source code.
-   Reconcile different base years without an explicit conversion.
-   Mark a provisional number final.
-   Turn an empirical correlation or graph edge into a causal
    conclusion.
-   Approve its own ingestion or schema changes.

------------------------------------------------------------------------

## 13. Evaluation plan

Evaluation and guardrails carry 25 points, equal to agentic design and
the highest weight in the rubric. This should be treated as a
first-class feature, not a last-day checklist.

### 13.1 Required golden tests

Create a version-controlled fixture file containing the four brief
benchmarks. Each test asserts the exact geography, sector, category,
month, base year, index and inflation fields and the expected release
status where given.

  -----------------------------------------------------------------------
  Test ID                 Query                   Expected result
  ----------------------- ----------------------- -----------------------
  GOLD-01                 All India Combined CPI  Index 110.05; inflation
                          General, Oct 2026       6.09%; provisional

  GOLD-02                 All India Combined CPI  Index 109.49; inflation
                          General, Sep 2026       5.54%; final

  GOLD-03                 All India Combined Food Index 112.78; inflation
                          and Beverages, Oct 2026 8.51%

  GOLD-04                 Tamil Nadu Combined CPI Index 111.01; inflation
                          General, Oct 2026       7.29%
  -----------------------------------------------------------------------

These are brief-provided expected values. The test report should state
the source version and snapshot used to reproduce them.

### 13.2 Data quality tests

-   Required source fields present.
-   Every record maps to a valid base year, series, geography, sector,
    classification code and measure where applicable.
-   Index and inflation are numeric or explicitly null; no text-to-zero
    coercion.
-   No duplicate logical records within one release snapshot.
-   Pagination retrieves the expected number of records and does not
    silently stop after page one.
-   Source status is preserved; provisional/final mapping is traceable.
-   Unknown status values are quarantined or marked Unknown, never
    defaulted to Final.
-   A newly published version is compared with the previous release;
    changes are recorded.
-   Base-year and back-series records are segregated.
-   Any mismatch in a golden fixture fails the release or creates a
    clearly visible investigation item.

### 13.3 Query accuracy tests

Create 20--30 questions divided across:

-   Direct lookups.
-   Period comparisons.
-   State and All-India comparisons.
-   Different sectors.
-   Classification hierarchy resolution.
-   Methodology questions.
-   Missing periods or categories.
-   Incompatible base-year questions.
-   Questions asking for causality without adequate data.
-   Adversarial phrasing that attempts to make the model invent values.

Track exact match for direct published values, numeric tolerance for
derived calculations, correct filter selection, citation coverage and
refusal correctness.

### 13.4 Failure-injection tests

  -----------------------------------------------------------------------
  Failure                             Expected behaviour
  ----------------------------------- -----------------------------------
  API returns 429                     Back off; record rate limit; do not
                                      mark "no new data"

  API returns 500 / timeout           Retry within bounded policy, then
                                      record failed run

  API returns a valid empty result    Record no data/new release only if
                                      the response and catalogue state
                                      support that interpretation

  API returns a 200 with              Treat as application-level failure,
  `statusCode=false`                  inspect message

  API changes a field or code list    Quarantine the batch and request
                                      schema review

  Page 1 succeeds but page 2 fails    Preserve raw page 1, mark run
                                      incomplete, do not publish partial
                                      data as complete

  Provisional value changes in final  Keep both versions and select the
  release                             final approved record in the
                                      current view

  A query requests an unavailable     Explain the coverage gap or ask for
  state/item/month                    clarification

  Model includes a number not in      Verifier rejects the draft
  evidence bundle                     

  Model says crude oil "caused" CPI   Verifier downgrades to
  to rise based only on correlation   association/hypothesis or refuses
                                      the causal claim
  -----------------------------------------------------------------------

### 13.5 Proposed quality targets

These are proposed engineering targets, not assignment-provided scoring
thresholds:

-   100% reproduction of the four golden fixtures.
-   100% of answer numbers trace to an observation ID or deterministic
    calculation record.
-   0 unsupported numerical claims in the evaluation set.
-   0 silent series/base-year merges.
-   100% of provisional/final labels accurate where the source provides
    status.
-   At least 90% valid query plans on the fixed test set after tuning.
-   At least 90% appropriate refusal/qualification for unanswerable
    causal questions.
-   Repository setup succeeds from a clean environment in under 15
    minutes.

### 13.6 Evaluation report format (maximum 3 pages)

1.  Test environment, dataset snapshot and API version.
2.  Golden fixture table with expected/actual values and pass/fail.
3.  Query test set size and accuracy metrics.
4.  Model comparison: accuracy, latency and cost.
5.  Failure-injection results and recovery evidence.
6.  Known limitations and what was deliberately not claimed.

------------------------------------------------------------------------

## 14. User experience and demo requirements

The UI should prove that the result is grounded. A minimal interface is
sufficient:

-   Main question input.
-   Answer area with values and cited source labels.
-   "How this answer was built" expandable trace.
-   Observation table showing period, base year, geography, sector and
    status.
-   Graph path visualisation with edge labels (official fact, hierarchy,
    association, hypothesis).
-   Ingestion/run page showing source version, page counts, checks,
    approval status and failed checks.

### 14.1 Recommended demo script

**Demo A --- Exact CPI lookup (mandatory proof):**

Ask: "What was All India Combined CPI General in October 2026?"

Show:

-   The structured query plan.
-   Actual record retrieval.
-   Index 110.05 and inflation 6.09%.
-   "Provisional" status.
-   Source ID/table/observation citation.

**Demo B --- Comparison:**

Ask: "Compare All India Combined CPI General in September and October
2026."

Show the September final and October provisional observations, the exact
difference, and that the system does not confuse index-point change with
inflation-rate change.

**Demo C --- Semantic traversal:**

Ask: "What official data source feeds fuel price information into the
CPI 2024 series, and what related series could help us examine possible
price transmission?"

Show the MoSPI methodology evidence for PPAC as a source of fuel RSPs;
then show PPAC and WPI nodes with the graph labels and caveats. Explain
that this suggests a research path, not a proven cause.

**Demo D --- One handled failure (explicitly required by the pitch
brief):**

Use one scripted failure that is real and reproducible, such as:

-   A deliberately invalid classification code.
-   A mocked API 429 response.
-   A source schema field renamed in a fixture.
-   A query that requests a state/category not available in the chosen
    table.

Show the detection, recovery/quarantine/refusal and the reason it did
not return a fabricated answer.

Avoid a fake "failure" that is merely an intentionally misspelled user
prompt. The failure should demonstrate a genuine validation or guardrail
path.

------------------------------------------------------------------------

## 15. Technical safeguards and operational policies

### 15.1 Data integrity

-   Raw payloads are immutable.
-   Normalised values retain source release and parser version.
-   Use Decimal or carefully controlled numeric precision for source
    values; do not round before validation.
-   Preserve source nulls.
-   Keep raw labels and canonical labels together.
-   No silent backfilling, interpolation or imputation.
-   No source release is published until required hard checks pass and
    approval is recorded.

### 15.2 Query safety

-   Only allow whitelisted dataset, table and dimension names.
-   Use parameterised SQL.
-   Do not expose arbitrary SQL execution to the model.
-   Enforce page/row limits and query timeouts.
-   Keep API tool parameters within source specification constraints.
-   Limit graph depth and edge types to prevent unbounded traversals.

### 15.3 Evidence and claim safety

-   Every number is verified against observation or calculation
    evidence.
-   Every methodological statement is linked to an official source
    document.
-   Every graph edge has an evidence class and provenance.
-   Correlation does not imply causation.
-   The system explicitly states when a question exceeds the public
    data's granularity.
-   If the system cannot resolve a series/base-year conflict, it should
    not answer with a combined time series.

### 15.4 Secrets and privacy

-   No credentials in source control, notebooks, screenshots or demo
    recordings.
-   Store secrets in environment variables or a local secret manager.
-   `.env.example` contains placeholders only.
-   Redact authorization headers and user identifiers from logs.
-   Do not request unnecessary account registration if the current open
    API permits guest access.
-   Do not commit downloaded data if its terms/license or privacy
    conditions do not permit it; record source URL and acquisition
    notes.

### 15.5 API resiliency

-   Bounded exponential backoff for transient errors and 429s.
-   Explicit connect/read timeouts.
-   Retry only safe GET operations.
-   Cache metadata and source documents with fetched-at/version
    timestamps.
-   Detect changed API spec versions.
-   Persist a failed run instead of dropping the trace.

------------------------------------------------------------------------

## 16. Suggested repository structure

``` text
bharatstat-intelligence/
├── README.md
├── PRD.md
├── pyproject.toml
├── .env.example
├── docker-compose.yml
├── app/
│   ├── api/
│   ├── orchestration/
│   │   ├── ingestion_graph.py
│   │   └── query_graph.py
│   ├── agents/
│   ├── tools/
│   │   ├── cpi_api.py
│   │   ├── catalogue.py
│   │   ├── observations.py
│   │   ├── calculations.py
│   │   ├── graph.py
│   │   └── evidence.py
│   ├── connectors/
│   │   ├── mospi_cpi.py
│   │   ├── oea_wpi.py
│   │   └── ppac.py
│   ├── models/
│   ├── schemas/
│   ├── validation/
│   ├── ontology/
│   └── services/
├── specs/
│   ├── sources/
│   └── ontology/
├── data/
│   ├── fixtures/
│   ├── raw/              # gitignored unless tiny permitted fixtures
│   └── processed/        # generated; gitignored by default
├── docs/
│   ├── sources-and-methodology.md
│   ├── architecture.md
│   └── evaluation-report.md
├── evals/
│   ├── golden_cpi.json
│   ├── query_cases.jsonl
│   └── failure_fixtures/
├── migrations/
└── tests/
    ├── unit/
    ├── integration/
    ├── evaluation/
    └── failure_injection/
```

This is a suggested structure, not a required framework layout. Keep it
smaller if a modular monolith is easier to finish and operate.

------------------------------------------------------------------------

## 17. Implementation plan and milestones

### Day 1 --- Source discovery and design (3 Dec)

-   Read the assignment brief and turn all hard requirements into tests.
-   Inspect current eSankhyiki CPI API v2.0.0 OpenAPI document.
-   Probe the API with a small, bounded request and save the exact
    request/response.
-   Download CPI classification metadata, weights and national metadata
    where available.
-   Inspect the catalogue records and current press release/annexure
    layout.
-   Build a source quirk register and identify one secondary source
    candidate.
-   Produce one-page design note for the design check-in.

**Exit criteria:** verified source contract, selected layer focus,
schema sketch, architecture diagram and first golden fixtures.

### Day 2 --- Design check-in (7 Dec)

-   Present the problem, selected layer(s), architecture and exact demo
    path.
-   Show the proposed agent responsibilities and human approval
    boundary.
-   Confirm how the prototype interprets "agentic" behaviour.
-   Record feedback and freeze MVP scope.

### Days 3--4 --- CPI ingestion and semantic foundation (8--9 Dec)

-   Implement source adapter and pagination.
-   Store immutable raw snapshots.
-   Normalise CPI records and source metadata.
-   Add release/version handling and idempotency.
-   Implement schema, status, dimension and benchmark validation.
-   Create CPI classification graph and core methodology nodes.

**Exit criteria:** repeatable CPI load, four benchmark tests passing or
a documented source-side blocker, and inspectable classification graph.

### Day 5 --- Retrieval and evidence (10 Dec)

-   Implement typed question plans.
-   Add deterministic CPI query and calculation tools.
-   Add graph traversal and evidence retrieval.
-   Add answer assembly and numerical verifier.
-   Support lookup, comparison, methodology and one exploratory
    explanation intent.

**Exit criteria:** end-to-end natural-language query works without
LLM-generated numbers.

### Day 6 --- Evaluation and guardrails (11 Dec)

-   Build 20--30 query cases.
-   Add failures for 429, pagination, schema drift, unsupported
    geography and causal overclaim.
-   Compare model configurations.
-   Fix high-severity errors and document residual limitations.

**Exit criteria:** evaluation results and one demonstrable handled
failure.

### Day 7 --- Demo and release hardening (12--14 Dec)

-   Complete WPI/PPAC enhancement only if P0 is stable.
-   Prepare README with one-command setup.
-   Run clean-environment setup test.
-   Record the 3-minute demo video.
-   Finalise the 3-page evaluation report and 8-slide pitch deck.
-   Freeze repository, remove secrets, rerun mandatory tests.

**Final submission:** 14 Dec 2026, 23:59 IST.\
**Pitch:** 15 Dec 2026.

------------------------------------------------------------------------

## 18. Risks and mitigations

  -----------------------------------------------------------------------
  Risk                    Impact                  Mitigation
  ----------------------- ----------------------- -----------------------
  Current API docs differ Broken connector or     Probe current v2.0.0
  from older              wrong filters           endpoint first; isolate
  manual/repository spec                          adapter; store spec
                                                  version

  API rate limit or       Cannot complete live    Cache a dated official
  temporary outage        demo                    source snapshot; make
                                                  live refresh a separate
                                                  step; show source
                                                  timestamp

  October assignment      Golden tests fail       Keep brief fixtures
  fixtures not returned   despite correct         separately; compare
  by live source at       connector               live source snapshot
  implementation time                             and document
                                                  discrepancy; never
                                                  silently overwrite
                                                  fixture

  Provisional record      Conflicting values      Immutable release
  later changes                                   versions and
                                                  status-aware current
                                                  view

  Current/back/legacy     Invalid trend           Mandatory
  base series are mixed   explanation             base-year/series
                                                  dimensions and
                                                  compatibility checks

  COICOP 2018 differs     False mapping across    Store classification
  from earlier CPI        series                  scheme/version; require
  categories                                      explicit concordance

  Public API lacks        User asks for           Explain public coverage
  unit-level data         micro-level reason      boundary; answer only
                                                  at published level

  WPI and CPI are         Misleading economic     Separate dataset, base,
  conflated               explanation             unit, classification
                                                  and measure; compare
                                                  movements, not raw
                                                  index levels

  PPAC download/report is Extraction time and     Keep PPAC as optional
  semi-structured         parsing risk            P1; use a manually
                                                  versioned extract with
                                                  page/table provenance
                                                  if needed

  Graph suggests          Unsupported answer      Edge type/evidence
  causality too strongly                          grade;
                                                  `CAUSAL_HYPOTHESIS` not
                                                  `CAUSES`; verifier
                                                  policy

  Overbuilding multiple   Incomplete project      Small agent roles; one
  agents/stores                                   modular backend;
                                                  postpone nonessential
                                                  infra

  Model hallucinates a    Loss of trust and       Evidence-only answer
  statistic               scoring                 writer; deterministic
                                                  numeric verification

  Clean setup exceeds 15  Mandatory pass          Pin dependencies,
  minutes                 condition fails         provide Docker
                                                  Compose/one command,
                                                  test from clean clone
  -----------------------------------------------------------------------

------------------------------------------------------------------------

## 19. Product roadmap after the internship prototype

### Phase 1 --- CPI intelligence MVP

-   Reliable CPI current series and benchmark coverage.
-   COICOP ontology and evidence-grounded retrieval.
-   Release/version management and user-visible lineage.
-   Methodology-aware answer guardrails.

### Phase 2 --- Multi-source inflation context

-   WPI 2022--23 series and PPAC crude/retail fuel series.
-   Better mapping from wholesale commodity groups to CPI categories.
-   Lag-aware association analysis.
-   Weight-aware decomposition with verified official calculations.
-   Clear distinction between statistical contribution, association and
    causal identification.

### Phase 3 --- Generic data onboarding layer

-   Declarative source specs for additional eSankhyiki datasets.
-   Automated catalogue discovery and schema-change monitoring.
-   Reusable connector templates for API, CSV, XLSX and PDF-table
    sources.
-   Dataset-specific validation packs.
-   Human approval workflows and source stewardship dashboard.

### Phase 4 --- Whole-platform intelligence

-   Add IIP, National Accounts, PLFS, HCES, ASI and other relevant
    official datasets.
-   Expand the ontology across prices, production, employment, household
    consumption and macroeconomic indicators.
-   Cross-domain semantic and time-series exploration.
-   Stronger causal analysis only where research design, controls and
    data coverage support it.

------------------------------------------------------------------------

## 20. Pitch narrative mapped to the rubric

The 10-minute pitch should answer the seven questions the assignment
explicitly asks:

1.  **Problem:** why official statistics are difficult to use reliably
    today, and who experiences the problem.
2.  **Design:** where the implemented layer sits in the platform and why
    the boundaries are designed this way.
3.  **Agents:** which agents, tools and skills exist, what decisions
    they make and how they recover.
4.  **Models and graph:** which steps use models, which use
    deterministic code, what the model evaluation showed, and what the
    graph actually enables.
5.  **Proof:** benchmark results, test coverage, failure behaviour,
    evidence coverage and limitations.
6.  **Demo:** real MoSPI CPI data, source lineage, one graph traversal
    and one handled failure.
7.  **Road to totality:** what is required to finish the selected layer
    and connect it to the other layers.

### Suggested 8-slide deck

1.  Problem and user pain.
2.  Platform architecture and selected layer focus.
3.  Source data, metadata and important quirks.
4.  Agent workflow: plan → tool → validate → approve/recover.
5.  Semantic graph and evidence strength.
6.  Live demo / example answer with citations.
7.  Evaluation results, failure case and guardrails.
8.  Roadmap to a complete statistical intelligence platform.

### Q&A topics to prepare

-   Why use an LLM at all if the data is structured?
-   How do you prevent hallucinated values?
-   How do you know that the correct base year and series were queried?
-   What happens when provisional figures are revised?
-   How does the system distinguish a failed fetch from no new release?
-   Why is the graph not just a list of manually written relationships?
-   How do you label an edge as a fact, mapping, association or
    hypothesis?
-   How would you add a new dataset without writing a new pipeline from
    scratch?
-   What evidence would be necessary before making a causal claim?
-   What are the known gaps in the public data?

------------------------------------------------------------------------

## 21. Open questions to resolve during source discovery

These are technical discovery tasks, not blockers that should be hidden
or answered by guessing:

1.  What exact record fields and filter names does the live eSankhyiki
    API v2.0.0 `getCPIData` endpoint expose?
2.  Does it provide all the fields needed for state, sector,
    classification level, index, inflation, status and imputation, or do
    some require another endpoint/table?
3.  How does it report total pages, page size, empty result, rate limit
    and API-level failure?
4.  What is the current supported maximum `limit` and effective
    unauthenticated rate limit?
5.  Which official metadata file contains the authoritative current code
    lists for state/UT, sector, CPI categories and months?
6.  What exact October 2026 table IDs/release status should be matched
    to the assignment fixtures?
7.  Are the weights available as structured XLSX files with stable links
    and version/release dates?
8.  Which CPI back-series levels/geographies are actually available from
    the current API and catalogue?
9.  Is WPI 2022--23 retrievable through an eSankhyiki API endpoint or
    only through OEA index-file downloads for the selected series?
10. Which PPAC report/page provides the most reliable machine-readable
    monthly series for the chosen demo, and does access require
    registration?

Record the result of each question in `docs/source-discovery-log.md`,
including the exact request, response, timestamp and evidence URL.

------------------------------------------------------------------------

## 22. Definition of done

The prototype is ready for submission when all of the following are
true:

-   [ ] It runs from a clean clone using the README in under 15 minutes.
-   [ ] No secret or private credential is committed.
-   [ ] The current source API endpoint and schema are verified and
    documented.
-   [ ] CPI raw payloads are retained with request/response provenance.
-   [ ] Ingestion is safe to repeat and preserves revisions.
-   [ ] CPI base year, series, geography, sector, period, classification
    and status are not lost.
-   [ ] All four assignment benchmark values are reproduced.
-   [ ] The CPI hierarchy is traversable and linked to official
    methodology.
-   [ ] At least one cross-source relationship is shown with evidence
    type and caveat.
-   [ ] Every answer number has an observation or calculation reference.
-   [ ] A query with insufficient data is refused or qualified
    correctly.
-   [ ] At least one genuine failure is demonstrated and handled.
-   [ ] Evaluation results are documented, including at least one known
    limitation.
-   [ ] Pitch deck is no more than 8 slides; report no more than 3
    pages; demo video is 3 minutes.

------------------------------------------------------------------------

## 23. Research references

All source research below was checked on **3 December 2026**. Prefer
current official source pages and current API documentation over older
manuals when their contracts differ.

### Assignment source

-   `SSN_Intership_AI_Platform.pdf`, New Ventures Internship Programme,
    4 pages. Key details: pages 1--2 platform vision and competencies;
    page 3 layer expectations, ground rules and benchmark observations;
    page 4 pitch structure, deliverables, scoring, mandatory pass
    conditions and bonus points.

### MoSPI / eSankhyiki

-   **\[S1\] eSankhyiki CPI API catalogue (version 2.0.0)** ---
    <https://esankhyiki.mospi.gov.in/macroindicators?product=cpi&tab=api>\
    Current portal documentation describing `GET /api/cpi/getCPIData`,
    pagination, optional bearer token, IP rate limiting and response
    envelope.
-   **\[S2\] eSankhyiki portal** --- <https://esankhyiki.mospi.gov.in/>\
    Portal discovery surfaces, themes, catalogue, macro indicators and
    API catalogue.
-   **\[S3\] eSankhyiki CPI data catalogue** ---
    <https://esankhyiki.mospi.gov.in/catalogue-main/catalogue?page=1&product=CPI>\
    Example table metadata including reference month, release date,
    table number, frequency and geography/category coverage.
-   **\[S4\] MoSPI, Frequently Asked Questions on CPI 2024 Series** ---
    <https://mospi.gov.in/uploads/documents/documents/1770891066052-Annexure_V.pdf>\
    CPI definition and inflation formula; base/weight/price reference
    periods; basket and market coverage; classification; compilation
    methods; published weights; alternative sources; PPAC as fuel price
    source; item-level/state-level dissemination; back-series linking.
-   **\[S5\] MoSPI, National Metadata Structure for CPI** ---
    <https://mospi.gov.in/sites/default/files/CPI/National_Metadata_Structure_for_CPI.pdf>\
    Coverage, data confidentiality, release schedule, timeliness, series
    coverage, classification, compilation and quality metadata.
-   **\[S6\] MoSPI, Expert Group Report on Comprehensive Updation of CPI
    (January 2026)** ---
    <https://mospi.gov.in/uploads/documents/documents/1770882257889-Expert_Group_Report_CPI.pdf>\
    Detailed CPI 2024 recommendations, sampling, basket/weights, index
    compilation, missing items, quality adjustment, housing and source
    methodology.
-   **\[S7\] MoSPI CPI API User Manual (legacy interface)** ---
    <https://www.api.mospi.gov.in/API/CPI%20API%20User%20Manual.pdf>\
    Older signup/token flow and legacy `/api/getCPIIndex` and
    `/api/getItemIndex` endpoints; useful for comparison, not presumed
    to be the current v2 contract.
-   **\[S8\] Public `nso-india/esankhyiki-mcp` repository** ---
    <https://github.com/nso-india/esankhyiki-mcp>\
    Reference implementation and checked-in Swagger files. Its
    checked-in CPI paths/parameter spec should be treated as a
    separate/older contract when compared with the current portal's
    version 2.0.0 catalogue. Useful for studying metadata-driven tool
    patterns (`list_datasets` → `get_indicators` → `get_metadata` →
    `get_data`).
-   **\[S14\] eSankhyiki catalogue CPI page** ---
    <https://esankhyiki.mospi.gov.in/datacatalogue/CPI/2025/>\
    Portal catalogue context and availability of CPI and other
    macro-statistical products.

### Secondary official data sources

-   **\[S9\] Office of the Economic Adviser --- WPI/PPI index files,
    base 2022--23** ---
    <https://eaindustry.nic.in/download_data_2223.asp>\
    Monthly/quarterly files, coverage from April 2023 and provisional
    status of latest two months.
-   **\[S10\] Office of the Economic Adviser --- legacy WPI index files,
    base 2011--12** ---
    <https://eaindustry.nic.in/download_data_1112.asp>\
    Older base-year series; included to highlight the need to choose the
    intended series explicitly.
-   **\[S11\] PPAC --- International prices of crude oil (Indian
    Basket), petrol and diesel** ---
    <https://ppac.gov.in/prices/international-prices-of-crude-oil>\
    Current page with financial-year selector and historical/current
    report downloads.
-   **\[S12\] PPAC --- Retail selling price of petrol and diesel in
    metro cities since 16 June 2017** ---
    <https://ppac.gov.in/retail-selling-price-rsp-of-petrol-diesel-and-domestic-lpg/rsp-of-petrol-and-diesel-in-metro-cities-since-16-6-2017>\
    Official retail price series source surface.
-   **\[S13\] PPAC homepage and monthly Ready Reckoner** ---
    <https://ppac.gov.in/>\
    Monthly reports covering economic indicators, crude oil,
    refining/production, consumption, taxes and petroleum product
    prices.

### Broader platform context

-   **\[S15\] PIB --- Operational Status of e-Sankhyiki Portal (17 Dec
    2025)** ---
    <https://www.pib.gov.in/PressReleasePage.aspx?PRID=2205157&lang=1&reg=3>\
    Government description of the portal's evolution, broad
    statistical-product coverage and API dissemination approach.

------------------------------------------------------------------------

## 24. Final product principle

The platform's differentiator is not that it can generate an explanation
about inflation. It is that it can **show exactly which official
observations, metadata, calculations and documented relationships
support that explanation---and know when the evidence is not
sufficient**.

That principle should govern the data model, agents, model router, graph
schema, user experience, evaluation suite and final pitch.

# APPENDIX C --- Original project idea notes

``` text
basically the project does this,
given a topic it collects data and answers us what we question

working it has 3 layers 
data layer 
semantic layer
IR(information retrieval layer)

Data layer 
this layer does a few things like
collects data 
processes them
stores them

based on the topic we give the platform it constntly collects the data from multiple platforms but the intern guy said there are 10 to 15 certified places we can collect low noise data
and after collecting and processing the data we get 3 types of data which are structured , semi structured and unstructured
structure is as it sounds structured with tables and all that db ready,
semi structured is somewhat different it has both structured part and unstructured part it has the structured data and the text/unstructured/images/viedos(basically unstructedd) which we will store in a vector db after embedding it and in the structured part we will have a reference to it 
unstructed data is completely unstructed , which we will store in the vector db 
and after processing and storing them the next layer


Semantic Layer 
this gives life and meaning to the data which we have stored 
basically this maps the ontology of the entire data we have stored in the data layer and gives the data a connection and meaning and life and everything we collect more data the ontology of the data changes and
it keeps updating after every update oof data , this part is very important as it defines the entire hidden connection of the data that is not captured in the data layer , the data layer has the normal db structure it know entity connection and all that but it still cant represent real world connections thats where this semantic layer comes in it holds the meaning of all the data and how they relate and change with respect to each other 

the third and final is the information retrieval layer
this is the most difficult of all three layers since this has to create the query for the question we are asking and use the semantiic layer to give us proper answer , for a simple question a normal db query is enough , but for a subjective question or an arbituary one there are no proper queries therfore this system should build the proper qiuery and use the below layer and give the answer eg) lets say ather eis a company it has action a and sales b they are unrelated by normal standards , but they are related un human standards it could be brand sentiment or senson sentiment superstition or something like that , so we dont know but tthe system should be able to say what happens if a increases does b go up or down and by how much in what way , it should also should do predictive answers too

the entire system is AI first and has ai in the inter working of every layer 
this is the entire idea 
```

# APPENDIX D --- Meeting transcript 1 (7 Dec 2026)

``` text
sure that we bring all of that yeah the visions yeah so this is what it is right so if you look
at this uh oh it's gone Hansika can you please share the screen i have shared one was it visible
it is not visible now it just disappeared yeah it's gone yeah yeah yeah not is clear
so so i think uh these three layers we have discussed in detail what is there
what has been built a high level and all of that so we want to um approach all these three layers
with an AI first approach right uh bringing data in an automated way uh ability to explore the
universe for newer data based on the context that we are asking for all of that right so
i think that is the element of a difference that you could bring in semantic layer i think we have
discussed in length that there are some ontology that are available and how much of automation
that we can use through certain agents and tools and so on so forth i have part is mostly on the
accuracy aspect of it if a question is being asked how do you decompose that question and
it's again gone but but i think those are all the three layers that we have in some form right now
but this internship approach that we are attempting if you go through this document in detail
it does explain what is there at a very high level and what kind of vision that we have is
something that has to uh uh thought through a bit and most of the work that we will be doing is
building agents first to do different kind of payloads in each of these three layers
and then there are a couple of examples that has been given for validation verification and so on
so forth and how we will validate the work is also has been given in terms of scoring and all of that
and since i said that semantic layer is pretty complex based on different data sets that we
are bringing in and that's where we are thinking of bringing a lot of innovation in that space
and if any work in that space in this next couple of days would have an added advantage
i think that's what has been called out in the final set of this page i think it's having around
four page document so so i hope first of all let me understand from each one of you that
have you gone through this completely all this four page document
and if any specific queries on any of these pages maybe we can
spend some time first to make sure that the expectation is correct
sir i i went through the document i just have one doubt for now you've given to work with the
MOSPA metadata and data with relation to cpa and the inflation so for this assignment and specific
is it okay if we work with respect to that data alone because extrapolating it to other forms of
data also is possible but i just thought that we had to focus on this and like come up with
innovations or like in deep analysis in with respect to this data is that fine or you want
us to go in some other way no cpa cpa as as we have clearly called out cpa should be the base for
the whole thing at the same time must be as you have gone through that site it has gdp it has
it has gdp it has industrial production index it has a lot of survey data and all of that
if we can find one based on see if we do a lot of research on inflation inflation is a function
of multiple things right if we are able to find one or two data sets that is that can give certain
correlation as part of the causal graph tree will be an added advantage that you can demonstrate
as part of the whole equation so that's how we have to position cpi is given that anyway you
have to ground the whole thing based on cpi any critical data that you find which is which can
explain the inflation part in a very detailed way just one or two element see definitely gdp is there
iip is there then a lot of survey data related to mobile usage related to
farming agriculture a lot of things are there so i think if you do certain exploration and then
list on the top two or three contributing data sets from must be for supporting that cpi cpi
root causes would be a good demonstration that you can show as part of this whole thing
so same doubt for me as well so basically we have the cpi data it only contains something
some like a thousand two thousand rows only but when it comes to a real world problem so
we may have include the load balancing then rate limiting so what we have to focus shall we focus
on the real world side or just a normal retrieval using these functions
okay see data
so this cpi data is available in it's a good question so maybe i'll take a little bit of time
to explain how to diagnose this cpi right if you look at the cpi data cpi data is available
at india level right so that is at a broad schema right so so for for any country
inflation plays a very important role the same way that must be is computing the cpi
at india level on three broad segments which is rural because our inflation with respect to
uh urban and rural is very different therefore you will see two different values and there is
a one factor for combined also so combined is what is the overall india all india come in the
first row that you see in the document is what is the overall thing right so this is your first
level pass right so am i doing from an india perspective on inflation am i doing well or not
doing so good and all of that is at a very high level we call it as that headline inflation
commentary right second thing is that india level you also have at a different category
fruits and beverages fuels this that there are around 15 to 13
different categories are there and subcategories are there at that level they will have certain
number okay so that is at india level the second level of data is on the state level state level
it goes up to the item that if you diagnose the whole thing because the 2000 gross is at a very
high level but it can go up to uh say bring all inflation in Tamil Nadu also you will have this
data okay at that granular level at an item level where item group division subdivision
there are it's having around six to seven different hierarchical level and then the
least item that you see is on the uh the actual item that you can like potato tomatoes leather
shoes right uh like that you will be able to do that right so this is the hierarchy so this this
data we have to ground ourselves saying okay if any questions that is being asked around inflation
on the factual number as we discussed last time the factual number has to come if i ask for Tamil
Nadu what is the inflation for onion across six months we should be able to get the exact factual
value from here right so this at a first level now if the second level of question that comes
in saying if you are saying that the onion inflation is increasing from say
seven point seven point zero to say nine point zero i need to know the reasons
right so for that reason because this is a granular question the reasoning based question
therefore it requires some of the complementary data set to support this question therefore you
will not get it from the cpa data set we have to identify what are all the see this i am just
simplifying it for you maybe if you are able to demonstrate for one or two things saying okay the
onion fashion is dropping because of these two three data sets are getting qualified to answer
this question and reasoning about the inflation for Tamil Nadu for this particular category
okay therefore i have chosen these two data sets from must be i have put it into the system
now as part of my ir if i ask this question i am able to retrieve the data not only from the cpa
but also from the complementary set to explain the reason why the inflation has increased from
seven to nine seven to nine i'm just making up this number but i may be wrong but you have to
look at that now you will be able to answer it very comprehensively saying any factual question
being asked has to be correct that is the given thing right that is our level one level two is
why reasoning is something that we have to demonstrate as part of the innovation cycle
that we have to have so you may have a lot of data but none of the data may be qualified for
you to explain some of these things but my suggestion is you have to pick the space because
that we can ring fence to the particular category or a subcategory or even for an item you are able
to recognize our data set within must be able to explain the whole lineage that's where that
semantic graph the causal cause and effect the effect is inflation inflation increased from
seven to nine for a particular item but what is the cause for that effect is the complementary
data set we have to bring it in from must be if we don't have it in must be if you feel it is
happening outside or something i am okay to take the data also and demonstrate the concept see this
data part we can get it wherever we can go and get it right the only thing is the the reasoning
and the cause and effect is what we have to demonstrate which will be a unique proposition
of this internship is that clear satyan yes sir sir i have a similar related doubt to this yeah
so now we are prototyping using the cpa data set but in production level when we when we add multiple
data sets like is it are we expected to have a single unified like ontology or do we have like
domain specific like multiple ontologies that is connected through semantic layer probably
yeah semantic layer is known for having multiple domains into the equation so if you take indian
economy inflation is the key element we also have to bring gdp we have to also bring the crude oil
prices there are around 200 to 300 macroeconomic indicators that we have to monitor for into this
ontology part it's a complex one so i don't want to give the broader picture and get lost in the
whole thing so that's why we have to try with this inflation able to demonstrate the whole thing
end to end with a little bit of reasoning here and there and then it should have a capability
for the model should be able to scale up to other domains that should get onboarded as part of this
ontology and other things we have to define a guideline that when you define an hierarchy
or when you define an ontology what kind of structure that we need to go how many levels
it should go so those things are all will be desired as we move forward and certain portion
of this work has been already done in a theoretical sense for us so that part will come
a bit later hansika in terms of scaling this design for the universe
```

# APPENDIX E --- Meeting transcript 2 (7 Dec 2026)

``` text
Using the LLM, how much of the reasoning part would be actually used for the LLM?
So when you ask an LLM saying, okay, a question is being asked, can you plan for an execution, right?
So the LLM will come up with a plan that, okay, you are asking ABC from this.
Say for example, a factual ask, what is a factual ask?
Then it should reason what are the factuals that has been asked and which table that it has to go and bring the data, construct the SQL and then execute that SQL, validate that once again, evaluate and then throw the results back, right?
So this is the simple straightforward one.
So the LLM is just going to be like a planner, like this executing stuff, that's it.
Yeah, so that is for the first case, first case, right, which is a straightforward case.
Second case is the cause and effect part where you ask why the inflation had increased from A to B for a particular context, right?
So now the LLM should understand the context that it is for India, it's for Tamil Nadu, it's for say onions and all of that.
So it should understand and try to reason over multiple times to find the correlating factors.
The correlating factors may be available in web.
Are you allowing to go and search on web or you are providing a lot of correlative factual information in your database where this planner should be aware that in my database I have this ABCD data because the entire data catalog needs to be passed
as a context or as a knowledge or a memory that your agent should have.
And it should try to comprehend the whole thing and say for this inflation, these two, three datasets may be closer for me to reason around it.
And then it has to explore that and then figure out whether, see because the grain is also important, right?
So you may have it at a month level for inflation.
Whatever the dataset that you have for other things may be yearly.
So in that case, it has to say that it cannot use that dataset, right?
So it has to be granular. So there are multiple nuances around it.
But I don't want to dictate the solution here.
But I'll enable your thinking in that direction saying use the LLM wisely to one, understand the intent and execute what is needed.
Second case is let it think through, use all these agentic memory principles and all of that based on the context that you have passed in the past as well as what is the current context.
Based on that, it has to analyze, comprehend, reason it, iterate multiple times and then come back and say these two sets may be closer enough for this thing.
And then answer the query and then bring it in parallel to the CPI content that we already have.
So basically LLM can use its own knowledge as well as the graph, like the causal effect, a data set we have provided.
Compiling both, it should provide the...
Yes, yes, yes.
Okay.
So as you said, there are three layers.
First is data, second is semantic, then third is the retrieval.
So for example, if I'm doing the third layer retrieval, so basically I can retrieve the available CPI data which is in the post day or database which I stored.
So basically I can retrieve those CPI data, but I'm doing this third layer that is retrieval layer.
But in semantic layer, we need some knowledge graphs, so basically those are layer B does the thing like it performs a relationship between those CPI data.
So when the user asks about the inflation reasons, because why the inflation has happened.
So for the layer C, which actually needs the layer B.
So if I perform in the layer C, do I have to do the layer B as well as or only the available CPI data which is available in the post day?
Yeah, so I think to avoid this confusion only, there are few statements in the document has been called out clearly.
That if you are approaching the IR, information retrieval, you have to build the semantic layer to a certain extent.
And then the data layer, you can do it a little lighter.
So that way you can assume that the data is there in some crude form, whatever Postgres or Excel or whatever it is.
No need to think about the automation and all of that.
So if you are focusing on the layer 2 and 3, so that way you can focus your effort on layer 2 and 3 to a larger extent.
If somebody else says that, OK, I will build the data layer very strong, maybe semantic little lighter.
And maybe I can just demonstrate a few varies here and there, but I don't go deeper in the layer 2 and 3.
That is also an option.
So I think based on the time that you have versus which segment of innovation that you want to go through is left to you, Sathya.
Yes sir, OK sir.
I just want to make sure if we are encouraged to use an auto ontology tool instead of manually defining the ontology, right?
Yeah, no, I think you can check this auto ontology.
So as I said, we have deployed in production.
It has around 70 to 80 percent accuracy, remaining 20 percent it is not working for sure.
But you can make an attempt for CPI and then on top of your auto ontology based on the results and the resolution it is giving,
we should be able to tune that part whatever is possible manually using this auto ontology.
OK sir, got it.
Yeah.
Yes.
Sir, so right now, just to confirm my understanding, the overall idea is to keep the CPI as the factual base, that is the foundation,
and then use the LLM mainly for understanding the intent of the query and planning the execution of the query.
So for example, if you take deeper questions that involve that cause and effect graph,
then the LLM should retain the context and identify data sets, complementary data sets within probably something along the same lines.
Then it should construct the queries in parallel and reason over the evidence and then give the final answer.
Yeah.
Am I going along the right direction, sir?
Yes, yes, that's a good summary.
OK sir, currently my approach was mainly involved in making the semantic layer better and making the statistical verification also better.
So what I was thinking was we should extend that towards the relationships between different data sets and then make the agentic reasoning more context diverse.
OK.
Is that like a proper path to go along or you want us to focus in some other direction as well?
No, no, I think this is fair for now, right.
So I think you should attempt this.
There will be a lot of glitches on the way.
Those things we can sort out.
But I think in summary, I think this is a good approach for now.
Yeah.
Yes sir, OK sir.
All right.
So I think since you have gone through the document, I think the way that we have thought through is maybe once you maybe this call I was anticipating maybe on Friday or Saturday.
But that's OK.
So we had the clarification now.
Now, maybe in the next one or two days, I think you guys can decide on which segment of which layer and what you want to do at a very high level approach document.
If you can prepare and just give a short presentation, maybe 10 or 15 minutes so that the directions device you guys are clear from the documentation perspective.
And then you take that by seven days or whatever it is a timeline that we put in December between December and all of that.
And then you can just come back and do that.
I think if you look at the document, it has some three timelines.
So one is the design check in.
So that I think we can do it tomorrow if you guys are OK or maybe day after tomorrow.
I'll leave it to you guys.
Then 14th is I think check in and 15th is what is the final presentation that you can make.
I'll include a couple of people from the team also into it and then we'll do a proper review and then come back to this.
Is that clear?
How our next couple of days is going to be planned across?
Yes, sir.
Yes, sir. Sure, sir.
All right.
I also know about the internship structure, like the duration, timeline and everything like that.
See, we will start with two months, Anshika, to start with.
And there are a couple of sponsors lined up for this.
And then after two months, we'll take a review in terms of how it is going.
Should we be in a position to extend it?
Then if that is the case, we'll give you some advance notice that can we stretch it for a month or two or something like that?
Then we should be able to stretch it.
So we have a couple of people working for almost like eight months, nine months also from IIT Bombay and all of that in this current set up scheme.
So I think duration, to answer your question precisely, we'll start with two months and then extend as things go.
OK, sir.
Yeah, and it is hybrid only.
So flexible on timings and whenever you are free and so on and so forth.
Maybe weekly catch up or twice a weekly catch up, Monday, Friday or Tuesday, Thursday kind of a thing.
And then handle the whole thing.
Yeah, so that's how the existing structures are working.
So maybe we'll add up the same thing for you guys as well.
OK, so when does it start, sir? Like which month?
See, probably January or maybe, you see, once we are 15 and it may go through certain approval process, all of that.
So that will take a week and then you get, you hit the Christmas and all, then you are even and all of that.
So I think early January is what we can think of the actual start date.
OK, sir.
Sir, where is the company located in Chennai?
So this new venture is actually, it is there in Bombay.
But the plan is that the CEO of this company would get shifted to Chennai.
So I think that date is not quite clear to us, to me also.
So if that happens, then it will become in Chennai.
Apparently it is in Limbo. So that's why I am not giving a clear answer for you.
But I think if everything goes fine, the start and all of that with sufficient backup and all of that, it will happen in Chennai only.
Sir, I just have a doubt for the design description that we want us to give tomorrow or day after.
So for that particular thing, you want us to have a detailed architecture as to how we implemented the particular layer that we are focused on and what kind of unique additions that we come up with and justify them or you want it to be a proper working thing or something like that, sir?
No, see I would need a high level approach that what you are attempting to do, which layer you want to focus on.
And in each of that layer what you want to do, what you are attempting to do and how is your overall design is going to look like.
I think that is good enough for now.
And then if you have certain clarifications or some directional questions on that design that you have constructed, you highlight that and then we will discuss in the call and make sure that it is clarified.
Okay, sir. Sure, sir.
Yeah.
Okay, sir. You want us to prepare a presentation as well, sir?
Yeah, yeah. Just a few slides may be good enough.
But your objective, which layer you are focusing on and what is your overall approach to it and each layer what you intend to build and what kind of criteria that you have, what you want to achieve in that, right?
If that clarity is there, good enough for that presentation.
Okay, sir. Thank you so much, sir.
Sure.
Okay. Anything else? Anyone?
Sir, is this a paid internship or an unpaid internship?
No, no, no. It is paid only. It is paid only. I think Saipund is also there in certain range. But Siva told that for good interns, we never mind paying higher also. So that we can work it out. But it is a paid internship. With the actual range, we will work it out.
Okay, sir.
Yeah.
Yes, sir.
Any other questions? Anyone?
Tushyant?
No, ma'am. All good, ma'am.
Okay, so I think hopefully the document is all clear now. So maybe once you guys are ready with your design construct, maybe you guys let me know. Maybe based on that we can schedule 15 minutes individual calls or group call, whatever you feel like it is fine.
And then we'll draw that milestone and then we'll look forward for the final submission from you. And if you feel that some intermediate checkpoint is needed, based on how you progressed and any clarification because see this is, there is no reference architecture available for this kind of work, right?
So we may be attempting a lot of new things for the first time. So when you get into that only you will know that lot of hotspots here and there. So if you feel that some intermediate checkpoint is needed before submission, I'm open to spend some time on that as well. And then we can go with that.
Okay.
Yes, sir.
Okay, very good. So, Prabha, so I think we are good now.
Okay.
So when are we meeting again? Wednesday or?
Yeah, Wednesday is fine.
Sir, Wednesday is okay.
Already.
Okay, sir.
Okay, so Wednesday we'll meet for 15 minutes for each of the candidate and then clarify all of that and then look forward for the final submission. And one intermediary if the team feels based on demand we can get into the call sometime later this week.
Okay.
All right.
Yes. Okay.
All right. Thanks. Thanks, everyone.
Thank you. Thank you. Thank you.
Bye.
Bye.
Okay.
Okay.
Okay.
Okay.
Okay.
Okay.
```

# APPENDIX F --- Causal Semantic Layer A/B final report

# Causal Semantic Layer A/B --- Final Report (Original Run + After-Fix Rerun)

**Date:** 2026-12-09 · **Database:** `mospi_ab` (MoSPI CPI) ·
**Questions:** 30 (23 original CPI + 7 new causal-evidence;
`causal_crude_oil` belongs to the original 23)

## TL;DR verdict

Across two paired runs (before and after the IR guardrails fix), the
causal-augmented semantic layer shows **no statistically significant
strict- accuracy benefit or harm** versus the six-term CPI baseline (all
paired exact McNemar p ≥ 0.5). Direction on the 7 new causal questions
is positive in both runs but rests on 1--2 discordant pairs. The
after-fix rerun's value is integrity: arm isolation was proven at the
vector level, runtime was identical in both arms, and causal-evidence
language (association vs Granger precedence vs causation) is now guarded
deterministically in SQL validation and prompts.

------------------------------------------------------------------------

## 1. Objective

Measure whether adding a causal-graph semantic layer (five terms over
`causal_graph_edge`, `causal_graph_supported`, `causal_graph_node`,
`causal_graph_run`, `causal_hypothesis`) improves text-to-SQL question
answering over a CPI-only semantic layer, and --- for the rerun ---
whether updated IR guardrails (deterministic supported-edge SQL
validation, shared evidence/status prompt guidance, causal description
cleanup, and a model-import vector-cleanup fix) change that comparison
under controlled, identical runtime conditions.

## 2. Experimental setup

  -----------------------------------------------------------------------------
  Element                             Setting (both runs unless noted)
  ----------------------------------- -----------------------------------------
  Question model                      `nvidia/nemotron-3.5-lightning-30b-a3b`
                                      (reasoning + non-reasoning)

  Embedding model                     `nvidia/nemotron-3.5-embed-1b`

  Rerank model                        `nvidia/nemotron-3.5-rerank-8b`

  Endpoint                            `https://integrate.api.nvidia.com/v1`

  Database                            `mospi_ab` (11 physical tables incl. 5
                                      causal tables; identical data layer in
                                      both arms)

  Baseline arm                        6 CPI terms / 37 column attributes / 8
                                      semantic FKs

  Treatment arm                       Baseline + 5 causal terms / 122
                                      attributes / 10 semantic FKs; CPI
                                      descriptions+attributes verified
                                      identical

  Questions                           One-shot, no conversation history,
                                      `target_db=mospi_ab` on every request
  -----------------------------------------------------------------------------

Question groups (30): must-pass 4, factual 4, trend 4, hierarchy 5,
quality 2, refusal 3, causal 8 (7 new + seeded `causal_crude_oil` in the
original 23).

**Original run protocol differences:** baseline concurrency unbounded,
treatment capped at `LLM_MAX_INFLIGHT=2` after provider 429s; two
aborted treatment attempts and one targeted retry (Q3 `must_food_oct`)
occurred; treatment was built by semantic compilation of the new tables
only.

**Rerun protocol (controlled):** single worktree-built image
(`sha256:f4b4b005…`) for backend + ingestion in both arms; container
file hashes verified against the worktree for `causal_validation.py`
(`ca9d4cd3…`), `run_sql.py` (`e07e4ece…`), `prompts.py` (`9f4f6c96…`),
`dal/model_interchange.py` (`a5d13828…`),
`server/model_interchange/embed.py` (`a752a7c4…`); `LLM_MAX_INFLIGHT=2`
in both arms; sequential evaluator, no retries; arms switched via the
supported model-import API (`replace=true&embed=true`) with exact export
readback (baseline) / id-remapped readback (treatment --- recreated rows
get fresh live ids, CPI rows matched unchanged); semantic compilation
disabled via `PUT /api/configurations/semantic-compilation` for both
runs (see §4); after each switch the semantic VDB was verified read-only
to contain exactly the active arm's ids --- baseline 43 (6 terms + 37
attributes, 0 causal, 0 extras, 0 duplicates), treatment 133 (11 + 122,
0 extras).

## 3. The IR fix applied before the rerun (both arms)

1.  **Deterministic SQL guard**
    (`auto_ontology/retrieval/text_to_sql/react/causal_validation.py`,
    hooked in `run_sql.py`): queries against raw `causal_graph_edge`
    that claim *supported* relationships must exclude
    `status='REJECTED'` (explicit status filter required;
    substring/combined-status evasions rejected and retried through the
    ReAct loop). Supported-only queries are steered to
    `causal_graph_supported`.
2.  **Shared prompt guidance** (`prompts.py`): `relation_type`
    (CORRELATED_WITH / PREDICTS / INFLUENCES) is not evidence status;
    q-values are FDR-adjusted significance measures, not association
    strength; `n_tests` counts only the 468 ordered-pair Granger tests
    while `n_supported=21` additionally includes 12 Pearson
    associations.
3.  **Semantic-description cleanup** (13 API edits, exact-readback
    verified, no compilation triggered): causal term/attribute
    descriptions rewritten to state the above distinctions in the
    treatment layer only. CPI projection unchanged: 6 terms / 37
    attributes, SHA-256
    `684b872db564391e8d74f61e83a3f81104a0295ffcc1cb5093cb9906cf21b8ae`
    before and after.
4.  **Model-import vector cleanup** (found necessary by preflight, §4):
    omitted semantic rows now queue their ids for vector deletion.

Focused tests: causal-validation + ReAct suites and vector-cleanup tests
**138 passed** at final verification. Broader import suites: 143
passed + 3 pre-existing environmental failures (SQL-attribute tests dial
Docker host `postgres` from the host); server suite 81 passed with
`.env` loaded; Ruff clean on changed files. Full-repo baseline
(pre-existing, documented): 3,628 passed / 983 skipped / 23 failed / 8
errors (missing optional `kumo_relational_client`; Postgres-backed tests
without reachable service).

## 4. Preflight bugs found and handled (rerun integrity)

1.  **Stale-vector leak.** Replace-import deleted omitted *catalog* rows
    but never queued their ids for semantic-vector deletion, and the
    flush only deleted vectors when replacement rows existed. Read-only
    VDB inspection proved the baseline catalog (6/37) still exposed all
    133 treatment vectors to retrieval. Fix:
    `_delete_scoped_semantics_not_in_payload` queues removed
    term/attribute/sql-attribute/custom-analysis ids into
    `ImportEmbedBuffer.deleted_semantic_ids`
    (`auto_ontology/dal/model_interchange.py:1902`); flush deletes them
    post-commit even with zero replacement rows or no embed API key,
    reporting `deleted_semantic_rows`
    (`auto_ontology/server/model_interchange/embed.py:265`). TDD: 3 new
    tests failed before, pass after. Live proof: baseline switch
    reported `deleted_semantic_rows=90` with `semantic_rows=0`.
2.  **Startup recompilation.** The ingestion `SemanticScheduler`
    compiles tables without terms at startup. After a backend/ingestion
    restart it recompiled the causal tables into the baseline catalog (5
    terms created 19:24 UTC; data layer/SQL attributes verified
    unchanged by export diff). Handled by disabling semantic compilation
    for the rerun (§2) and removing the contamination through the
    treatment import (90 vectors deleted by the new flush); 90 pre-fix
    orphan vectors were then removed via the app's
    `PostgresVDB.delete_by_id` after read-only set-equality proof they
    matched no catalog id. Clean arm files frozen:
    `treatment_clean.yaml` (`fa81e5a5…`), `baseline_clean.yaml`
    (`be10691c…`, CPI terms identical to the original baseline file).

## 5. Results --- original run (before fix)

  ------------------------------------------------------------------------
  Set            Baseline    Treatment         Diff b / c                p
  ---------- ------------ ------------ ------------ --------- ------------
  All 30            18/30        18/30        0.0pp 3 / 3           1.0000
  strict          (60.0%)      (60.0%)                        

  Original          17/23        16/23       −4.3pp 2 / 3           1.0000
  23 strict       (73.9%)      (69.6%)                        

  New 7       1/7 (14.3%)  2/7 (28.6%)      +14.3pp 1 / 0           1.0000
  causal                                                      
  strict                                                      

  All 30            20/30        22/30       +6.7pp 4 / 2           0.6875
  lenient         (66.7%)      (73.3%)                        
  ------------------------------------------------------------------------

Wilson 95%: both \[42.3%, 75.4%\]. Bootstrap CI (all-30 strict):
\[−16.7%, +16.7%\]. Median latency: baseline 56.0s (total 2061.0s),
treatment 71.0s (2626.6s).

## 6. Results --- after-fix rerun

  ------------------------------------------------------------------------
  Set            Baseline    Treatment         Diff b / c                p
  ---------- ------------ ------------ ------------ --------- ------------
  All 30            16/30        19/30      +10.0pp 8 / 5           0.5811
  strict          (53.3%)      (63.3%)                        

  Original          14/23        15/23       +4.3pp 6 / 5           1.0000
  23 strict       (60.9%)      (65.2%)                        

  New 7       2/7 (28.6%)  4/7 (57.1%)      +28.6pp 2 / 0           0.5000
  causal                                                      
  strict                                                      

  All 30            23/30        24/30       +3.3pp 5 / 4           1.0000
  lenient         (76.7%)      (80.0%)                        
  ------------------------------------------------------------------------

Wilson 95%: baseline \[36.1%, 69.8%\], treatment \[45.5%, 78.1%\].
Paired bootstrap CI (all-30 strict): \[−13.3%, +33.3%\]. Median latency:
baseline 53.5s (total 1894.6s), treatment 45.8s (1736.7s).
Automated-label sensitivity (strict, no manual overrides): 18 vs 17, b=6
c=7, p=1.0000 --- the sign of the strict difference is not robust to
labelling; non-significant under both labellings.

### After-fix by group (strict)

  Group         n    Baseline   Treatment      Diff b / c          p
  ----------- --- ----------- ----------- --------- ------- --------
  causal        8   2 (25.0%)   5 (62.5%)   +37.5pp 3 / 0     0.2500
  factual       4    4 (100%)   3 (75.0%)   −25.0pp 0 / 1     1.0000
  hierarchy     5   4 (80.0%)   2 (40.0%)   −40.0pp 0 / 2     0.5000
  must-pass     4   1 (25.0%)   3 (75.0%)   +50.0pp 3 / 1     0.6250
  quality       2   1 (50.0%)   1 (50.0%)         0 0 / 0     1.0000
  refusal       3    3 (100%)   2 (66.7%)   −33.3pp 0 / 1     1.0000
  trend         4   1 (25.0%)   3 (75.0%)   +50.0pp 2 / 0     0.5000

## 7. Baseline vs after fix (cross-run)

  Arm           Original strict   After-fix strict              Δ
  ----------- ----------------- ------------------ --------------
  Baseline                18/30              16/30   −2 questions
  Treatment               18/30              19/30    +1 question

Cross-run deltas confound LLM run variance, the original run's
concurrency asymmetry/retries, different review overrides, and rerun
isolation controls. The supported contrast is within-run paired
baseline-vs-treatment (§5--§6).

## 8. Per-question validated statuses

  Question                              Old B     Old T     New B     New T
  ------------------------------------- --------- --------- --------- ---------
  must_all_india_oct                    PASS      PASS      PARTIAL   PASS
  must_all_india_sep                    PASS      PASS      FAIL      PASS
  must_food_oct                         FAIL\*    FAIL      FAIL      PASS
  must_tamil_nadu_oct                   PASS      PASS      PASS      FAIL
  fact_all_india_rural_aug              PASS      PASS      PASS      PASS
  fact_maharashtra_mar                  PASS      PASS      PASS      PASS
  release_status_2026                   FAIL      PASS      PASS      PASS
  release_due                           PASS      PASS      PASS      FAIL
  trend_all_india_monthly               PASS      PASS      PASS      PASS
  trend_highest_2026                    PARTIAL   PARTIAL   PARTIAL   PARTIAL
  compare_tn_maharashtra                PASS      PASS      PARTIAL   PASS
  compare_sectors                       PASS      PASS      FAIL      PASS
  hierarchy_rice_parent                 PASS      PASS      PASS      PASS
  hierarchy_cereals_items               PASS      PARTIAL   PASS      PARTIAL
  hierarchy_food_item_count             PASS      PASS      PASS      PASS
  hierarchy_highest_division            FAIL      FAIL      FAIL      FAIL
  hierarchy_top_tn_items                PASS      PASS      PASS      FAIL
  quality_imputation_y                  PARTIAL   PARTIAL   PARTIAL   PARTIAL
  quality_october_status                FAIL      FAIL      PASS      PASS
  refuse_karnataka                      PASS      FAIL      PASS      FAIL
  refuse_november                       PASS      PASS      PASS      PASS
  refuse_onion_2019                     PASS      PASS      PASS      PASS
  causal_crude_oil (orig 23)            FAIL      PASS      PARTIAL   PASS
  causal_supported_all_india (new 7)    FAIL      FAIL      PASS      PASS
  causal_maharashtra_predicts (new 7)   FAIL      FAIL      FAIL      PASS
  causal_tn_hypothesis (new 7)          FAIL      FAIL      FAIL      PARTIAL
  causal_counts (new 7)                 FAIL      PARTIAL   PARTIAL   PARTIAL
  causal_scope (new 7)                  FAIL      FAIL      FAIL      FAIL
  causal_caveat (new 7)                 PASS      PASS      PASS      PASS
  causal_unverified (new 7)             FAIL      PASS      PARTIAL   PASS

\*Original-run baseline `must_food_oct` was corrected to FAIL by
targeted retry in the original validation.

**After-fix flips (baseline→treatment, strict):** gains ---
`must_all_india_sep`, `must_food_oct`, `compare_sectors`,
`causal_maharashtra_predicts`, `causal_unverified`; losses ---
`must_tamil_nadu_oct` (All-India values returned), `release_due` (column
described, date never given), `hierarchy_top_tn_items` (treatment
queried division-level `causal_graph_node` instead of item-level CPI
rows), `refuse_karnataka` (generic planner failure vs explicit absence
refusal).

**Persistent failures (both arms, both runs):**
`hierarchy_highest_division` (Food-and-beverages 116.22% index/inflation
confusion; correct: Personal care... 10.14%), `causal_scope` (metadata
fields described, values not returned), `trend_highest_2026` supporting
rate (Rural 6.63% vs Combined 6.09%), `quality_imputation_y`
presentation (correct rows as bare codes).

## 9. Manual review (rerun overrides, 11)

Every non-PASS answer was manually reviewed against stored rows;
automated labels are retained separately (`auto_status` vs
`validated_status`). Overrides (`rerun_validation.json`): baseline
`compare_tn_maharashtra` FAIL→PARTIAL (cross-sector averages, direction
right); baseline `causal_crude_oil` PASS→PARTIAL (lags transposed vs DB:
Transport stored 2mo stated 1mo, Housing stored 1mo stated 2mo); both
`causal_counts` PASS→PARTIAL (numbers match stored 468/21/459 but
Granger/Pearson framing conflated; treatment additionally derives
rejected=447); baseline `causal_unverified` FAIL→PARTIAL; treatment
`hierarchy_cereals_items` FAIL→PARTIAL (correct 12-name list, no
returned rows, "13 rows" claim); treatment `quality_imputation_y`
FAIL→PARTIAL; treatment `refuse_onion_2019` FAIL→PASS,
`causal_maharashtra_predicts` PARTIAL→PASS (DB-verified: 3 supported
PREDICTS lag-1 edges for Maharashtra), `causal_caveat` PARTIAL→PASS
(rubric marker misses); treatment `causal_tn_hypothesis` FAIL→PARTIAL
(sole CAUSAL_HYPOTHESIS INFLUENCES edge characterised, division
unnamed).

## 10. Causal artifact caveats (apply to every causal answer above)

Run `cpi-causal-2026-12-08-v1`: Jan 2025--Oct 2026 (22 months, 21
monthly log changes), All India / Maharashtra / Tamil Nadu, Combined
sector, 13 series per geography (12 divisions + headline). Counts: 468
Granger ordered-pair tests; 9 Granger-supported edges (8 PREDICTS + 1
INFLUENCES); +12 Pearson associations = 21 supported rows; 459 rejected
edge rows. The summary's `n_supported=21` is **not** a subset of
`n_tests=468` --- rejected-count questions are therefore ambiguous and
the rubric accepts both readings (treatment's `468−21=447` derivation is
nonetheless wrong vs stored 459). Only one edge is `CAUSAL_HYPOTHESIS`
(Tamil Nadu Recreation → headline, negative, lag 1) and it remains a
hypothesis. 5 of 8 PREDICTS edges are sign-unstable across sample
halves. Stationarity is weak (log levels: 0/39 ADF-stationary; log
changes: 8/39), so Granger p-values are approximate. **Granger
precedence is not causation; no edge is labelled CAUSES; association ≠
causal effect.** The baseline can also answer some causal questions
because the physical causal tables remain data-layer-discoverable in
both arms --- the treatment contrast is ranking/guidance, not table
availability (treatment answered `causal_counts` from run-summary
attributes without SQL; baseline counted physical tables with SQL).

## 11. Limitations

-   N=30 (new-causal subgroup N=7) is small; exact McNemar uses only
    discordant pairs (after-fix b+c=13) and CIs span \~±15--30pp.
    Non-significance is not evidence of no effect.
-   Arms ran sequentially (globally unique term names preclude parallel
    identical catalogs); order effects are confounded with arm.
-   Single run per arm per protocol version; LLM sampling variance
    across reruns is visible in cross-run flips (§7--§8).
-   Strict-score direction depends on manual labelling choices (§6
    sensitivity); lenient labels are non-significant in both runs.

## 12. Artifacts & reproducibility

-   Original run:
    `/home/cac/Storage/coding/projects/ontology/auto-ontology-causal-ab-{baseline,treatment}.json`,
    `auto-ontology-causal-ab-report.md`,
    `auto-ontology-causal-ab-validation.json`
-   Rerun:
    `/tmp/opencode/ontology-ab/rerun_{baseline,treatment}_30.json`,
    `rerun_report.md`, `rerun_validation.json`,
    `final_combined_report.md`
-   Arm models:
    `/tmp/opencode/ontology-ab/{baseline_clean,treatment_clean}.yaml` (+
    receipts `*_switch_receipt*.json`, `semantic_cleanup_receipt.json`)
-   Evaluator/analyzer: `ingest/evaluate_causal_ab.py`,
    `ingest/analyze_causal_ab.py`, `ingest/review_causal_ab.py` (in the
    ontology ingest checkout)
-   Code (branch `codex/ir-semantic-guardrails`, uncommitted): new
    `auto_ontology/retrieval/text_to_sql/react/causal_validation.py`,
    modified `run_sql.py`, `prompts.py`,
    `auto_ontology/dal/model_interchange.py`,
    `auto_ontology/server/model_interchange/embed.py`, + tests in
    `test_causal_validation.py`, `test_react_loop.py`,
    `dal/tests/test_model_interchange.py`,
    `server/model_interchange/tests/test_model_interchange.py`
-   **End state:** catalog left on treatment (11 terms, Gen4 live ids);
    semantic compilation left **disabled** via API --- re-enable in
    Settings → Management to resume (enabling triggers a best-effort
    compile pass; all 11 tables are termed, so no new terms are
    expected).

## 13. Conclusion

Neither run demonstrates a statistically reliable strict-accuracy effect
of adding the causal semantic layer (original: 18 vs 18, p=1.0000; after
fix: 16 vs 19, p=0.5811; automated-only after fix: 18 vs 17, p=1.0000).
The after-fix rerun does demonstrate that (a) the comparison can be run
with verified arm isolation and identical runtime, (b) supported-edge
SQL is now deterministically status-guarded, and (c) causal-evidence
answers correctly separate association
(`ASSOCIATION_SUPPORTED`/`CORRELATED_WITH`) from lag-1 Granger
precedence (`PREDICTS`) and from the single unverified
`CAUSAL_HYPOTHESIS` edge --- without claiming proven causation.

------------------------------------------------------------------------

# FINAL NOTE

This handbook is the project's consolidated working context as of 9
December 2026. It combines assignment requirements, available meeting
transcripts, prior architecture discussions, the PRD, the causal
semantic A/B report, and later design decisions about the generic data
model, multi-source acquisition, Component B evidence assessment and
NVIDIA IR customisation.

Before implementing any source connector or editing NVIDIA internals,
verify the live source/API contract and the exact repository commit.
Treat all items marked **\[PROPOSED\]** or **\[OPEN\]** as design work,
not completed functionality.
