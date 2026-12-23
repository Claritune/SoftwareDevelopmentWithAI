export function render(container, view, context) {
  container.textContent = `Remaining: ${view.remaining}`;
}
