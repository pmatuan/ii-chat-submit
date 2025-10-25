import { isBrowser } from "@/lib/utils";
import type { TokenPair } from "@/types/api";

import { authStorage } from "./auth-storage";
import { API_BASE_URL } from "./constants";

let refreshPromise: Promise<string | null> | null = null;

export async function refreshAccessToken(): Promise<string | null> {
  if (!isBrowser) return null;
  if (refreshPromise) {
    return refreshPromise;
  }

  const refreshToken = authStorage.getRefreshToken();
  if (!refreshToken) {
    authStorage.clear();
    return null;
  }

  refreshPromise = (async () => {
    try {
      const response = await fetch(`${API_BASE_URL}/v1/auth/refresh`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ refresh_token: refreshToken }),
      });

      if (!response.ok) {
        authStorage.clear();
        return null;
      }

      const data = (await response.json()) as TokenPair;

      if (!data.access_token || !data.refresh_token) {
        authStorage.clear();
        return null;
      }

      authStorage.updateTokens(data.access_token, data.refresh_token);
      return data.access_token;
    } catch {
      authStorage.clear();
      return null;
    } finally {
      refreshPromise = null;
    }
  })();

  return refreshPromise;
}
