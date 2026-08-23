# Primary 5 Practice Quiz 🎓

An interactive Science & Math quiz for Primary 5 students. Each round pulls a
fresh set of questions from a public trivia API and scores the player in real
time — all in the browser, with **zero backend**.

## Live location

This app is part of the personal portfolio site. It is served as static files
from the same S3 + CloudFront distribution as the rest of the site, under
`/projects/primary5-quiz/`. It is reachable from the Projects page via the
**Launch Quiz** link.

> **Note:** This folder must stay under `my_personal_site/` — that directory is
> the only thing synced to S3 by the `deploy-site.yaml` pipeline. Moving it to
> the top-level `local-projects/` folder would remove it from the live site.

## How it works

The quiz is a single-page app made of three plain files — no build step, no
framework, no dependencies:

| File | Role |
|------|------|
| `index.html` | Markup for the four screens (start, loading, question, summary) — all present in the DOM, toggled with a `hidden` class. |
| `style.css`  | Styling via CSS custom properties (`:root` variables) with a single centered `.quiz-card` layout. |
| `app.js`     | All game logic in vanilla JavaScript — fetching, rendering, scoring, and flow control. |

### Data source

Questions are fetched at runtime from the **Open Trivia Database (OpenTDB)**:

```
https://opentdb.com/api.php?amount=5&category=19&difficulty=easy&type=multiple
```

- `amount=5` — five questions per round
- `category=19` — Science: Mathematics
- `difficulty=easy` and `type=multiple` — easy, multiple-choice

Because the questions are fetched live, no two runs are the same.

### Client-side logic (`app.js`)

1. **Fetch & normalize** — `loadQuestions()` calls the API and reshapes each
   result into the game's internal format: `{ question, choices, correctIndex }`.
2. **Decode HTML entities** — OpenTDB returns HTML-encoded text (e.g. `&quot;`),
   so `decodeHtml()` converts it to plain text (the UI renders answers via
   `textContent`).
3. **Shuffle answers** — `shuffle()` uses the Fisher–Yates algorithm to combine
   the correct and incorrect answers into a randomized `choices` array, then
   records where the correct answer landed as `correctIndex`.
4. **Render & score** — `renderQuestion()` builds the answer buttons;
   `selectAnswer()` locks in the choice, marks correct/incorrect, and updates
   the live score.
5. **Summary** — after five questions, `showSummary()` shows the final score and
   a message that scales with the result.

### Error handling

If the API request fails or returns no questions, the app stays on the loading
screen, shows the error, and offers a **Retry** button.

## Run locally

There is no build step. Serve the folder over HTTP (a live `fetch` to the API
requires `http://`, not `file://`):

```bash
# from my_personal_site/projects/primary5-quiz/
python3 -m http.server 8000
# then open http://localhost:8000/
```

## Tech

Vanilla JavaScript · Fetch API · Open Trivia DB · HTML / CSS
