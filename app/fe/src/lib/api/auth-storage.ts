import {
  deleteCookie,
  getCookie,
  isBrowser,
  setCookie,
} from "@/lib/utils";
import type { StoredAuth, User } from "@/types/api";

import {
  AUTH_COOKIE_MAX_AGE_SECONDS,
  AUTH_COOKIE_NAME,
} from "./constants";

export const authStorage = {
  load(): StoredAuth | null {
    if (!isBrowser) return null;
    const raw = getCookie(AUTH_COOKIE_NAME);
    if (!raw) return null;

    try {
      return JSON.parse(raw) as StoredAuth;
    } catch {
      deleteCookie(AUTH_COOKIE_NAME);
      return null;
    }
  },
  save(data: StoredAuth) {
    if (!isBrowser) return;
    setCookie(
      AUTH_COOKIE_NAME,
      JSON.stringify(data),
      AUTH_COOKIE_MAX_AGE_SECONDS
    );
  },
  clear() {
    if (!isBrowser) return;
    deleteCookie(AUTH_COOKIE_NAME);
  },
  updateTokens(accessToken: string, refreshToken: string) {
    const existing = authStorage.load();
    if (!existing) return;

    authStorage.save({
      ...existing,
      accessToken,
      refreshToken,
    });
  },
  updateUser(user: User) {
    const existing = authStorage.load();
    if (!existing) return;

    authStorage.save({
      ...existing,
      user,
    });
  },
  getAccessToken(): string | null {
    return authStorage.load()?.accessToken ?? null;
  },
  getRefreshToken(): string | null {
    return authStorage.load()?.refreshToken ?? null;
  },
};
