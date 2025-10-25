import { isBrowser } from "@/lib/utils";

export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "/api";

export const WS_BASE_URL = (() => {
  if (!isBrowser) {
    return API_BASE_URL;
  }

  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}${API_BASE_URL}`;
})();

export const AUTH_COOKIE_NAME = "ii-chat-auth";
export const AUTH_COOKIE_MAX_AGE_SECONDS = 60 * 60 * 24 * 30;
