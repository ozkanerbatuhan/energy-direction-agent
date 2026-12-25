# Energy Direction Agent

Will the Turkish power grid be short or long of energy in the next hours? This project forecasts
the direction of the grid, **deficit** (*açık*) or **surplus** (*fazla*), for every hour of the day
and then shows how right it was. The data comes from the
[EPİAŞ Transparency Platform](https://seffaflik.epias.com.tr/), the public data source of the
Turkish electricity market.

**Live: [energy-direction-agent.vercel.app](https://energy-direction-agent.vercel.app)** (Turkish
and English). The free server sleeps when nobody visits, so the first load can take half a minute.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/dashboard-dark.png">
  <img src="docs/dashboard-light.png" alt="The dashboard: the direction of the running hour, the next six hours, and a chart with forecast and actual values of the day">
</picture>

## What the dashboard shows

- **Forecast:** the running hour in one sentence, the next six hours, and a chart and table of the
  whole day. The forecast stays visible next to the published value, so a wrong hour looks wrong.
  Pick any past day to see its score.
- **Market data:** load plan and consumption, production plan and generation, day-ahead and
  balancing prices, balancing instructions.
- **Power cuts:** planned and unplanned cuts with place, time, reason, subscribers and load. You can
  filter them and turn on a notification for large cuts.

## How the forecast works

The target is the **net balancing instruction** of an hour in MWh, YAL minus YAT:

- above zero, TEİAŞ told power plants to produce more: the grid was in deficit
- below zero, it told them to produce less: the grid was in surplus

EPİAŞ publishes this about 6 hours late. A logistic regression (`app/model.py`, weights in
`app/model.json`) gives the probability of a deficit for each hour. It uses only what is known at
the time of the forecast: the day-ahead price and its shape within the day, the parts of the
production plan (gas, wind, solar, hydro and so on), the load plan, the last published balancing
instructions, the difference of the two prices, and how far the real values are from the plans.
The size of a bar is `(2p - 1)` times the mean absolute instruction of that hour over the last
7 days.

### How often is it right?

Walk-forward test: train on all months before, test on the next one. May to 23 December 2026,
48,956 combinations of hour and horizon, horizons of 1 to 24 hours.

| Forecast | Direction right |
|---|---|
| Mean of the same hour over the last 7 days | 60.0% |
| **This model** | **65.1%** |

The model knows when it is unsure:

| Probability of the forecast direction | Share of the hours | Direction right |
|---|---|---|
| 50 to 55% | 16% | 52.7% |
| 55 to 60% | 16% | 57.3% |
| 60 to 70% | 32% | 64.3% |
| 70 to 100% | 36% | 74.6% |

Single days differ a lot: between 10 October and 22 December the median day had 62% of its hours
right, the worst day 33%.

Train it again with `python scripts/train_model.py --cache hist.json`. This needs numpy and
scikit-learn; the backend itself only reads the weights.

### Two things that look right but are not

- Real-time generation contains only the metered solar plants, the production plan contains all of
  them. The difference of the two shows a deficit of about 13 GW every midday that does not exist.
- A power cut lowers consumption, so it is not a part of the deficit. Cuts are shown for
  information only.

## Architecture

```
EPİAŞ API  ->  FastAPI backend (Render)  ->  Next.js dashboard (Vercel)
               fetches every 15 minutes,     asks for the forecast
               caches, calculates            every 5 minutes
```

```
app/                 backend
  main.py            API routes
  scheduler.py       regular login and data fetch
  auth.py            EPİAŞ login ticket
  fetcher.py         EPİAŞ API client
  history.py         past days: cache, fetch limits
  storage.py         JSON files
  engine.py          forecast of a day
  model.py           logistic regression, weights in model.json
scripts/             training of the model
tests/               backend tests
energy-dashboard/    dashboard
  app/               page, layout, colours
  components/        views and charts
  lib/               data, time and number logic with its tests
  lib/messages/      all texts, one file per language
```

| Route | Answer |
|---|---|
| `GET /api/v1/prediction?date=2026-12-20` | forecast and published value of each hour |
| `GET /api/v1/raw-data/{dataset}?date=2026-12-20` | one data set as EPİAŞ sends it |
| `GET /docs` | interactive API documentation |

Without `date` both answer for today, from the data of the last scheduled fetch. A past day is
fetched on request and then cached. One day costs 11 requests to EPİAŞ, so callers cannot force a
fetch: a day that is not complete yet is fetched at most every 5 minutes, and all callers together
can load 30 uncached days per hour. After that the answer is 503 with a `Retry-After` header.

## Run it yourself

Dashboard only, with the hosted backend (Node 24):

```bash
cd energy-dashboard
npm install
npm run dev
```

It runs at http://localhost:3000. To use your own backend, put its address in
`energy-dashboard/.env.local`:

```
NEXT_PUBLIC_API_URL=http://localhost:8000
```

Backend (Python 3.12), with a free account of the EPİAŞ Transparency Platform:

```bash
pip install -r requirements.txt
cp .env.example .env        # then fill in EPIAS_USERNAME and EPIAS_PASSWORD
uvicorn app.main:app --reload --port 8000
```

Tests need no account and no network:

```bash
pip install pytest && python -m pytest -q
cd energy-dashboard && npm run lint && npm run typecheck && npm test
```

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Open tasks are in the
[issues](https://github.com/ozkanerbatuhan/energy-direction-agent/issues).

## License

MIT, see [LICENSE](LICENSE). The forecast is not trading advice.
