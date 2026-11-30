# ArticleAid 📝

> An AI-powered academic journal article writing assistant designed to streamline the research, drafting, formatting, and submission preparation lifecycle — built entirely with free tools.

---

## 🚀 Quick Start

ArticleAid comes with one-click launcher scripts for Windows:

### Option 1: Start Everything at Once
Double-click `start_all.bat` or run:
```bat
start_all.bat
```
This automatically launches both the FastAPI backend and Vite React frontend in separate windows.

### Option 2: Start Separately
- **Backend:** Run `start_backend.bat` (accessible at http://localhost:8000, Swagger docs at http://localhost:8000/docs)
- **Frontend:** Run `start_frontend.bat` (accessible at http://localhost:5173)

---

## 🛠️ Architecture & Tech Stack

- **Frontend:** React 19 + Vite + TipTap Rich Text Editor + Tailwind CSS + Lucide Icons + React Router
- **Backend:** FastAPI (Python 3.12) + SQLAlchemy Async + aiosqlite (SQLite)
- **Document Export:** python-docx (.docx), Markdown (.md), and PDF
- **Research Engine:** OpenAlex API, CrossRef API, arXiv API, and Semantic Scholar
- **Journal Intelligence:** Automated guidelines scraper & DOAJ / Sherpa Romeo integration

---

## 🧠 LLM Providers (Cloud Free-Tier + Optional Local)

ArticleAid supports multiple LLM providers out of the box through a unified adapter. You can choose which provider to use at any time:

### Tier 1 — Free Cloud APIs (Recommended, Lightweight)
| Provider | Free Tier Info | Get Free API Key |
|---|---|---|
| **Groq** | Ultra-fast inference on Llama 3.1, Mixtral | [console.groq.com](https://console.groq.com) |
| **Google Gemini** | Free Gemini 1.5/2.0 Flash (high rate limits) | [aistudio.google.com](https://aistudio.google.com) |
| **OpenRouter** | 100+ models, many completely free | [openrouter.ai](https://openrouter.ai) |
| **Mistral AI** | Free tier for Mistral 7B & Mixtral | [console.mistral.ai](https://console.mistral.ai) |
| **Cohere** | Free trial tier for Command R/R+ | [dashboard.cohere.com](https://dashboard.cohere.com) |
| **Together AI** | Free signup credits | [api.together.xyz](https://api.together.xyz) |
| **Hugging Face** | Free inference API | [huggingface.co/settings/tokens](https://huggingface.co/settings/tokens) |

### Tier 2 — No API Key Required (Local / Offline)
| Tool | Setup | Hardware Requirement |
|---|---|---|
| **Ollama** | Run `ollama serve` locally | Requires 8 GB+ RAM / GPU |

To set your keys, simply open `backend/.env` in any text editor and paste your free API key into the corresponding field (e.g., `GROQ_API_KEY=gsk_...` or `GEMINI_API_KEY=AIza...`).

---

## 📂 Project Structure

```
Article_Aid/
├── backend/
│   ├── models/            # SQLAlchemy models (Project, Section, Reference)
│   ├── schemas/           # Pydantic validation schemas
│   ├── routers/           # 9 API Routers (Projects, Sections, References, LLM,
│   │                      #   Journal, Drafting, Research, Export, Quality)
│   ├── services/          # Services (LLM Adapter, Journal Scraper, Citation,
│   │                      #   Drafting, Research, Export, Quality)
│   ├── database.py        # SQLite async session & engine
│   ├── config.py          # App configuration & .env loader
│   ├── main.py            # FastAPI entry point & CORS
│   └── requirements.txt   # Python dependencies
├── frontend/
│   ├── src/
│   │   ├── api/           # Axios API client functions
│   │   ├── components/    # Layout, Sidebar, SectionEditor (TipTap),
│   │   │                  #   ProviderSelector, ReferencePanel, WordCountBadge
│   │   ├── pages/         # Dashboard, NewProject, Editor
│   │   ├── App.jsx        # Routing
│   │   └── main.jsx       # React entry
│   ├── vite.config.js     # Vite configuration + proxy
│   └── package.json       # Frontend dependencies
├── start_all.bat          # Master launcher
├── start_backend.bat      # Backend launcher
├── start_frontend.bat     # Frontend launcher
└── README.md
```

---

## 🔌 API Endpoints Reference

- `GET /` — Backend health check
- `POST /api/projects/` / `GET /api/projects/` — Project CRUD
- `POST /api/projects/{id}/sections/` — Section management
- `POST /api/projects/{id}/references/` — Reference & DOI management
- `POST /api/llm/generate` — Universal LLM generation with streaming
- `POST /api/journal/lookup` — Scrapes or searches journal author guidelines
- `POST /api/drafting/outline` — AI-generated article outline
- `POST /api/drafting/section` — AI section drafting with journal-rule awareness
- `POST /api/research/search` — Search OpenAlex, arXiv, and Semantic Scholar
- `POST /api/research/summarize` — Summarize academic papers
- `POST /api/export/docx` — Export to Word (.docx)
- `POST /api/export/markdown` — Export to Markdown (.md)
- `POST /api/quality/check` — Compliance and word-count verification
