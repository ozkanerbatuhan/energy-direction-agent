# Contributing

Thanks for taking a look. The backend is Python (FastAPI) in `app/`, the dashboard is Next.js in
`energy-dashboard/`.

## Getting set up

```bash
git clone https://github.com/ozkanerbatuhan/energy-direction-agent
cd energy-direction-agent
pip install -r requirements.txt pytest
python -m pytest -q
```

The tests need no EPİAŞ account and no network. To run the backend with real data you need a free
account on the EPİAŞ Transparency Platform; put it in `.env` (see `.env.example`) and never commit
that file.

Dashboard:

```bash
cd energy-dashboard
npm install
npm run dev
npm run lint && npm run typecheck && npm test
```

It talks to the hosted backend, so you need no EPİAŞ account for the dashboard. Set
`NEXT_PUBLIC_API_URL` in `energy-dashboard/.env.local` to use your own. The rules for texts, colours
and times are in [energy-dashboard/README.md](energy-dashboard/README.md).

## Picking something

- Issues labelled `good first issue` are small and say which file to open.
- `help wanted` issues are larger. If one says "write your plan here", please do that first, so
  nobody builds the wrong thing.
- Write a short comment on the issue before you start, so two people do not do the same work.
- One topic per pull request.

## House rules

- **No real network in tests.** Replace the HTTP call or the storage functions, and do not sleep.
- **A change to the forecast needs a number.** Say what the hit rate was before and after, how it
  was measured, and on which dates. Use only data that was known at the time of the forecast.
- **No secrets in the log.** No user name, password or login ticket, not even a part of it.
- For a visible change in the dashboard, add a screenshot in light and dark, and one at phone width.
- Code, comments and commits are in English. Texts of the dashboard exist in Turkish and English.

## AI-assisted contributions

AI tools are welcome. Two conditions:

1. You have read and understood every line you submit, and you can explain it in review.
2. The pull request says which parts an AI tool wrote or changed, in one line.
