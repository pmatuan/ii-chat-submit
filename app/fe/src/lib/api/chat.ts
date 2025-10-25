import { buildChatFormData } from "@/lib/utils";
import type {
  ChatHistorySession,
  ChatResponse,
  StreamEvent,
} from "@/types/api";
import type { ChatAttachmentDraft } from "@/types/chat";

import { authStorage } from "./auth-storage";
import { APIError, authorizedFetch, makeRequest } from "./client";
import { WS_BASE_URL } from "./constants";
import { refreshAccessToken } from "./tokens";

export async function* streamChat(
  task: string,
  sessionId?: string,
  attachment?: ChatAttachmentDraft | null
): AsyncGenerator<StreamEvent, void, unknown> {
  const formData = buildChatFormData(task, sessionId, attachment ?? null);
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

export class WebSocketChat {
  private ws: WebSocket | null = null;
  private eventHandlers: Map<string, (event: StreamEvent) => void> = new Map();
  private isConnected = false;
  private isAuthenticated = false;

  constructor() {}

  connect(): Promise<void> {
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

  onMessage(handler: (event: StreamEvent) => void): void {
    this.eventHandlers.set("message", handler);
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
      throw new APIError(
        "No access token available for WebSocket authentication"
      );
    }

    this.ws.send(
      JSON.stringify({
        type: "auth",
        data: { access_token: accessToken },
      })
    );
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

export async function* streamChatWebSocket(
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
        error = new APIError(
          (event.data as Record<string, string>)?.message ?? "WebSocket error"
        );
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

export async function chat(
  task: string,
  sessionId?: string,
  attachment?: ChatAttachmentDraft | null
): Promise<ChatResponse> {
  const formData = buildChatFormData(task, sessionId, attachment ?? null);
  return makeRequest<ChatResponse>(
    "/v1/chat",
    {
      method: "POST",
      body: formData,
    },
    { requireAuth: true }
  );
}

export async function listChatHistory(limit = 50): Promise<ChatHistorySession[]> {
  const params = new URLSearchParams();
  if (limit) {
    params.set("limit", limit.toString());
  }

  const queryString = params.toString();
  const endpoint = `/v1/chat/history${queryString ? `?${queryString}` : ""}`;
  return makeRequest<ChatHistorySession[]>(endpoint);
}

export async function getChatHistorySession(
  sessionId: string
): Promise<ChatHistorySession> {
  return makeRequest<ChatHistorySession>(`/v1/chat/history/${sessionId}`);
}

export const chatHistory = {
  list: listChatHistory,
  get: getChatHistorySession,
};
