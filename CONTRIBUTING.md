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
```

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
- For a visible change in the dashboard, add a screenshot.
- New code, comments and commits in English. Older comments are in Turkish; they can stay.

## AI-assisted contributions

AI tools are welcome. Two conditions:

1. You have read and understood every line you submit, and you can explain it in review.
2. The pull request says which parts an AI tool wrote or changed, in one line.
