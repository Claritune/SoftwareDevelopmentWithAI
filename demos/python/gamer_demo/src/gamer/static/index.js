// Directory page: lists games and the seats this browser can rejoin.
// This page never redirects by itself (design D19).
import { ApiError, listGames } from "./api.js";
import { adoptSeat, rejoinableSeats } from "./seats.js";

const gamesList = document.getElementById("games");
const gamesError = document.getElementById("games-error");
const rejoinList = document.getElementById("rejoin");
const rejoinEmpty = document.getElementById("rejoin-empty");

function describeError(err) {
  if (err instanceof ApiError) {
    return err.message;
  }
  return "Could not reach the server. Try again.";
}

async function loadGames() {
  try {
    const games = await listGames();
    gamesList.replaceChildren();
    for (const game of games) {
      const item = document.createElement("li");
      const link = document.createElement("a");
      link.className = "button";
      link.href = `lobby.html?game=${encodeURIComponent(game.id)}`;
      link.textContent = game.name;
      item.append(link);
      gamesList.append(item);
    }
    gamesError.hidden = true;
  } catch (err) {
    gamesError.textContent = describeError(err);
    gamesError.hidden = false;
  }
}

function renderRejoin() {
  const seats = rejoinableSeats();
  rejoinList.replaceChildren();
  rejoinEmpty.hidden = seats.length > 0;
  for (const seat of seats) {
    const item = document.createElement("li");
    const link = document.createElement("a");
    link.className = "button";
    link.href = `game.html?session=${encodeURIComponent(seat.session_id)}`;
    // Names come from the server and are inserted as text only.
    link.textContent = `Rejoin ${seat.name} (${seat.game_id}, ${seat.seat})`;
    link.addEventListener("click", (event) => {
      event.preventDefault();
      adoptSeat(seat);
      window.location.assign(link.href);
    });
    item.append(link);
    rejoinList.append(item);
  }
}

loadGames();
renderRejoin();
