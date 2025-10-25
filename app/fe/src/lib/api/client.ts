import { buildHeaders } from "@/lib/utils";
import type { RequestConfig } from "@/types/api";

import { authStorage } from "./auth-storage";
import { API_BASE_URL } from "./constants";
import { refreshAccessToken } from "./tokens";

export class APIError extends Error {
  constructor(message: string, public status?: number) {
    super(message);
    this.name = "APIError";
  }
}

export async function authorizedFetch(
  endpoint: string,
  options: RequestInit = {},
  config: RequestConfig = {}
): Promise<Response> {
  const { requireAuth = true, retryOnAuthError = true } = config;
  const url = `${API_BASE_URL}${endpoint}`;

  let accessToken: string | null = null;

  if (requireAuth) {
    accessToken = authStorage.getAccessToken();
    if (!accessToken) {
      throw new APIError("Not authenticated", 401);
    }
  }

  const isFormDataBody =
    typeof FormData !== "undefined" && options.body instanceof FormData;

  let response = await fetch(url, {
    ...options,
    headers: buildHeaders(
      options.headers,
      accessToken ?? undefined,
      isFormDataBody
    ),
  });

  if (response.status === 401 && requireAuth && retryOnAuthError) {
    const newAccessToken = await refreshAccessToken();
    if (!newAccessToken) {
      throw new APIError("Unauthorized", 401);
    }

    response = await fetch(url, {
      ...options,
      headers: buildHeaders(options.headers, newAccessToken, isFormDataBody),
    });
  }

  return response;
}

export async function makeRequest<T>(
  endpoint: string,
  options: RequestInit = {},
  config: RequestConfig = {}
): Promise<T> {
  const response = await authorizedFetch(endpoint, options, config);

  if (!response.ok) {
    const errorText = await response.text();
    throw new APIError(errorText || "Request failed", response.status);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}
