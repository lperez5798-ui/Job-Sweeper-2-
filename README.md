# JobMatch MVP

A polished candidate-first job search web app with:
- live search across Greenhouse, Lever, Adzuna, and selected company career sites
- direct listing and apply links
- remote / hybrid / onsite filters
- personalized ranking using a saved user profile
- application tracker with statuses and notes
- green / yellow / red age flags based on posting age
- company-site search targets, with Deloitte preloaded

## Why this version solves the setup problem

This version is meant to be **hosted**, so the end user does not install Python or use Terminal. Once deployed, they only open a URL.

## Deploy on Render

1. Create a GitHub repo and upload this folder.
2. Create a new Web Service on Render from that repo.
3. Render will detect `render.yaml`.
4. Add optional environment variables:
   - `ADZUNA_APP_ID`
   - `ADZUNA_APP_KEY`
5. Deploy.

Your app will then run at a normal public URL.

## Local development

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

## Notes

- Greenhouse and Lever are used because their public job endpoints are stable and structured.
- Adzuna is optional and requires API credentials.
- Company-site discovery first tries structured `JobPosting` data and then falls back to likely job links from the career page.
- Posting-age badges are exact when a source provides a reliable posted date and best-effort otherwise.
