# BrandSight AI

**See how your brand shows up in AI answers—and where competitors are getting noticed instead.**

BrandSight AI is a small business-intelligence platform for auditing brand visibility in collected AI-generated responses. It helps a team understand whether a brand is mentioned or recommended, which competitors appear alongside it, what sources are cited, and where there may be opportunities to improve discoverability.

The idea is straightforward: collect a defined set of AI answers, analyse them consistently, and turn the findings into practical actions. The platform is designed to make that process easier to inspect and explain.

> **A note on the data:** BrandSight AI analyses responses that have already been collected. It does not currently monitor ChatGPT, Gemini, or Perplexity continuously, and it does not promise better rankings or citations. Demo records are labelled as synthetic so they are not mistaken for live observations.

---

## What you can do with it

- **Set up a brand audit** with a target brand, aliases, competitors, and a defined audit scope.
- **Build a query set** around customer intent, including informational, comparison, recommendation, and transactional searches.
- **Add AI responses** manually or import them from a validated CSV file.
- **Review brand visibility** to see where the target brand and its competitors appear.
- **Inspect citations** by extracting URLs found in the collected responses and grouping them by domain.
- **Find visibility gaps** where competitors appear in the sample but the target brand does not.
- **Review GEO/AEO suggestions** linked to the evidence in the audit.
- **Export reports** as CSV files or an executive PDF.

## Dashboard

The Streamlit dashboard is organised around the audit workflow:

1. Executive Overview
2. Brand Visibility
3. AI Platform Comparison
4. Competitor Intelligence
5. Search Query Analysis
6. Citation Intelligence
7. GEO/AEO Recommendations
8. Audit History and Data Quality

The dashboard uses the same application services as the FastAPI backend, so the calculations and business rules are not separately reimplemented in the UI.

---

## How the analysis works

Every audit is based on a defined set of collected responses. Brand and competitor mentions are detected using configured names and aliases. The detection logic distinguishes ordinary mentions, explicit recommendations, comparisons, and negative or cautionary references. Ambiguous matches can be sent for human review.

The analytics layer calculates six measures:

| Metric | What it tells you |
|---|---|
| Brand Mention Rate | Share of valid responses that mention the target brand |
| Brand Recommendation Rate | Share of valid responses that explicitly recommend the target brand |
| Competitor Mention Rate | Share of valid responses that mention each competitor |
| Share of AI Voice | Target brand's share of response-level appearances across tracked entities |
| Query Coverage | Share of queries with collected responses where the target brand appears |
| Citation Frequency | Number of unique valid citations per collected response |

Each metric includes its counting unit, numerator, denominator, and sample size. Results describe the collected sample—not every answer an AI platform might generate. Small samples and non-comparable data slices should be treated cautiously.

## Data quality and transparency

BrandSight AI keeps the origin of each response visible:

- `manual` — entered by a user
- `api` — collected through a configured provider integration
- `synthetic_demo` — generated demo data for exploring the application

The optional provider adapter is disabled by default. Manual entry and CSV import are available without paid API access. The project does not rely on unauthorised scraping.

Citation analysis only extracts URLs present in the response text. A cited URL is evidence that it appeared in that response; it is not proof that the source caused an AI recommendation.

---

## Tech stack

- **Language:** Python
- **Backend:** FastAPI, Pydantic
- **Database:** SQLite, SQLAlchemy
- **Dashboard:** Streamlit
- **Analytics:** Pandas, NumPy
- **Charts:** Plotly
- **Reports:** CSV and PDF
- **Testing:** Pytest, HTTPX

## Run it locally

### 1. Clone the repository

```bash
git clone https://github.com/PrinceNsut27/BrandSight-AI-.git
cd BrandSight-AI-
```

### 2. Create and activate a virtual environment

**Windows PowerShell**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure the environment

Copy `.env.example` to `.env` and adjust values only if needed. The default setup uses a local SQLite database.

**Windows PowerShell**
```powershell
Copy-Item .env.example .env
```

**macOS / Linux**
```bash
cp .env.example .env
```

### 5. Initialise the database

```bash
python -m app.db.init_db
```

To load the clearly labelled sample audit data as well:

```bash
python -m app.db.init_db --seed-demo
```

### 6. Start the Streamlit dashboard

Run this command from the repository root:

```bash
streamlit run dashboard/app.py
```

### 7. (Optional) Start the FastAPI backend

In a separate terminal:

```bash
uvicorn app.main:app --reload
```

The API documentation is available at `http://127.0.0.1:8000/docs`.

### 8. Run the tests

```bash
pytest -v
```

---

## Deploy the dashboard to Streamlit Community Cloud

The dashboard entry point is:

```text
dashboard/app.py
```

To publish it:

1. Push the project to GitHub.
2. Open [Streamlit Community Cloud](https://share.streamlit.io/).
3. Choose **Create app** and select the `PrinceNsut27/BrandSight-AI-` repository.
4. Select the `main` branch.
5. Set the **Main file path** to `dashboard/app.py`.
6. Choose **Deploy**.

The project uses SQLite by default. On hosted deployments, local app storage may not be durable across restarts or rebuilds. Treat the hosted version as a demo unless you configure a persistent external database and appropriate storage. Do not add credentials or private data to the repository; use Streamlit's Secrets settings for any future integrations that require secrets.

---

## Project layout

```text
BrandSight-AI-/
├── app/
│   ├── api/             # FastAPI routes and error handling
│   ├── db/              # Database setup and demo seed
│   ├── models/          # SQLAlchemy models
│   ├── schemas/         # Request and response validation
│   └── services/        # Audit, detection, analytics, citations, reports
├── dashboard/
│   ├── app.py           # Streamlit entry point
│   ├── components/      # Shared dashboard components
│   └── pages_views/     # Dashboard page implementations
├── docs/                # Architecture, API, data and metric documentation
├── tests/               # Unit, API and integration tests
├── data/                # Local database location (not committed)
├── .env.example
├── requirements.txt
└── README.md
```

## Current scope and limitations

- This is an audit and analysis tool for collected AI responses, not a live AI-search monitoring service.
- Provider-based collection is an optional extension and is disabled by default.
- Results depend on the queries, platforms, dates, and responses included in each audit.
- Brand detection uses configured aliases and rule-based context patterns; ambiguous cases should be reviewed.
- GEO/AEO recommendations are evidence-informed suggestions, not guaranteed outcomes.
- The default SQLite database is intended for local development and demos. A persistent database should be configured before relying on a hosted deployment for long-term data storage.

## Project documentation

For implementation details, see:

- [Architecture](docs/ARCHITECTURE.md)
- [Data dictionary](docs/DATA_DICTIONARY.md)
- [Metrics methodology](docs/METRICS_METHODOLOGY.md)
- [API guide](docs/API_GUIDE.md)
- [Project tracker](docs/PROJECT_TRACKER.md)

---

Built as a hands-on project to explore AI search visibility, competitor intelligence, analytics, and practical GEO/AEO workflows.
