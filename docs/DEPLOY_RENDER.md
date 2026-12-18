# Deploying to Render (free tier)

`render.yaml` at the repo root defines two services. You still have to connect them
by hand once — Render has no API key in this environment, so these steps are manual.

1. Push this repo to GitHub (already done if you're reading this from the deployed
   state) and sign in to [render.com](https://render.com) with that GitHub account.
2. **New -> Blueprint**, pick this repo. Render reads `render.yaml` and proposes two
   services: `insightiq-backend` (Docker web service) and `insightiq-frontend`
   (static site). Approve and deploy.
3. Once `insightiq-backend` has deployed, open its dashboard page and copy its actual
   URL — Render appends a random suffix if `insightiq-backend` was already taken by
   someone else. If it doesn't match `https://insightiq-backend.onrender.com`, edit
   the `destination` in `render.yaml`'s frontend `routes` to match, commit, and push
   (Render redeploys on push automatically).
4. If you want the optional AI provider: on the backend service's **Environment**
   tab, add `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`. Never commit real values to
   `render.yaml` or anywhere in the repo.

## What you get on the free plan — read before a live demo

- **The backend sleeps.** A free Web Service spins down after ~15 minutes idle and
  takes 30-60s to wake on the next request. Open the app a few minutes before
  presenting it, or the first click will look like it's hanging.
- **Nothing persists across a redeploy or a restart.** Render's free plan has no
  persistent disk, so every dataset, saved metric, pinned chart and prediction is
  wiped the moment the service restarts (idle sleep does *not* restart it — only a
  redeploy or a crash does, but don't rely on data surviving either). Upload your
  demo dataset fresh each session, or upgrade the backend to a paid instance type
  and uncomment the `disk:` block in `render.yaml`.
- **Retrieval (the optional local embedding model) is off**, because `models/` is
  gitignored and never deployed. This is the same "works without it" degraded mode
  the app already supports locally with no model present — not a new limitation.
- **The query-worker memory limit is lowered** (128 MB, via `INSIGHTIQ_WORKER_MEM_LIMIT`)
  to fit comfortably inside a free instance's RAM. A very wide/complex query is more
  likely to hit the "ask a narrower question" cap than on the 2 GB/512 MB reference
  deployment; this does not change correctness, only when that cap is hit.
- Predictions/forecasts still run in their own subprocess with the same 500,000-row
  cap as local/Docker-Compose use — a free instance's shared CPU will just make a
  near-the-cap run slower, not fail outright (the trim above was about idle memory,
  not raising this cap).
