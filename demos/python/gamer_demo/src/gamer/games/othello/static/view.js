// Draws an Othello board from the server's view. Legal moves and flips are
// worked out by the server; this file only shows what it is given.

const COLUMNS = "abcdefgh";
const SEAT_NAMES = { black: "Black", white: "White" };

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function disc(seat) {
  const node = element("span", `othello-disc othello-disc-${seat}`);
  node.setAttribute("aria-hidden", "true");
  return node;
}

function scores(counts) {
  const bar = element("div", "othello-scores");
  for (const [seat, seatName] of Object.entries(SEAT_NAMES)) {
    const score = element("span", "othello-score");
    score.append(disc(seat), element("span", "", `${seatName}: ${counts[seat]}`));
    bar.append(score);
  }
  return bar;
}

function passMessage(passed, currentSeat) {
  let text = `${SEAT_NAMES[passed]} had no legal move and was passed.`;
  if (currentSeat && currentSeat !== passed) {
    text += ` ${SEAT_NAMES[currentSeat]} plays again.`;
  }
  const message = element("p", "othello-passed", text);
  message.setAttribute("role", "status");
  return message;
}

function cell(view, context, row, col) {
  const seat = view.board[row][col];
  const legal =
    context.canMove && view.legal_moves.some((move) => move.row === row && move.col === col);
  const last = view.last_move?.row === row && view.last_move?.col === col;
  const name = `${COLUMNS[col]}${row + 1}`;

  const button = element("button", "othello-cell");
  button.type = "button";
  button.dataset.cell = name;
  button.disabled = !legal;

  const label = [name, seat ?? (legal ? "legal move" : "empty")];
  if (last) {
    label.push("last move");
    button.classList.add("othello-last");
  }
  button.setAttribute("aria-label", label.join(", "));

  if (seat) button.append(disc(seat));
  if (legal) {
    button.classList.add("othello-legal");
    button.addEventListener("click", () => context.play({ row, col }));
  }
  return button;
}

export function render(container, view, context) {
  // Replacing the board would drop keyboard focus, so note which cell had it.
  const focused = container.contains(document.activeElement)
    ? document.activeElement.dataset.cell
    : undefined;

  const root = element("div", "othello");
  root.append(scores(view.counts));
  if (view.passed) root.append(passMessage(view.passed, context.currentSeat));

  const board = element("div", "othello-board");
  board.setAttribute("role", "group");
  board.setAttribute("aria-label", "Othello board");
  for (let row = 0; row < 8; row++) {
    for (let col = 0; col < 8; col++) {
      board.append(cell(view, context, row, col));
    }
  }
  root.append(board);

  // Everything, listeners included, is rebuilt, so repeated calls never stack up.
  container.replaceChildren(root);

  if (focused) {
    root.querySelector(`[data-cell="${focused}"]:enabled`)?.focus();
  }
}
