# BrandSight AI --- Project Goal

**Project:** BrandSight AI --- AI Search Intelligence & Brand Visibility
Platform\
**GitHub:** https://github.com/PrinceNsut27/BrandSight-AI-.git\
**Default branch:** `main`

## 1. Primary goal

Build a working B2B analytics platform that audits how a brand appears
in collected AI-generated answers, compares its visibility with
competitors, analyzes cited sources, identifies query-level visibility
gaps, and generates evidence-backed Generative Engine Optimization (GEO)
and Answer Engine Optimization (AEO) recommendations.

## 2. Business problem

Customers increasingly ask AI assistants questions such as:

-   What is the best product for a particular need?
-   Which brands are reliable in a category?
-   Compare two competing brands.
-   Recommend a service provider in a particular location.

A brand may be mentioned, explicitly recommended, compared with
competitors, or omitted. Businesses need a repeatable way to inspect
collected responses, compare their brand presence, understand which
sources are cited, and prioritize content and discoverability
improvements.

BrandSight AI organizes this work into an auditable workflow. It does
not claim to know the internal ranking mechanisms of AI platforms or
guarantee that a brand will be recommended.

## 3. Business objectives

1.  Measure whether a target brand is mentioned, recommended, compared,
    or absent in a defined sample of AI-generated responses.
2.  Benchmark the target brand against two to five competitors using the
    same customer-intent queries.
3.  Identify queries where competitors appear but the target brand does
    not.
4.  Analyze URLs and domains actually cited in collected responses.
5.  Convert observed gaps into prioritized GEO/AEO recommendations.
6.  Present findings in an interactive dashboard and exportable client
    audit report.

## 4. Learning and portfolio objectives

-   Demonstrate practical understanding of GEO, AEO, AI response
    analysis, competitive intelligence, and marketing analytics.
-   Apply Python, SQL, FastAPI, Streamlit, data modeling, analytics, and
    visualization.
-   Build a project that can be explained in technical and
    business-growth interviews.
-   Communicate findings using: **problem → evidence → business
    relevance → recommended action → measurement**.

## 5. Target users

-   Brand and marketing managers.
-   Growth managers.
-   Digital marketing agencies.
-   Business owners.
-   Consultants conducting AI search visibility audits.

## 6. MVP scope

The first working version should include:

-   Brand, competitor, and audit management.
-   Customer-intent query library.
-   Manual AI response entry.
-   CSV response import/export.
-   Brand and competitor detection.
-   Mention, recommendation, comparison, and negative-mention
    classification.
-   Visibility metric calculations.
-   Competitor benchmarking and query-level gap analysis.
-   Citation URL/domain analysis.
-   Evidence-linked GEO/AEO recommendations.
-   Streamlit dashboard.
-   FastAPI backend.
-   PDF/CSV audit reports.
-   Automated tests and documentation.

Manual entry and CSV import must work without paid API access. Optional
provider integrations may be added only where access and terms permit.

## 7. Non-goals and integrity rules

-   Do not promise guaranteed AI rankings, mentions, or citations.
-   Do not claim recommendations caused visibility improvements without
    a suitable experiment.
-   Do not scrape or automate access in violation of platform terms.
-   Do not present synthetic demonstration data as live observations.
-   Do not treat a small response sample as a universal measurement of
    an AI platform.
-   Never fabricate responses, citations, metrics, test results, or
    business outcomes.

## 8. Suggested technology stack

  Layer             Technology
  ----------------- --------------------
  Language          Python 3.11+
  Backend           FastAPI, Pydantic
  Database          SQLite, SQLAlchemy
  Frontend          Streamlit
  Analytics         Pandas, NumPy
  Visualization     Plotly
  Testing           Pytest
  Version control   Git, GitHub

## 9. Definition of success

A new user can install the application, initialize the database, create
an audit, add a brand and competitors, add customer-intent queries,
enter or import collected AI responses, run detection and tested
metrics, inspect competitor and citation analysis, review
evidence-linked recommendations, and export an audit report.

All displayed data must show its provenance and sample size.
