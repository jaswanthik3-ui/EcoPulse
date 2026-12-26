# AI-Powered Sustainability Action Planner

An intelligent full-stack sustainability assistant that helps users track daily resource consumption, calculate carbon footprints using documented Python emission factors, and receive RAG-grounded, personalized eco-friendly recommendations powered by FAISS, Hugging Face embeddings, and Groq Cloud API.

## Tech Stack

- **Frontend:** React.js, Vite, Tailwind CSS, Vitest, React Testing Library
- **Backend:** Python, FastAPI, MongoDB Atlas, ReportLab
- **GenAI & RAG:** FAISS, Hugging Face (`sentence-transformers/all-MiniLM-L6-v2`), Groq Cloud API
- **Observability:** Langfuse, Prometheus, Grafana
- **Testing:** pytest + FastAPI TestClient, Vitest + React Testing Library
- **Deployment:** Vercel (frontend), Render (backend)

## Project Structure

```text
AI SustainabilityActionPlanner/
├── backend/
│   ├── app/
│   │   ├── api/routes/       # FastAPI route modules
│   │   ├── core/             # Config, security, database, logging
│   │   ├── models/           # MongoDB document helpers / domain models
│   │   ├── schemas/          # Pydantic request/response schemas
│   │   ├── services/         # Business logic (carbon calc, PDF, plans, AI)
│   │   ├── rag/              # Knowledge base documents, FAISS index, retriever
│   │   │   └── documents/
│   │   ├── utils/            # Shared helpers
│   │   └── main.py           # FastAPI entry point
│   ├── tests/                # pytest test suite
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── public/
│   ├── src/
│   │   ├── api/              # Backend API client
│   │   ├── components/       # Reusable UI components
│   │   ├── context/          # React context (Auth, etc.)
│   │   ├── pages/            # Route pages
│   │   ├── test/             # Vitest setup
│   │   ├── App.jsx
│   │   ├── index.css
│   │   └── main.jsx
│   ├── index.html
│   ├── package.json
│   ├── postcss.config.js
│   ├── tailwind.config.js
│   ├── vite.config.js
│   └── .env.example
└── monitoring/
    ├── prometheus/
    └── grafana/
```

## Quick Start

### 1. Backend Setup

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload --port 8000
```

Verify health endpoint: http://localhost:8000/api/health  
Interactive API docs: http://localhost:8000/docs

### 2. Frontend Setup

```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```

Frontend runs at: http://localhost:5173

### 3. Running Tests

```powershell
# Backend
cd backend
.\.venv\Scripts\Activate.ps1
pytest

# Frontend
cd frontend
npm test
```
