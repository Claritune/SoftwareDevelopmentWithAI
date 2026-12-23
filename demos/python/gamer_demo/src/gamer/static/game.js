// The game page: polls one session and draws it with the game's own view.js.
// It passes `view` and moves through unread and knows no game rules.

import { getState, leaveSession, sendMove } from "./api.js";
import { forgetSeat, tabSeat } from "./seats.js";

const POLL_MS = 750;

const element = (id) => document.getElementById(id);
const statusLine = element("status");
const connectionLine = element("connection");
const errorLine = element("error");
const playerList = element("players");
const board = element("board");
const leaveButton = element("leave");
const directoryLink = element("directory");

const sessionId = new URLSearchParams(location.search).get("session");
const seat = sessionId === null ? null : tabSeat(sessionId);

let shown = null; // the newest state received
let renderView = null; // render() from the game's view.js, once loaded
let viewRequested = false;
let stopped = false; // the session is over or unknown
let movePending = false;

let pollTimer = null;
let polling = false;
let pollAgain = false;

// --- Polling ---

async function poll() {
  clearTimeout(pollTimer);
  polling = true;
  pollAgain = false;
  try {
    const state = await getState(sessionId, seat.token);
    showMessage(connectionLine, "");
    receive(state);
  } catch (error) {
    if (!stopped && !endIfUnknown(error)) {
      showMessage(connectionLine, `Connection lost. Trying again… (${error.message})`);
    }
  } finally {
    polling = false;
  }
  if (!stopped) pollTimer = setTimeout(poll, pollAgain ? 0 : POLL_MS);
}

function pollNow() {
  if (stopped) return;
  // A poll already on its way may carry an old answer, so follow it with another.
  if (polling) pollAgain = true;
  else poll();
}

// --- State ---

// Every state goes through here: polls, moves and leaving. Responses can arrive out of order.
function receive(state) {
  if (shown !== null && state.version < shown.version) return;
  const isNew = shown === null || state.version > shown.version;
  shown = state;
  renderPlayers();
  if (!isNew) return;

  showMessage(errorLine, "");
  if (state.status === "finished" || state.status === "abandoned") stop();
  leaveButton.hidden = stopped;
  setText(statusLine, describeStatus(state));
  if (viewRequested) renderBoard();
  else loadView(state.game_id);
}

function stop() {
  stopped = true;
  clearTimeout(pollTimer);
  forgetSeat(seat.token);
  showMessage(connectionLine, "");
  leaveButton.hidden = true;
  directoryLink.hidden = false;
}

// The server no longer knows this session or this seat, for example after a restart.
function endIfUnknown(error) {
  if (error.code !== "session_not_found" && error.code !== "bad_token") return false;
  if (stopped) return true;
  stop();
  showMessage(errorLine, "");
  setText(statusLine, "This game is no longer on the server.");
  renderBoard();
  return true;
}

// --- Actions ---

async function play(version, move) {
  if (stopped || movePending) return;
  movePending = true;
  showMessage(errorLine, "");
  try {
    receive(await sendMove(sessionId, seat.token, version, move));
  } catch (error) {
    if (stopped || endIfUnknown(error)) return;
    showMessage(errorLine, error.message);
    // The move may have been late, or may have arrived although its response did not.
    if (error.code !== "illegal_move") pollNow();
  } finally {
    movePending = false;
  }
}

async function leave() {
  if (!confirm("Leave this game? This ends it for all players.")) return;
  if (stopped) return;
  leaveButton.disabled = true;
  try {
    receive(await leaveSession(sessionId, seat.token));
  } catch (error) {
    if (stopped || endIfUnknown(error)) return;
    showMessage(errorLine, error.message);
    pollNow();
  } finally {
    leaveButton.disabled = false;
  }
}

// --- Drawing ---

async function loadView(gameId) {
  viewRequested = true;
  const base = `/games/${encodeURIComponent(gameId)}`;
  const link = document.createElement("link");
  link.rel = "stylesheet";
  link.href = `${base}/style.css`;
  document.head.append(link);
  try {
    renderView = (await import(`${base}/view.js`)).render;
  } catch (error) {
    console.error(error);
    board.textContent = "The board could not be loaded. Refresh the page to try again.";
    return;
  }
  renderBoard();
}

function renderBoard() {
  if (renderView === null || shown === null) return;
  const { version, status, players, your_seats: yourSeats, current_seat: currentSeat } = shown;
  try {
    renderView(board, shown.view, {
      status,
      players,
      yourSeats,
      currentSeat,
      canMove: !stopped && status === "active" && yourSeats.includes(currentSeat),
      // Bound to the version drawn, so a late click cannot play on a newer board.
      play: (move) => play(version, move),
    });
  } catch (error) {
    console.error(error);
    showMessage(errorLine, "The board could not be drawn.");
  }
}

function renderPlayers() {
  playerList.replaceChildren(...shown.players.map((player) => {
    const isCurrent = player.seat === shown.current_seat;
    const item = document.createElement("li");
    item.className = isCurrent ? "card player current" : "card player";

    const name = document.createElement("strong");
    name.textContent = player.name;
    const details = document.createElement("span");
    details.className = "muted";
    details.textContent = [
      seatLabel(player.seat),
      shown.your_seats.includes(player.seat) && "you",
      isCurrent && "to move",
      player.away && "away",
    ].filter(Boolean).join(" · ");

    item.append(name, details);
    return item;
  }));
}

function describeStatus(state) {
  const onlySeat = state.your_seats.length === 1 ? state.your_seats[0] : null;
  switch (state.status) {
    case "waiting":
      return "Waiting for another player to join.";
    case "active":
      return state.current_seat === onlySeat
        ? `Your turn (${seatLabel(onlySeat)}).`
        : `${playerLabel(state, state.current_seat)} to move.`;
    case "finished":
      if (state.outcome.winner === null) return "Game over. It is a draw.";
      return state.outcome.winner === onlySeat
        ? "Game over. You won!"
        : `Game over. ${playerLabel(state, state.outcome.winner)} won.`;
    case "abandoned":
      return "This game ended because a player left.";
    default:
      return state.status;
  }
}

function playerLabel(state, seatId) {
  const player = state.players.find((candidate) => candidate.seat === seatId);
  return player ? `${player.name} (${seatLabel(seatId)})` : seatLabel(seatId);
}

function seatLabel(seatId) {
  return seatId.charAt(0).toUpperCase() + seatId.slice(1);
}

function showMessage(line, text) {
  setText(line, text);
  line.hidden = text === "";
}

// Screen readers announce these lines, so leave unchanged text alone.
function setText(line, text) {
  if (line.textContent !== text) line.textContent = text;
}

// --- Start ---

if (seat === null) {
  setText(
    statusLine,
    "This window has no seat in this game. If you were playing, use Rejoin in the game directory.",
  );
  directoryLink.hidden = false;
} else {
  leaveButton.addEventListener("click", leave);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") pollNow();
  });
  poll();
}
