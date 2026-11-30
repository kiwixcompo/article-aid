# Deploying ArticleAid on Cloudflare Pages (with GitHub Auto-Deploy)

ArticleAid consists of:
1. **Frontend (`frontend/`)**: React 19 + Vite SPA — hosted directly on **Cloudflare Pages** (free, auto-deploys on every `git push`).
2. **Backend (`backend/`)**: Python FastAPI + SQLite — hosted either on a Python host (Render, Railway, Fly.io) OR exposed securely from your PC via **Cloudflare Tunnel** (`cloudflared`).

---

## Step 1: Push Your Code to GitHub (`kiwixcompo/article-aid`)
1. Double-click **`push_to_github.bat`** in the project root (`c:\wamp64\www\Article_Aid\push_to_github.bat`).
   - It is pre-configured for `https://github.com/kiwixcompo/article-aid.git`.
   - On first run, it initializes Git (if needed), sets `origin` to `https://github.com/kiwixcompo/article-aid.git`, stages all files (ignoring `.env`, `node_modules/`, and `*.db` via `.gitignore`), commits, and pushes to `main`.
   - Every time you run `push_to_github.bat` in the future, it pushes your latest changes and triggers an automatic Cloudflare Pages rebuild.

---

## Step 2: Connect GitHub to Cloudflare Pages (Frontend)
1. Log in to the **Cloudflare Dashboard** → **Workers & Pages** → **Create** → **Pages** → **Connect to Git**.
2. Authorize GitHub and select **`kiwixcompo/article-aid`**.
3. Enter the **exact Build Settings**:
   - **Project name:** `article-aid` (or your preferred name)
   - **Production branch:** `main`
   - **Framework preset:** `Vite` (or `None`)
   - **Root directory (under Build configuration → Path):** `frontend` *(Important: without this, Cloudflare looks for `package.json` at the repo root and fails with `ENOENT`)*
   - **Build command:** `npm run build`
   - **Build output directory:** `dist`
   *(Alternative if you leave Root directory blank: set Build command to `cd frontend && npm install && npm run build` and Build output directory to `frontend/dist`.)*
4. Expand **Environment variables (advanced)** and add:
   - `NODE_VERSION` = `20`
   - `VITE_API_URL` = `https://your-backend-url.com/api` *(see Step 3 below for your backend URL)*
5. Click **Save and Deploy**.
   - Cloudflare will build `frontend/` and deploy it to your `*.workers.dev` or `*.pages.dev` URL (with SPA routing handled automatically).

---

## Step 3: Connect the FastAPI Backend
Cloudflare Pages serves static/JS frontends, so your Python FastAPI backend (`backend/`) needs a public HTTPS URL for `VITE_API_URL`:

### Option A — Free Cloud Hosting (Recommended for 24/7 access, e.g. Render)
1. Create a **Web Service** on [Render](https://render.com) (or Railway) connected to the same GitHub repo.
2. Set:
   - **Root Directory:** `backend`
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn main:app --host 0.0.0.0 --port $PORT`
3. Add your LLM API keys (`GROQ_API_KEY`, `GEMINI_API_KEY`, etc.) in Render's **Environment** tab.
4. Copy the Render URL (e.g., `https://articleaid-api.onrender.com`) and set `VITE_API_URL` in **Cloudflare Pages → Settings → Environment variables** to:
   `https://articleaid-api.onrender.com/api`
5. Trigger a redeploy in Cloudflare Pages (or run `push_to_github.bat`).

### Option B — Free Cloudflare Tunnel (Run Backend on Your Own PC)
If you want to keep your SQLite database (`articleaid.db`) and Ollama/local tools on your Windows PC:
1. Run `start_backend.bat` locally (runs on `http://localhost:8000`).
2. Install `cloudflared` (`winget install Cloudflare.cloudflared`) and run:
   ```bat
   cloudflared tunnel --url http://localhost:8000
   ```
3. Copy the `https://*.trycloudflare.com` URL it prints (or configure a named tunnel) and set `VITE_API_URL` in Cloudflare Pages to `https://<your-tunnel-domain>/api`.
