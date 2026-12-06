# 0007. Technology adoption: need-driven in PGDT, a public showcase for the rest, and a person who can run each tool

- Date: 2026-09-12
- Decided by: project lead
- Status: accepted, amended by 0009 (for Airflow: the timing in §1 and the IWA-87
  condition in the Consequences), by 0010 (§4: the project lead reviews the
  adoption PR after it merges, not before), and by 0023 (the rule extends to the team's
  own control plane, and every new mechanism names its mainstream equivalent), and by 0061 (§1: TimescaleDB is
  dropped; partitioning follows 0061)

## Context

Most of PGDT's machinery is written by hand. That includes the data contracts, the
lineage declarations, the run registry, and the pipeline sequencing. Each piece has
a widely used industry counterpart: dbt tests, OpenLineage, MLflow, Airflow. Using
those counterparts where they fit has three benefits:

- the system is easier to hand over and to operate;
- people who join or take over PGDT will recognise the tools;
- the people who work on the project build skills that are useful beyond it.

Two tensions shape where to use them.

- **The roadmap's rule.** Infrastructure should be pulled by a felt cost, not pushed
  by a plan, and the estimation engine is the asset. A framework adopted with no
  need is cost and nothing else.
- **The September outages.** The databases went down silently twice in three days,
  on 9/10 and on 9/11–12 (IWA-88, IWA-96). The weakest layer is where the databases
  run, not which tools sit on top of them.

## Decision

1. **Need-driven inside PGDT.** A framework enters PGDT only where PGDT has a genuine
   need, recorded on a ticket together with the reason. The fits and their triggers
   today:
   - **On this host, after the stabilisation sprint (Q4 2026):**
     - MLflow, for experiment tracking over the run registry;
     - dbt, for the canonical and publication layers;
     - Parquet and Delta Lake, for content-hashed snapshots of run inputs and for the
       web product's analytics layer.
   - **When the lab's Linux server is available:**
     - move the databases off Docker Desktop;
     - **Airflow** for orchestration, chosen over Dagster by the project lead;
     - Prometheus and Grafana alerting, replacing the stop-gap watchdog.
   - **When cloud hosting is purchased, before company logins in 2027:**
     - Terraform;
     - an S3 lakehouse for the publication tier only (NDA data stays on-premises,
       contract C28);
     - ECS or EKS for the web product.
2. **Choosing new capability.** When PGDT grows, prefer directions that genuinely need
   these frameworks. Two examples: national weather grids at full resolution, whose
   volume justifies Spark or Ray; and public real-time feeds, which need streaming.
   A capability is never invented just to use a framework. Each one is justified on
   its own ticket.
3. **A public showcase for the rest.** Frameworks PGDT does not need today, starting
   with Kafka and Flink for streaming, are built in a separate public repository. That
   repository has:
   - its own history;
   - public data only;
   - CI hosted by GitHub.

   This follows the pre-release audit of 2026-09-11.
4. **A person who can run each tool.** Agents build and adopt the frameworks at full
   speed, and production work is never gated on a person's hands-on time. The knowledge
   must still not live only with agents. So each adopted framework comes with a
   runbook and a short architecture note that a person can follow, and the project
   lead reviews the adoption PR.
5. **The estimate keeps priority.** Framework work belongs to the platform engineer
   and to roles added for it. It never takes the estimation scientist's time.
6. **Claims follow evidence.** Anything said about PGDT outside the project, whether
   in a talk, a proposal, a paper or a profile, maps to a pull request, a commit or a
   measured figure.
   - Reliability is stated only once it has been measured.
   - Partner and client names are used only once the professor clears them.

## Consequences

- The roadmap's Tier 3 table gives orchestration a trigger (the server move) and a
  tool (Airflow). A new section lists the adoption phases.
- IWA-99 tracks the phases. None of them starts before the stabilisation sprint
  (IWA-87) passes its exit check.
- This rules out Kafka, Kubernetes or Spark inside PGDT without a need recorded on a
  ticket, and frameworks added for their own sake.

## Evidence

- The project lead's decisions, 2026-09-12.
- `docs/ROADMAP.md`, Tier 3.
- IWA-87, IWA-88, IWA-96, IWA-99.
- The pre-release audit, 2026-09-11.
