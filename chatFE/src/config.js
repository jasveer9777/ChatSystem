const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";
// derive ws(s):// from the API URL so a deployed https API never falls back to ws://localhost
const WS_BASE_URL =
  import.meta.env.VITE_WS_BASE_URL || API_BASE_URL.replace(/^http/, "ws");

export { API_BASE_URL, WS_BASE_URL };
