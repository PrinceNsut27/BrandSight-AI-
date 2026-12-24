# BrandSight AI --- Task Tracker

**Repository:** https://github.com/PrinceNsut27/BrandSight-AI-.git\
**Default branch:** `main`

Update this file after each development phase. Mark a task **Done** only
after the feature has been implemented, inspected, and relevant tests
have been run.

## Status definitions

-   **Pending:** Not started.
-   **In Progress:** Currently being implemented.
-   **Blocked:** Cannot proceed; explain why.
-   **Done:** Implementation and verification completed.
-   **Needs Review:** Implemented but requires review or additional
    testing.

## Master task list

  -------------------------------------------------------------------------
  ID                Task              Definition of done  Initial status
  ----------------- ----------------- ------------------- -----------------
  T01               Inspect           Verify branch,      Done
                    repository and    files,              
                    runtime           dependencies,       
                                      environment, and    
                                      current state       

  T02               Project scaffold  Create folders,     Done
                                      requirements,       
                                      `.env.example`,     
                                      `.gitignore`, and   
                                      README              

  T03               Architecture and  Document            Done
                    documentation     architecture,       
                                      schema, metrics,    
                                      scope, and          
                                      limitations         

  T04               Database          Implement           Done
                                      SQLAlchemy models,  
                                      relationships,      
                                      constraints,        
                                      indexes, and        
                                      initialization      

  T05               Brand and audit   CRUD for brands,    Done
                    management        competitors, and    
                                      audits with         
                                      validation          

  T06               Query             CRUD for queries    Done
                    intelligence      and six             
                                      customer-intent     
                                      categories          

  T07               Response          Manual entry and    Done
                    ingestion         CSV import with     
                                      provenance and      
                                      validation          

  T08               Detection engine  Detect aliases and  Done
                                      classify mention,   
                                      recommendation,     
                                      comparison, and     
                                      negative mention    

  T09               Metrics engine    Implement           Done
                                      documented formulas 
                                      and hand-calculated 
                                      unit tests          

  T10               Competitor        Query-level         Done
                    intelligence      comparison,         
                                      platform/intent     
                                      views, and gap      
                                      analysis            

  T11               Citation          Extract actual      Done
                    intelligence      response URLs,      
                                      normalize domains,  
                                      and analyze         
                                      frequency           

  T12               Recommendation    Generate            Done
                    engine            prioritized         
                                      recommendations     
                                      linked to evidence  

  T13               FastAPI backend   Validated           Done
                                      endpoints, error    
                                      handling, and       
                                      OpenAPI             
                                      documentation       

  T14               Streamlit         Functional pages,   Done
                    dashboard         filters, charts,    
                                      tables, and         
                                      empty/error states  

  T15               Reporting         Client-ready        Done
                                      CSV/PDF reports     
                                      with methods and    
                                      limitations         

  T16               Testing           Run unit, API, and  Done
                                      integration tests;  
                                      fix failures        

  T17               Documentation and README, setup       Done
                    QA                guide, screenshots, 
                                      and                 
                                      clean-environment   
                                      walkthrough         

  T18               GitHub delivery   Commit and push     In Progress
                                      verified work to    
                                      the existing        
                                      repository          
  -------------------------------------------------------------------------

## Detailed task breakdown

### T01 --- Repository and environment inspection

-   [x] Check current branch and `git status`.
-   [x] Inspect all existing files and folders.
-   [x] Confirm whether repository is empty or has changed.
-   [x] Check Python version and installed dependencies.
-   [x] Identify existing application entry points and tests.
-   [x] Record risks and implementation assumptions.

### T02 --- Project scaffold

-   [x] Create modular application folders.
-   [x] Create `requirements.txt`.
-   [x] Create `.env.example` with variable names only.
-   [x] Create `.gitignore`.
-   [x] Create README skeleton.
-   [x] Create `docs/PROJECT_TRACKER.md`.

### T03 --- Architecture and documentation

-   [x] Document application architecture.
-   [x] Document database entities and relationships.
-   [x] Document metric formulas and denominators.
-   [x] Document project scope and limitations.
-   [x] Document data provenance rules.

### T04 --- Database

-   [x] Create SQLAlchemy models.
-   [x] Add relationships and foreign keys.
-   [x] Add constraints and indexes.
-   [x] Add timestamps.
-   [x] Add database initialization.
-   [x] Test CRUD and relationships.

### T05 --- Brand and audit management

-   [x] Create, list, update, and archive audits.
-   [x] Create and manage target brands.
-   [x] Store brand aliases and website.
-   [x] Add two to five competitors per audit.
-   [x] Validate required fields and URLs.
-   [x] Test duplicates and invalid records.

### T06 --- Query intelligence

-   [x] Support informational intent.
-   [x] Support commercial investigation intent.
-   [x] Support transactional intent.
-   [x] Support comparison intent.
-   [x] Support recommendation intent.
-   [x] Support local discovery intent.
-   [x] Add at least 30 clearly labelled demo queries.
-   [x] Add query CSV import/export.

### T07 --- Response ingestion

-   [x] Implement manual response entry.
-   [x] Create downloadable CSV template.
-   [x] Implement CSV validation and import summary.
-   [x] Store platform/provider and model where known.
-   [x] Store timestamp and collection method.
-   [x] Label records `manual`, `api`, or `synthetic_demo`.
-   [x] Test malformed files and duplicate handling.

### T08 --- Detection engine

-   [x] Detect brand names and aliases.
-   [x] Distinguish mentions from recommendations.
-   [x] Identify comparison language.
-   [x] Identify negative/cautionary mentions.
-   [x] Add human review for uncertain classifications.
-   [x] Test aliases, ambiguous names, and negation.

### T09 --- Metrics engine

-   [x] Brand Mention Rate.
-   [x] Brand Recommendation Rate.
-   [x] Competitor Mention Rate.
-   [x] Share of AI Voice.
-   [x] Query Coverage.
-   [x] Citation Frequency.
-   [x] Document numerator, denominator, unit, deduplication, and
    missing-data rules.
-   [x] Test formulas using hand-calculated expected values.

### T10 --- Competitor intelligence

-   [x] Query-level brand presence matrix.
-   [x] Competitor mention/recommendation comparison.
-   [x] Share of AI Voice comparison.
-   [x] Platform-wise comparison.
-   [x] Intent-wise comparison.
-   [x] Identify queries where competitors appear and target brand is
    absent.
-   [x] Show sample sizes and comparability warnings.

### T11 --- Citation intelligence

-   [x] Extract URLs only from collected responses.
-   [x] Normalize domains.
-   [x] Count citations using documented rules.
-   [x] Analyze citations by platform and intent.
-   [x] Test malformed and duplicate URLs.

### T12 --- Recommendation engine

-   [x] Link each recommendation to audit evidence.
-   [x] Include issue, action, business relevance, priority, and future
    metric.
-   [x] Include evidence-strength label.
-   [x] Allow review/edit/dismiss.
-   [x] Avoid ranking guarantees.

### T13 --- FastAPI backend

-   [x] Add Pydantic schemas.
-   [x] Add CRUD and analysis endpoints.
-   [x] Add consistent error handling.
-   [x] Add OpenAPI documentation.
-   [x] Test success and failure cases.

### T14 --- Streamlit dashboard

-   [x] Executive Overview.
-   [x] Brand Visibility Analytics.
-   [x] AI Platform Comparison.
-   [x] Competitor Intelligence.
-   [x] Search Query Analysis.
-   [x] Citation Intelligence.
-   [x] GEO/AEO Recommendations.
-   [x] Audit History and Data Quality.
-   [x] Connect all charts to stored data.
-   [x] Add loading, empty, and error states.

### T15 --- Reporting

-   [x] CSV export.
-   [x] PDF audit report.
-   [x] Include scope, methods, sample sizes, metrics, gaps, citations,
    recommendations, and limitations.
-   [x] Label synthetic data in exported reports.

### T16 --- Testing

-   [x] Unit tests.
-   [x] API tests.
-   [x] Integration tests.
-   [x] Empty dataset tests.
-   [x] Metric formula tests.
-   [x] Report export tests.
-   [x] Fix and rerun failures.

### T17 --- Documentation and QA

-   [x] Complete README setup guide.
-   [x] Add architecture and data dictionary.
-   [x] Add metric methodology.
-   [ ] Add screenshots. *(Headless CLI/API/import QA completed; live browser screenshots not captured)*
-   [x] Test clean installation.
-   [x] Verify no fake buttons or hardcoded metrics.
-   [x] Verify no secrets are committed.

### T18 --- GitHub delivery

-   [ ] Review `git status`.
-   [ ] Review `git diff`.
-   [ ] Run full tests.
-   [ ] Commit with meaningful message.
-   [ ] Push to existing `main` branch without force push.
-   [ ] Record commit SHA and delivery status.

## Progress log template

``` text
DATE:
PHASE / TASK ID:
GOAL:
FILES CREATED OR MODIFIED:
FUNCTIONALITY IMPLEMENTED:
COMMANDS RUN:
TESTS PASSED:
TESTS FAILED:
SCREENSHOTS OR DEMO EVIDENCE:
KNOWN ISSUES:
NEXT TASK:
COMMIT SHA:
```
