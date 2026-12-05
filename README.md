# Scientific Citation Explorer

A lightweight Streamlit web application that performs exactly two operations:ش

1. **Search** for scientific papers on a user-provided research topic using the
   [OpenAlex](https://openalex.org) API and display the results in a structured
   table.
2. **Visualize** the citation relationships between those papers in an
   interactive citation graph with two modes:
   - **Direct Citation Network** — only direct citations among the search
     results.
   - **Extended Citation Network** — search results plus verified external
     citing / cited papers.

The application deliberately implements **only** these two functions and nothing
else.

---

## Technology stack

| Component            | Technology |
| -------------------- | ---------- |
| Programming language | Python 3.10+ |
| Web framework        | Streamlit |
| Academic data source | OpenAlex API |
| HTTP requests        | Requests |
| Data processing      | Pandas |
| Graph construction   | NetworkX |
| Graph visualization  | PyVis |
| Local storage        | SQLite |
| Testing              | Pytest |

---

## Project structure

```text
scientific_citation_explorer/
├── app.py                  # Dependency construction / injection + UI entry point
├── requirements.txt
├── README.md
├── .gitignore
├── .streamlit/             # Streamlit config + secrets
├── config/                 # Settings (API key loading)
├── models/                 # Paper, SearchResult
├── api/                    # OpenAlexClient
├── repositories/           # PaperRepository, CitationRepository
├── services/               # SearchService, CitationService
├── network/                # NetworkBuilder, NetworkFilter
├── visualization/          # GraphVisualizer
├── database/               # DatabaseManager (SQLite cache)
├── ui/                     # search_page, papers_table, citation_graph
└── tests/                  # Pytest suite (mocked responses)
```

Each class has a single responsibility and dependencies are injected through
constructors. All wiring happens in `app.py`.

---

## Setup

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure the OpenAlex API key

Copy the example secrets file and edit it:

```bash
cp .streamlit/secrets.toml.example .streamlit/secrets.toml
```

Open `.streamlit/secrets.toml` and replace the placeholder with your real key:

```toml
OPENALEX_API_KEY = "your_real_openalex_api_key"
```

Get a free key at <https://openalex.org/settings/api-key>.

> `.streamlit/secrets.toml` is git-ignored and must never be committed.

---

## Run the application

```bash
python -m streamlit run app.py
```

The app shows three sections:

- **Search** — enter a research topic and click **Search**.
- **Scientific Papers Table** — the four-column results table.
- **Citation Graph** — switch between **Direct** and **Extended** citation
  networks.

---

## Run the tests

Tests use mocked OpenAlex responses and never hit the live API:

```bash
python -m pytest tests/ -v
```

---

## Architecture notes

### Citation direction

If **Paper A cites Paper B**, the graph contains a directed edge
`A ──► B` (`graph.add_edge(A.work_id, B.work_id)`). The arrow always points from
the *citing* paper to the *cited* paper. Edges are created **only** from
verified OpenAlex citation data — never from title similarity, shared authors,
or topic matching.

### Data integrity

* All metadata originates from OpenAlex.
* `citation_count` is the number of **incoming** citations
  (`cited_by_count` in OpenAlex).
* `references_count` is the number of **outgoing** references
  (`referenced_works_count` in OpenAlex).
* Missing information is represented as missing, never guessed.

#For testing the application:

https://scientific-citation-explorer.streamlit.app/

### Caching

* Streamlit `@st.cache_data` / `@st.cache_resource` prevent repeated OpenAlex
  requests and avoid recomputation across reruns and graph-mode switches.
* A SQLite cache (`DatabaseManager`) persists papers and verified citations
  locally.
