// API configuration and service functions for connecting to FastAPI backend

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "/api";

const WS_BASE_URL = (() => {
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}${API_BASE_URL}`;
})();

const AUTH_STORAGE_KEY = "ii-chat-auth";
const isBrowser = typeof window !== "undefined";

interface ChatRequest {
  task: string;
  session_id?: string;
}

interface ExecutionStep {
  step_number: number;
  title: string;
  description: string;
  tool_name?: string;
  tool_args?: Record<string, unknown>;
  duration?: number;
  input_tokens?: number;
  output_tokens?: number;
  timestamp?: number;
}

interface ChatResponse {
  result: string;
  success: boolean;
  error?: string;
  chat_session_id?: string;
  execution_steps?: ExecutionStep[];
}

interface ChatAttachment {
  id: string;
  type: "image";
  object_key: string;
  url?: string | null;
  file_name?: string | null;
  content_type?: string | null;
  size?: number | null;
}

interface ChatHistoryMessage {
  id: string;
  sender: "user" | "assistant";
  content: string;
  timestamp: string;
  attachments?: ChatAttachment[];
}

interface ChatHistorySession {
  id: string;
  user_id: string;
  created_at: string;
  updated_at: string;
  messages: ChatHistoryMessage[];
}

interface StreamEvent {
  type:
    | "step"
    | "result"
    | "error"
    | "done"
    | "auth_success"
    | "auth_error"
    | "cancelled";
  data?: unknown;
}

interface HealthResponse {
  status: string;
  service: string;
  agent_name: string;
  agent_max_steps: number;
}

interface TokenPair {
  access_token: string;
  refresh_token: string;
  token_type?: string;
}

interface User {
  id: string;
  email: string;
  full_name?: string | null;
  created_at: string;
}

interface AuthResponse extends TokenPair {
  user: User;
}

interface StoredAuth {
  accessToken: string;
  refreshToken: string;
  user: User;
}

class APIError extends Error {
  constructor(message: string, public status?: number) {
    super(message);
    this.name = "APIError";
  }
}

type RequestConfig = {
  requireAuth?: boolean;
  retryOnAuthError?: boolean;
};

const authStorage = {
  load(): StoredAuth | null {
    if (!isBrowser) return null;
    const raw = window.localStorage.getItem(AUTH_STORAGE_KEY);
    if (!raw) return null;
    try {
      return JSON.parse(raw) as StoredAuth;
    } catch {
      window.localStorage.removeItem(AUTH_STORAGE_KEY);
      return null;
    }
  },
  save(data: StoredAuth) {
    if (!isBrowser) return;
    window.localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify(data));
  },
  clear() {
    if (!isBrowser) return;
    window.localStorage.removeItem(AUTH_STORAGE_KEY);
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

let refreshPromise: Promise<string | null> | null = null;

async function refreshAccessToken(): Promise<string | null> {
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

function buildHeaders(
  baseHeaders: HeadersInit | undefined,
  accessToken?: string,
  skipDefaultContentType = false
): Record<string, string> {
  const headers: Record<string, string> = {};

  if (!skipDefaultContentType) {
    headers["Content-Type"] = "application/json";
  }

  if (baseHeaders) {
    const resolvedHeaders = new Headers(baseHeaders);
    resolvedHeaders.forEach((value, key) => {
      headers[key] = value;
    });
  }

  if (accessToken) {
    headers.Authorization = `Bearer ${accessToken}`;
  }

  return headers;
}

async function authorizedFetch(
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

async function makeRequest<T>(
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

// Streaming chat function using SSE
function buildChatFormData(
  task: string,
  sessionId?: string,
  attachment?: File | null
): FormData {
  const formData = new FormData();
  formData.append("task", task);
  if (sessionId) {
    formData.append("session_id", sessionId);
  }
  if (attachment) {
    formData.append("image", attachment);
  }
  return formData;
}

async function* streamChat(
  task: string,
  sessionId?: string,
  attachment?: File | null
): AsyncGenerator<StreamEvent, void, unknown> {
  const formData = buildChatFormData(task, sessionId, attachment ?? undefined);
  const response = await authorizedFetch(
    "/v1/chat/stream",
    {
      method: "POST",
      headers: {
        Accept: "text/event-stream",
      },
      body: formData,
    },
    { requireAuth: true }
  );

  if (!response.ok) {
    throw new APIError("Failed to start stream", response.status);
  }

  const reader = response.body?.getReader();
  if (!reader) {
    throw new APIError("Failed to get response reader");
  }

  const decoder = new TextDecoder();
  let buffer = "";

  try {
    while (true) {
      const { done, value } = await reader.read();

      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() || "";

      for (const line of lines) {
        if (line.startsWith("data: ")) {
          try {
            const eventData = JSON.parse(line.slice(6));
            yield eventData as StreamEvent;

            if (eventData.type === "done") {
              return;
            }
          } catch (error) {
            console.error("Failed to parse SSE data:", error);
          }
        }
      }
    }
  } finally {
    reader.releaseLock();
  }
}

// WebSocket-based streaming chat
class WebSocketChat {
  private ws: WebSocket | null = null;
  private eventHandlers: Map<string, (event: StreamEvent) => void> = new Map();
  private isConnected = false;
  private isAuthenticated = false;

  constructor() {}

  async connect(): Promise<void> {
    return new Promise((resolve, reject) => {
      const wsUrl = `${WS_BASE_URL}/ws/chat`;

      this.ws = new WebSocket(wsUrl);

      this.ws.onopen = () => {
        this.isConnected = true;
        this.authenticate().then(resolve).catch(reject);
      };

      this.ws.onmessage = (event) => {
        try {
          const message: StreamEvent = JSON.parse(event.data);

          if (message.type === "auth_success") {
            this.isAuthenticated = true;
          } else if (message.type === "auth_error") {
            this.isAuthenticated = false;
          }

          const handler = this.eventHandlers.get("message");
          if (handler) {
            handler(message);
          }
        } catch (error) {
          console.error("Failed to parse WebSocket message:", error);
        }
      };

      this.ws.onclose = () => {
        this.isConnected = false;
        this.isAuthenticated = false;
      };

      this.ws.onerror = (error) => {
        console.error("WebSocket error:", error);
        reject(new APIError("WebSocket connection failed"));
      };
    });
  }

  private async authenticate(): Promise<void> {
    if (!this.ws) {
      throw new APIError("WebSocket not connected");
    }

    let accessToken = authStorage.getAccessToken();
    if (!accessToken) {
      accessToken = await refreshAccessToken();
    }

    if (!accessToken) {
      throw new APIError("No access token available for WebSocket authentication");
    }

    return new Promise((resolve, reject) => {
      const timeout = setTimeout(() => {
        reject(new APIError("Authentication timeout"));
      }, 5000);

      const originalHandler = this.eventHandlers.get("message");

      this.eventHandlers.set("message", (event: StreamEvent) => {
        if (event.type === "auth_success") {
          clearTimeout(timeout);
          this.eventHandlers.set("message", originalHandler || (() => {}));
          resolve();
        } else if (event.type === "auth_error") {
          clearTimeout(timeout);
          this.eventHandlers.set("message", originalHandler || (() => {}));
          reject(new APIError("Authentication failed"));
        }

        if (
          originalHandler &&
          event.type !== "auth_success" &&
          event.type !== "auth_error"
        ) {
          originalHandler(event);
        }
      });

      this.send({
        type: "auth",
        data: { access_token: accessToken },
      });
    });
  }

  onMessage(handler: (event: StreamEvent) => void): void {
    this.eventHandlers.set("message", handler);
  }

  async sendTask(task: string, sessionId?: string): Promise<void> {
    if (!this.isConnected || !this.isAuthenticated) {
      throw new APIError("WebSocket not connected or authenticated");
    }

    this.send({
      type: "task",
      data: sessionId ? { task, session_id: sessionId } : { task },
    });
  }

  async cancelTask(): Promise<void> {
    if (!this.isConnected || !this.isAuthenticated) {
      throw new APIError("WebSocket not connected or authenticated");
    }

    this.send({
      type: "cancel",
    });
  }

  private send(message: unknown): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(message));
    } else {
      throw new APIError("WebSocket not connected");
    }
  }

  disconnect(): void {
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
    this.isConnected = false;
    this.isAuthenticated = false;
  }
}

// WebSocket streaming generator that works with existing code
async function* streamChatWebSocket(
  task: string,
  sessionId?: string
): AsyncGenerator<StreamEvent, void, unknown> {
  const wsChat = new WebSocketChat();

  try {
    await wsChat.connect();

    const events: StreamEvent[] = [];
    let isComplete = false;
    let error: Error | null = null;

    wsChat.onMessage((event: StreamEvent) => {
      events.push(event);

      if (event.type === "done" || event.type === "error") {
        isComplete = true;
      }

      if (event.type === "error") {
        error = new APIError((event.data as Record<string, string>)?.message ?? "WebSocket error");
      }
    });

    await wsChat.sendTask(task, sessionId);

    let lastIndex = 0;

    while (!isComplete && !error) {
      for (let i = lastIndex; i < events.length; i += 1) {
        yield events[i];

        if (events[i].type === "done" || events[i].type === "error") {
          return;
        }
      }
      lastIndex = events.length;

      await new Promise((resolve) => setTimeout(resolve, 100));
    }

    if (error) {
      throw error;
    }
  } finally {
    wsChat.disconnect();
  }
}

async function chat(
  task: string,
  sessionId?: string,
  attachment?: File | null
): Promise<ChatResponse> {
  const formData = buildChatFormData(task, sessionId, attachment ?? undefined);
  return makeRequest<ChatResponse>(
    "/v1/chat",
    {
      method: "POST",
      body: formData,
    },
    { requireAuth: true }
  );
}

async function listChatHistory(limit = 50): Promise<ChatHistorySession[]> {
  const params = new URLSearchParams();
  if (limit) {
    params.set("limit", limit.toString());
  }

  const queryString = params.toString();
  const endpoint = `/v1/chat/history${queryString ? `?${queryString}` : ""}`;
  return makeRequest<ChatHistorySession[]>(endpoint);
}

async function getChatHistorySession(sessionId: string): Promise<ChatHistorySession> {
  return makeRequest<ChatHistorySession>(`/v1/chat/history/${sessionId}`);
}

const auth = {
  getSession(): StoredAuth | null {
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

const chatHistory = {
  list: listChatHistory,
  get: getChatHistorySession,
};

const api = {
  chat,
  chatHistory,
  chatStream: streamChat,
  chatStreamWS: streamChatWebSocket,
  WebSocketChat,
  health: async (): Promise<HealthResponse> =>
    makeRequest<HealthResponse>("/health", {}, { requireAuth: false }),
  ping: async (): Promise<{ message: string }> =>
    makeRequest<{ message: string }>("/", {}, { requireAuth: false }),
  auth,
};

export {
  APIError,
  api,
  auth,
  authStorage,
  chat,
  chatHistory,
  type ChatRequest,
  type ChatResponse,
  type ChatAttachment,
  type ChatHistoryMessage,
  type ChatHistorySession,
  type ExecutionStep,
  type HealthResponse,
  type StreamEvent,
  type User,
};
