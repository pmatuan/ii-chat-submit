import { makeRequest } from "./client";

import type { HealthResponse } from "@/types/api";

export async function health(): Promise<HealthResponse> {
  return makeRequest<HealthResponse>("/health", {}, { requireAuth: false });
}

export async function ping(): Promise<{ message: string }> {
  return makeRequest<{ message: string }>("/", {}, { requireAuth: false });
}
