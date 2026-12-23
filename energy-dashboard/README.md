# Dashboard

Next.js page of the Energy Direction Agent. How to run it is in the [main README](../README.md).

| Command | What it does |
|---|---|
| `npm run dev` | development server at http://localhost:3000 |
| `npm run lint` | ESLint |
| `npm run typecheck` | TypeScript |
| `npm test` | tests of `lib/` with the test runner of Node |
| `npm run build` | production build |

Some rules that keep the page consistent:

- **Texts** live only in `lib/messages/`. `en.ts` defines the keys, a missing Turkish text is a
  type error. The first visit follows the language of the browser, the switch is saved in a cookie.
- **Colours** are the variables in `app/globals.css`, with a light and a dark value. Orange is
  always deficit and blue is always surplus. A shape or a word says the same, so that nobody
  depends on the colour.
- **Times** are always Istanbul time, whatever the time zone of the reader is. Use `lib/time.ts`.
- **Logic** that can be tested without a browser belongs in `lib/`, not in a component.
- **Charts** are plain SVG. The numbers of each chart are also in a table.
