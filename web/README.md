# Patch Pilot web UI

Next.js 16 (App Router) + Tailwind CSS v4 + shadcn/ui (new-york style, neutral theme, dark by default).

```bash
npm install
cp .env.example .env.local   # optional: API_URL if the API isn't on :8000
npm run dev                  # http://localhost:3000
```

The browser calls `/api/*`, and `next.config.ts` proxies that to the FastAPI server (`API_URL`, default `http://localhost:8000`). Start the API first from the project root: `uvicorn api:app --port 8000`.

Components live in `src/components/ui` (shadcn) and `src/components` (app). Add more shadcn components with `npx shadcn@latest add <name>`; `components.json` is set up for it.
