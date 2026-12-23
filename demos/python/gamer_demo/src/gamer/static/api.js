// HTTP calls to the game server. Every function returns parsed JSON or throws ApiError.

// A request that never finishes would otherwise stop the poll that waits for it.
const TIMEOUT_MS = 10_000;

export class ApiError extends Error {
  // Status 0 means that no response arrived.
  constructor(status, code, message, options) {
    super(message, options);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

async function request(method, path, { token, body } = {}) {
  const headers = {};
  if (token !== undefined) headers["X-Player-Token"] = token;
  if (body !== undefined) headers["Content-Type"] = "application/json";

  let response;
  let text;
  try {
    response = await fetch(path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store",
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    text = await response.text();
  } catch (cause) {
    throw new ApiError(0, "network_error", "The server could not be reached.", { cause });
  }

  let data;
  try {
    data = JSON.parse(text);
  } catch (cause) {
    throw new ApiError(
      response.status, "bad_response", "The server sent an unexpected response.", { cause },
    );
  }

  if (!response.ok) {
    throw new ApiError(
      response.status,
      data?.error?.code ?? "bad_response",
      data?.error?.message ?? "The server sent an unexpected response.",
    );
  }
  return data;
}

const gamePath = (gameId) => `/api/games/${encodeURIComponent(gameId)}/sessions`;
const sessionPath = (sessionId) => `/api/sessions/${encodeURIComponent(sessionId)}`;

export function listGames() {
  return request("GET", "/api/games");
}

export function listWaiting(gameId) {
  return request("GET", gamePath(gameId));
}

export function createSession(gameId, name, mode) {
  return request("POST", gamePath(gameId), { body: { name, mode } });
}

export function joinSession(sessionId, name) {
  return request("POST", `${sessionPath(sessionId)}/join`, { body: { name } });
}

export function getState(sessionId, token) {
  return request("GET", sessionPath(sessionId), { token });
}

export function sendMove(sessionId, token, version, move) {
  return request("POST", `${sessionPath(sessionId)}/moves`, { token, body: { version, move } });
}

export function leaveSession(sessionId, token) {
  return request("POST", `${sessionPath(sessionId)}/leave`, { token });
}
