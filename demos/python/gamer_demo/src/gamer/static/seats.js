// Remembers seats. A seat is {session_id, game_id, seat, name, token}.
//
// sessionStorage holds the seat this tab plays, so a refresh keeps it.
// localStorage holds the rejoin list, which every window shares. Each seat has its own
// key there, so two windows saving at once cannot overwrite each other.

const TAB_PREFIX = "gamer.tab.";
const REJOIN_PREFIX = "gamer.seat.";

function read(storage, key) {
  try {
    return JSON.parse(storage.getItem(key));
  } catch {
    return null; // not written by this app
  }
}

export function saveSeat(seat) {
  adoptSeat(seat);
  localStorage.setItem(REJOIN_PREFIX + seat.token, JSON.stringify(seat));
}

export function tabSeat(sessionId) {
  return read(sessionStorage, TAB_PREFIX + sessionId);
}

export function rejoinableSeats() {
  return Array.from({ length: localStorage.length }, (_, i) => localStorage.key(i))
    .filter((key) => key?.startsWith(REJOIN_PREFIX))
    .map((key) => read(localStorage, key))
    .filter((seat) => seat !== null);
}

export function adoptSeat(seat) {
  sessionStorage.setItem(TAB_PREFIX + seat.session_id, JSON.stringify(seat));
}

// The tab keeps its own copy, so refreshing a finished game still shows the result.
export function forgetSeat(token) {
  localStorage.removeItem(REJOIN_PREFIX + token);
}
