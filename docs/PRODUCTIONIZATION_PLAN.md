# Productionization plan: serving production while development continues

2026-07-30. A design proposal for the problems listed in `docs/ARCHITECTURE.md`. The premise: new features keep being built in the development environment, and at each milestone a release goes out to the production server and is run there. Product direction (which decisions the product supports) follows the separate product roadmap; this document covers **delivery design** only.

Amended since: decision 0033 (2026-10-22) replaces the §2 row on the API (noted in that row), and decision 0034 (2026-10-22) makes the estimation model a pluggable component, so "the engine" below means the registered champion behind one engine interface. The rest of the proposal stands as written.

## 0. Settle what kind of product this is first

The shape of production follows from what is sold. What is handled here is **a data product, not a web application**.

- Updates are **batch runs on the fiscal-year and monthly calendar** of the sources, not real-time processing
- What a customer receives is **a versioned set of figures** (demand, PV and headroom per distribution substation); an interactive page is only one way of showing it
- Computation can be rebuilt by re-running it. **The only thing that cannot be recovered once lost is the content of the database**
- **Interaction still works** on a page. The expensive computation does not depend on the user's input, so it can be done in advance (§7)

From these three points, production looks like this. **Production needs no ingestion pipeline.** It holds only "the published artefacts" and "the layer that shows them"; neither the 6.1 GB of raw data nor the 114 scripts are placed in production. This cuts size and attack surface by an order of magnitude.

## 1. Core proposal: the unit of release is a versioned data product

**Promote three mechanisms that already exist, as they are, into production components.** Mechanisms of our own that have passed two independent audits are safer than a new system brought in from outside.

| What already exists | Original purpose | Role once promoted |
|---|---|---|
| **The freeze bundle** (`L1_code` / `L2_data` / `L3_golden` / `runtime` + `reproduce.sh`) | the paper's reproducibility | **The release artefact.** Production only restores it; keeping the previous version is the rollback |
| **The offline Parquet layer + MANIFEST** (row counts, sha256, generating SQL) | a self-contained paper axis | **The delivery format.** Versioned files that can be read without starting the database |
| **The 18 contracts + `key_numbers.json` + `estimation_run.is_published` / `git_commit`** | self-checks during development | **The release gate and provenance.** A version that does not pass cannot be released |

### Flow

```
development                      gate                         production
───────────                      ────                         ──────────
ingest → estimate → artefacts → assemble a release candidate → restore and swap in
(114 scripts, 6.1 GB raw)        (1) the 18 contracts
                                 (2) key_numbers = database
                                 (3) golden values match (L3_golden)
                                 (4) NDA exclusion (machine-enforced)
                                 (5) the change from the previous version explained
                                      ↓ only if all pass
                                 release candidate = freeze bundle
```

**The gate is decided by machines, not by a person's judgement.** (1) to (4) are already automated; only (5), explaining the change, remains human work. A release whose figures moved against the previous version is not shipped unless "why they moved" can be said in one line.

### The staging environment already exists

`reproduce.sh` **restores a release candidate into an isolated container (on another port) and checks it**. That is the staging environment itself; no new server is needed. Every release passes through it before production.

## 2. Production layout (the smallest form one person can run)

| Element | Layout | Reason |
|---|---|---|
| Hosts | **one virtual server + Docker Compose** | no Kubernetes: running it costs more than it gives |
| Database | the published subset only | `canonical` and the tables for publication only. `public_data` (57 GB of raw data), `validation` (the answer key) and `proprietary` (NDA) are **not loaded** |
| Presentation | static HTML (the explorer) + Parquet downloads | the current explorer is a self-contained static file, already the right shape for production |
| API | **build none until a customer asks.** *Amended by decision 0033:* a read-only API in `dt/api/` is built now over a publication database; its first consumer is the grid front end in `web/` | building one first means maintaining a contract nobody uses. 0033: the output shape has settled (estimate-0.6.5) and the API has a first consumer |
| Permissions | separate read-only roles | today everything runs as the `postgres` superuser; production separates them |
| Secrets | injected from the host's environment | development passwords are not reused in production |

Without raw data and the answer key, the production database falls from development's 73 GB to **a few GB**. The Parquet equivalent is about the same.

## 3. Order of work

### P0: abstract the database connection (the precondition for everything)

Today **92 files** reach the database through `docker exec ... psql`. That assumes the Docker CLI and a container on the same host, so **a database on another host or a managed service is impossible in principle**. Every production discussion stops here.

The change is small. Replace only the inside of `qdf()` / `psql()`: with `DT_DSN` (a connection string) set, connect through the driver; without it, fall back to the current `docker exec`. **The 92 calling files are not touched.** Every existing contract and the engine's output staying unchanged serves as the test.

### P1: infrastructure as code

| Item | Now | Fix |
|---|---|---|
| Volume | declared only, `external: true` | put the creation and restore steps for a new host next to the compose file |
| Initialisation SQL | `C:/srv/lab_database/init` (outside the repository) | move it to `db/init/` under version control |
| Performance settings | `postgresql.auto.conf` inside the volume | declare them as `db/postgresql.tuned.conf`, computed from the host's memory |
| 3 visualisation containers | created by hand, not in code | add them to compose, or drop them in production (they are development tools) |

Once P0 and P1 are done, **the project can move to another host**.

### P2: pin the compute layer

Build the engine into an image and reproduce, beyond `requirements_lock.txt`, the OS, the locale and the C libraries (eccodes, GDAL). That removes the class of incident where "development and production give different results".

### P3: operating routine

| Area | What to do |
|---|---|
| Execution | declare the ingestion dependencies and let a machine decide the order. Make or a thin runner is enough to start; no dedicated platform until the scale needs one |
| CI | run the 18 contracts on every commit; a failure stops the release |
| Backup | a daily `pg_dump` to separate media. **Once a quarter, actually restore it as a test** |
| Monitoring | record ingestion freshness, row counts and contract results, and show them in the existing Grafana. `estimation_run` already works as the home of provenance |
| Versions and retirement | document version numbers, retention periods and retirement notice |

## 4. Three lines that do not move

### 4.1 The NDA assets are excluded by a machine

The paid NDA smart-meter standard statistics **must never reach production**. Today contracts C12/C13 check references and registration, and it is confirmed that they are not in the freeze bundle. **The same check runs when a release candidate is assembled; if anything has leaked in, the assembly itself fails.** This is a contractual matter, not hygiene, and it must not depend on anyone's attention.

### 4.2 The layered confidence goes into the delivery contract

Companies use the figures for investment decisions. Hand over a bare value and **the estimate's limits enter the decision unseen**. The unit returned is not one value but the tuple `{value, confidence interval, tier (measured / measured shape only / model), as-of date, method}`. Station-level values scatter by about 20 %, and the headroom judgement has a precision of 47 %. **Deliver this as the structure of the data, not as a footnote.**

### 4.3 A backup whose restore was never tried does not exist

As this project has already learned, **having passed once is no proof of reproduction, and a pointer is not the thing it points to**. Backups are the same: they become backups only when a restore test runs regularly.

## 5. What not to do (avoiding overdesign)

1. **No Kubernetes.** One host is enough at this scale, and running it costs more than it gives
2. **No real-time processing.** Updates follow the fiscal-year and monthly calendar; nothing requires real time
3. **No general-purpose API.** A contract made before the customer's use is known becomes a liability. If interaction is offered, one endpoint per decision product (§7.5)
4. **Production is not a mirror of development.** Production needs neither the 6.1 GB of raw data nor the 114 ingestion scripts
5. **No raw data in git.** Identity is guaranteed by a MANIFEST (row counts, sha256); the files live elsewhere
6. **Do not rewrite the 92 files.** One abstraction in one place is enough

## 6. Release cadence

**Follow the data calendar, not every commit.** Sales and demand statistics are yearly, OCCTO's supply and demand monthly, and each utility's flows follow its publication. The development environment runs the contracts daily; releases to production follow **the points where the data is updated**. That can be run by one person.

## 7. How interaction works: a two-speed design

§0 settled that this is "a data product, not a web application". That does not change. But **interaction works**: a user can change a condition on a page and see the result at once. This section gives the design.

### 7.1 The split is decided by "does it depend on the user's input", not by size

"The data is too large to be real time" is the wrong reason. Measured, the whole baseline is 220 MB (6,270 stations × 8,760 hours × float32) and fits in memory.

| Operation | Measured |
|---|---|
| Add a PV increment to one station (selecting one station on the map) | 0.0 ms |
| **Add an increment to all 6,270 stations nationally at once** | **30 ms** |
| Re-judge the headroom of every station nationally (the daytime 5th percentile) | 137 ms |
| Recompute the national peaks and means | 23 ms |

What is expensive is not size but **the inverse problem**. Inferring the unseen substation demand from public transmission-line flows takes 10 to 30 minutes nationally, but **it does not depend on the user's input**. The FY2024 estimate does not change when a user asks "what if 5 MW of PV were added here".

**The forward problem** (adding a condition to a known baseline), by contrast, takes tens of milliseconds, as in the table above.

So the layers split like this:

> **Computation that does not depend on the user's input is done in advance in development. Only computation that does depend on it runs in production.**

Splitting by size leads to the wrong investment decision, "buy a bigger machine and it becomes real time". With this criterion, where each new feature belongs is decided every time without hesitation.

### 7.2 What is precomputed is the basis, not the answers

Not every scenario can be computed in advance: if any capacity can be placed at any of 6,270 stations, the number of scenarios is unbounded. **Decompose rather than enumerate.**

```
precomputed (expensive, independent of input)   baseline + unit responses
                                                (the output shape of 1 MW of PV, the charging shape of 1 electric vehicle, ...)

computed on the spot (cheap, input-dependent)   result = baseline ⊕ user coefficient × unit response
```

Production holds not "pre-whipped answers" but **the baseline and a small number of basis vectors**. Any input can then be answered exactly.

### 7.3 This is not simulated interaction

As long as the decomposition is mathematically correct, the computation on the spot is **real computation**, not a near answer looked up in a table.

Simulated interaction means something else: **computing only a limited set of scenarios in advance while the page appears to accept any input**. Sooner or later that breaks in the customer's hands. **This project's greatest asset is trust; trust must not be wagered for the look of interaction.**

### 7.4 Say in the returned value where linearity breaks

The scenario algebra stops holding in two places.

1. **Non-linearity**: when adding PV causes curtailment, the curtailed amount depends on the flow after the addition, so simple addition cannot express it
2. **Constraint violation**: past a transformer's rating the behaviour changes, and linear addition returns physically impossible values

Do not avoid these; **include the range of validity in the returned value**. Add **`range of validity`** to the §4.2 tuple `{value, confidence interval, tier, as-of date, method}`; a request outside the range is marked "needs a full recomputation" and sent to asynchronous processing. Separate the fast answer from the exact one, and never hide from the user which one they are looking at. This is standard engineering practice (multi-fidelity) and serves honesty and usability at once.

### 7.5 Refining §5 item 3: not "no API" but "no general-purpose API"

When §5 said "do not build an API first", it meant that **a general-purpose contract made before the use is known becomes a liability**. Offering interaction does need endpoints. But what is built is not a general query interface; it is **one endpoint per decision product**.

- one for connection screening (input: location and capacity; output: headroom, yes or no, and the range of validity)
- one for curtailment risk

Inputs and outputs are defined in the language of the decision. The table structure is not exposed: table shapes will keep changing, but the decision's question does not.

### 7.6 What production holds (supplementing §2)

From the above, production holds only these three:

| What | Approximate size |
|---|---|
| The versioned baseline (Parquet) | a few hundred MB |
| The basis of unit responses | a few MB |
| The scenario operators + one endpoint per decision product + the pages | small |

**Running production without a database becomes a realistic choice.** Production needs neither the estimation engine, nor the ingestion pipeline, nor the raw data. Operating effort and attack surface fall by an order of magnitude.
