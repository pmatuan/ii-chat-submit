import { authStorage } from "./auth-storage";
import { makeRequest } from "./client";
import { refreshAccessToken } from "./tokens";

import type { AuthResponse, User } from "@/types/api";

export const auth = {
  getSession() {
    return authStorage.load();
  },
  async login(email: string, password: string): Promise<User> {
    const response = await makeRequest<AuthResponse>(
      "/v1/auth/login",
      {
        method: "POST",
        body: JSON.stringify({ email, password }),
      },
      { requireAuth: false, retryOnAuthError: false }
    );

    authStorage.save({
      accessToken: response.access_token,
      refreshToken: response.refresh_token,
      user: response.user,
    });

    return response.user;
  },
  async signup(email: string, password: string, fullName?: string): Promise<User> {
    const response = await makeRequest<AuthResponse>(
      "/v1/auth/signup",
      {
        method: "POST",
        body: JSON.stringify({ email, password, full_name: fullName }),
      },
      { requireAuth: false, retryOnAuthError: false }
    );

    authStorage.save({
      accessToken: response.access_token,
      refreshToken: response.refresh_token,
      user: response.user,
    });

    return response.user;
  },
  async me(): Promise<User> {
    const user = await makeRequest<User>("/v1/auth/me");
    authStorage.updateUser(user);
    return user;
  },
  async refresh(): Promise<string | null> {
    return refreshAccessToken();
  },
  logout(): void {
    authStorage.clear();
  },
};
