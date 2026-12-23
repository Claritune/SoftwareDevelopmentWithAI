// Lobby page: create a session, or join a waiting one, for a single game.
// Names are inserted with textContent only.
import { ApiError, createSession, joinSession, listGames, listWaiting } from "./api.js";
import { saveSeat } from "./seats.js";

const POLL_MS = 2000;
const NAME_MIN = 1;
const NAME_MAX = 24;

const params = new URLSearchParams(window.location.search);
const gameId = params.get("game");

const titleEl = document.getElementById("title");
const errorEl = document.getElementById("error");
const listErrorEl = document.getElementById("list-error");
const form = document.getElementById("create-form");
const nameInput = document.getElementById("name");
const createButton = document.getElementById("create");
const waitingList = document.getElementById("waiting");
const waitingEmpty = document.getElementById("waiting-empty");

let busy = false;
let controlsEnabled = true;
let lastWaitingJson = null;

// Attached unconditionally so Enter never falls back to a native form submit.
form.addEventListener("submit", createGame);

function describeError(err) {
  if (err instanceof ApiError) {
    return err.message;
  }
  return "Could not reach the server. Try again.";
}

function showError(message) {
  errorEl.textContent = message;
  errorEl.hidden = false;
}

function clearError() {
  errorEl.textContent = "";
  errorEl.hidden = true;
}

function showListError(err) {
  listErrorEl.textContent = describeError(err);
  listErrorEl.hidden = false;
}

// Returns the trimmed name, or null after showing an error.
function readName() {
  const name = nameInput.value.trim();
  // Count code points, as the server does.
  const length = Array.from(name).length;
  if (length < NAME_MIN || length > NAME_MAX) {
    showError(`Enter a name of ${NAME_MIN} to ${NAME_MAX} characters.`);
    return null;
  }
  return name;
}

function setBusy(value) {
  busy = value;
  applyEnabled();
}

function setControlsEnabled(value) {
  controlsEnabled = value;
  applyEnabled();
}

function applyEnabled() {
  const on = controlsEnabled && !busy;
  createButton.disabled = !on;
  nameInput.disabled = !controlsEnabled;
  for (const button of waitingList.querySelectorAll("button")) {
    button.disabled = !on;
  }
}

function openGame(sessionId) {
  window.location.assign(`game.html?session=${encodeURIComponent(sessionId)}`);
}

async function createGame(event) {
  event.preventDefault();
  if (busy || !gameId) {
    return;
  }
  const name = readName();
  if (name === null) {
    return;
  }
  const mode = document.querySelector('input[name="mode"]:checked').value;
  clearError();
  setBusy(true);
  try {
    const grant = await createSession(gameId, name, mode);
    saveSeat({
      session_id: grant.session_id,
      game_id: gameId,
      seat: grant.seat,
      name,
      token: grant.token,
    });
    // Stay busy while the page navigates, so a second click cannot create another session.
    openGame(grant.session_id);
  } catch (err) {
    showError(describeError(err));
    setBusy(false);
  }
}

async function joinGame(session) {
  if (busy || !gameId) {
    return;
  }
  const name = readName();
  if (name === null) {
    return;
  }
  clearError();
  setBusy(true);
  try {
    const grant = await joinSession(session.session_id, name);
    saveSeat({
      session_id: grant.session_id,
      game_id: gameId,
      seat: grant.seat,
      name,
      token: grant.token,
    });
    openGame(grant.session_id);
  } catch (err) {
    showError(describeError(err));
    setBusy(false);
    // The list may be out of date, for example if the session is now full.
    await refreshWaiting();
  }
}

function renderWaiting(sessions) {
  // Rebuild only when the data changed, so a click is not lost to a redraw.
  const json = JSON.stringify(sessions);
  if (json === lastWaitingJson) {
    return;
  }
  lastWaitingJson = json;
  waitingList.replaceChildren();
  waitingEmpty.hidden = sessions.length > 0;
  for (const session of sessions) {
    const item = document.createElement("li");

    const creator = document.createElement("span");
    creator.textContent = session.creator;
    item.append(creator);

    if (session.away) {
      const away = document.createElement("span");
      away.className = "muted";
      away.textContent = " (away)";
      item.append(away);
    }

    const join = document.createElement("button");
    join.type = "button";
    join.className = "button";
    join.textContent = "Join";
    join.addEventListener("click", () => joinGame(session));
    item.append(join);

    waitingList.append(item);
  }
  applyEnabled();
}

async function refreshWaiting() {
  try {
    const sessions = await listWaiting(gameId);
    listErrorEl.hidden = true;
    renderWaiting(sessions);
  } catch (err) {
    showListError(err);
  }
}

// Each request starts 2 seconds after the previous one finishes, so responses never overlap.
async function pollWaiting() {
  await refreshWaiting();
  setTimeout(pollWaiting, POLL_MS);
}

async function start() {
  if (!gameId) {
    showError("No game was chosen. Go back to the game list.");
    setControlsEnabled(false);
    return;
  }
  try {
    const games = await listGames();
    const game = games.find((item) => item.id === gameId);
    if (!game) {
      titleEl.textContent = "Unknown game";
      showError(`There is no game called "${gameId}".`);
      setControlsEnabled(false);
      return;
    }
    titleEl.textContent = game.name;
  } catch (err) {
    showError(describeError(err));
  }
  pollWaiting();
}

start();
