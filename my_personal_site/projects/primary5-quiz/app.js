// ---------------------------------------------------------------------------
// Quiz data
// Questions are fetched at runtime from the Open Trivia Database (OpenTDB).
// `questions` starts empty and is filled by loadQuestions(); each entry is
// normalized to the same shape the game logic expects:
//   { question, choices: [...], correctIndex }
// (No `explanation` field — the API doesn't provide one, so the 💡 box is
// simply never shown.)
// ---------------------------------------------------------------------------
const TRIVIA_API =
  "https://opentdb.com/api.php?amount=5&category=19&difficulty=easy&type=multiple";

let questions = [];

// Fisher–Yates shuffle. Returns a new array; does not mutate the input.
function shuffle(array) {
  const result = [...array];
  for (let i = result.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [result[i], result[j]] = [result[j], result[i]];
  }
  return result;
}

// OpenTDB returns HTML-encoded text (e.g. &quot;, &#039;, &amp;). Since the UI
// renders answers via textContent, decode entities to plain text first.
function decodeHtml(text) {
  const el = document.createElement("textarea");
  el.innerHTML = text;
  return el.value;
}

// Fetch questions from OpenTDB and normalize into the game's data structure.
// Combines correct + incorrect answers into one shuffled `choices` array and
// records where the correct answer landed as `correctIndex`.
async function loadQuestions() {
  const response = await fetch(TRIVIA_API);
  if (!response.ok) {
    throw new Error(`Request failed with status ${response.status}.`);
  }

  const data = await response.json();
  // OpenTDB signals success with response_code 0.
  if (data.response_code !== 0 || !data.results || !data.results.length) {
    throw new Error("The trivia service returned no questions.");
  }

  return data.results.map((item) => {
    const correct = decodeHtml(item.correct_answer);
    const choices = shuffle([
      correct,
      ...item.incorrect_answers.map(decodeHtml),
    ]);
    return {
      question: decodeHtml(item.question),
      choices,
      correctIndex: choices.indexOf(correct),
    };
  });
}

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------
let currentIndex = 0;
let score = 0;

// ---------------------------------------------------------------------------
// Element references
// ---------------------------------------------------------------------------
const startScreen = document.getElementById("start-screen");
const questionScreen = document.getElementById("question-screen");
const summaryScreen = document.getElementById("summary-screen");
const loadingScreen = document.getElementById("loading-screen");

const startBtn = document.getElementById("start-btn");
const nextBtn = document.getElementById("next-btn");
const restartBtn = document.getElementById("restart-btn");
const loadingRetryBtn = document.getElementById("loading-retry-btn");

const loadingText = document.getElementById("loading-text");

const progressEl = document.getElementById("progress");
const scoreEl = document.getElementById("score");
const questionTextEl = document.getElementById("question-text");
const answersEl = document.getElementById("answers");
const feedbackEl = document.getElementById("feedback");
const explanationEl = document.getElementById("explanation");

const finalScoreEl = document.getElementById("final-score");
const finalMessageEl = document.getElementById("final-message");

// ---------------------------------------------------------------------------
// Screen helpers
// ---------------------------------------------------------------------------
function showScreen(screen) {
  [startScreen, questionScreen, summaryScreen, loadingScreen].forEach((s) =>
    s.classList.add("hidden")
  );
  screen.classList.remove("hidden");
}

// ---------------------------------------------------------------------------
// Quiz flow
// ---------------------------------------------------------------------------
async function startQuiz() {
  currentIndex = 0;
  score = 0;

  // Show the loading state and fetch a fresh set of questions.
  showScreen(loadingScreen);
  loadingText.textContent = "⏳ Loading questions...";
  loadingRetryBtn.classList.add("hidden");

  try {
    questions = await loadQuestions();
    showScreen(questionScreen);
    renderQuestion();
  } catch (err) {
    // Stay on the loading screen, show the error, and offer a retry.
    loadingText.textContent = `⚠️ Couldn't load questions. ${err.message}`;
    loadingRetryBtn.classList.remove("hidden");
  }
}

function renderQuestion() {
  const q = questions[currentIndex];

  progressEl.textContent = `Question ${currentIndex + 1} of ${questions.length}`;
  scoreEl.textContent = `Score: ${score}`;
  questionTextEl.textContent = q.question;

  // Reset feedback / explanation / next button
  feedbackEl.textContent = "";
  feedbackEl.className = "feedback";
  explanationEl.textContent = "";
  explanationEl.classList.add("hidden");
  nextBtn.classList.add("hidden");

  // Build answer buttons
  answersEl.innerHTML = "";
  q.choices.forEach((choice, i) => {
    const li = document.createElement("li");
    const btn = document.createElement("button");
    btn.className = "answer-btn";
    btn.textContent = choice;
    btn.addEventListener("click", () => selectAnswer(i));
    li.appendChild(btn);
    answersEl.appendChild(li);
  });
}

function selectAnswer(selectedIndex) {
  const q = questions[currentIndex];
  const answerButtons = answersEl.querySelectorAll(".answer-btn");
  const isCorrect = selectedIndex === q.correctIndex;

  // Disable all buttons and mark correct/incorrect.
  answerButtons.forEach((btn, i) => {
    btn.disabled = true;
    if (i === q.correctIndex) {
      btn.classList.add("correct");
    } else if (i === selectedIndex) {
      btn.classList.add("incorrect");
    }
  });

  if (isCorrect) {
    score++;
    scoreEl.textContent = `Score: ${score}`;
    feedbackEl.textContent = "✅ Correct!";
    feedbackEl.className = "feedback correct";
  } else {
    feedbackEl.textContent = `❌ Oops! The answer is "${q.choices[q.correctIndex]}".`;
    feedbackEl.className = "feedback incorrect";
  }

  // Show the explanation, if the question has one.
  if (q.explanation) {
    explanationEl.textContent = `💡 ${q.explanation}`;
    explanationEl.classList.remove("hidden");
  }

  // Show appropriate next-step button label.
  nextBtn.textContent =
    currentIndex === questions.length - 1 ? "See Results" : "Next";
  nextBtn.classList.remove("hidden");
}

function nextQuestion() {
  currentIndex++;
  if (currentIndex < questions.length) {
    renderQuestion();
  } else {
    showSummary();
  }
}

function showSummary() {
  showScreen(summaryScreen);
  finalScoreEl.textContent = `You scored ${score} / ${questions.length}`;

  const ratio = score / questions.length;
  let message;
  if (ratio === 1) {
    message = "Perfect score — amazing work! 🌟";
  } else if (ratio >= 0.5) {
    message = "Great effort! Keep practicing to do even better.";
  } else {
    message = "Good try! Review the topics and give it another go.";
  }
  finalMessageEl.textContent = message;
}

// ---------------------------------------------------------------------------
// Wire up events
// ---------------------------------------------------------------------------
startBtn.addEventListener("click", startQuiz);
nextBtn.addEventListener("click", nextQuestion);
restartBtn.addEventListener("click", startQuiz);
loadingRetryBtn.addEventListener("click", startQuiz);
