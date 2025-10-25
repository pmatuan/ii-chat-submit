import { auth } from "./api/auth";
import { authStorage } from "./api/auth-storage";
import {
  chat,
  chatHistory,
  streamChat,
  streamChatWebSocket,
  WebSocketChat,
} from "./api/chat";
import { APIError } from "./api/client";
import { health, ping } from "./api/system";

const api = {
  chat,
  chatHistory,
  chatStream: streamChat,
  chatStreamWS: streamChatWebSocket,
  WebSocketChat,
  health,
  ping,
  auth,
};

export { APIError, api, auth, authStorage, chat, chatHistory };
export {
  streamChat as chatStream,
  streamChatWebSocket as chatStreamWS,
  WebSocketChat,
} from "./api/chat";
export { health, ping } from "./api/system";

export type {
  ChatAttachment,
  ChatHistoryMessage,
  ChatHistorySession,
  ChatRequest,
  ChatResponse,
  ExecutionStep,
  HealthResponse,
  StreamEvent,
  User,
} from "@/types/api";
