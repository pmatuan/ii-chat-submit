export type ChatRequest = {
  task: string;
  session_id?: string;
};

export type ExecutionStep = {
  step_number: number;
  title: string;
  description: string;
  tool_name?: string;
  tool_args?: Record<string, unknown>;
  duration?: number;
  input_tokens?: number;
  output_tokens?: number;
  timestamp?: number;
};

export type ChatResponse = {
  result: string;
  success: boolean;
  error?: string;
  chat_session_id?: string;
  execution_steps?: ExecutionStep[];
};

export type ChatAttachment = {
  id: string;
  type: "image" | "csv";
  object_key: string;
  url?: string | null;
  file_name?: string | null;
  content_type?: string | null;
  size?: number | null;
  source_url?: string | null;
};

export type ChatHistoryMessage = {
  id: string;
  sender: "user" | "assistant";
  content: string;
  timestamp: string;
  attachments?: ChatAttachment[];
};

export type ChatHistorySession = {
  id: string;
  user_id: string;
  created_at: string;
  updated_at: string;
  messages: ChatHistoryMessage[];
};

export type StreamEvent = {
  type:
    | "step"
    | "result"
    | "error"
    | "done"
    | "auth_success"
    | "auth_error"
    | "cancelled";
  data?: unknown;
};

export type HealthResponse = {
  status: string;
  service: string;
  agent_name: string;
  agent_max_steps: number;
};

export type TokenPair = {
  access_token: string;
  refresh_token: string;
  token_type?: string;
};

export type User = {
  id: string;
  email: string;
  full_name?: string | null;
  created_at: string;
};

export type AuthResponse = TokenPair & {
  user: User;
};

export type StoredAuth = {
  accessToken: string;
  refreshToken: string;
  user: User;
};

export type RequestConfig = {
  requireAuth?: boolean;
  retryOnAuthError?: boolean;
};
