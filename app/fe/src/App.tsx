import {
  APIError,
  ExecutionStep,
  api,
  type ChatAttachment,
  type ChatHistorySession,
  type ChatResponse,
  type User,
} from "@/lib/api";
import { parseBackendTimestamp } from "@/lib/datetime";
import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { AuthScreen } from "@/components/AuthScreen";
import { ChatMessagesView } from "@/components/ChatMessagesView";
import { ChatHistorySidebar } from "@/components/ChatHistorySidebar";
import { Header } from "@/components/Header";
import { ProcessedEvent } from "@/components/ActivityTimeline";
import { ThemeProvider } from "@/lib/theme";
import { WelcomeScreen } from "@/components/WelcomeScreen";
import type {
  Message,
  MessageAttachment,
  ChatAttachmentDraft,
} from "@/types/chat";

// Convert backend execution steps to frontend ProcessedEvent format
const convertExecutionStepsToEvents = (
  steps: ExecutionStep[]
): ProcessedEvent[] => {
  return steps.map((step) => ({
    title: step.title,
    data:
      step.description +
      (step.duration ? ` (${step.duration.toFixed(2)}s)` : ""),
  }));
};

const mapHistoryAttachments = (
  attachments?: ChatAttachment[]
): MessageAttachment[] => {
  if (!attachments || attachments.length === 0) {
    return [];
  }

  const result: MessageAttachment[] = [];

  attachments.forEach((attachment) => {
    if (!attachment) return;

    if (attachment.type === "image") {
      const imageAttachment: MessageAttachment = {
        id: attachment.id,
        type: "image",
        objectKey: attachment.object_key,
        fileName: attachment.file_name ?? undefined,
        contentType: attachment.content_type ?? undefined,
        size: attachment.size ?? undefined,
        url: attachment.url ?? undefined,
      };
      result.push(imageAttachment);
      return;
    }

    if (attachment.type === "csv") {
      result.push({
        id: attachment.id,
        type: "csv",
        objectKey: attachment.object_key,
        fileName: attachment.file_name ?? undefined,
        contentType: attachment.content_type ?? undefined,
        size: attachment.size ?? undefined,
        url: attachment.url ?? undefined,
        sourceUrl: attachment.source_url ?? undefined,
      });
    }
  });

  return result;
};

function AppContent() {
  const [user, setUser] = useState<User | null>(null);
  const [isAuthChecking, setIsAuthChecking] = useState(true);
  const [messages, setMessages] = useState<Message[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [liveActivityEvents, setLiveActivityEvents] = useState<
    ProcessedEvent[]
  >([]);
  const [liveExecutionSteps, setLiveExecutionSteps] = useState<ExecutionStep[]>(
    []
  );
  const [historicalActivities, setHistoricalActivities] = useState<
    Record<string, ProcessedEvent[]>
  >({});
  const [historicalTotalTimes, setHistoricalTotalTimes] = useState<
    Record<string, number>
  >({});
  const [chatHistory, setChatHistory] = useState<ChatHistorySession[]>([]);
  const [isHistoryLoading, setIsHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState<string | null>(null);

  const [searchParams, setSearchParams] = useSearchParams();
  const activeSessionId = searchParams.get("session");

  const resetConversationState = useCallback(() => {
    setMessages([]);
    setLiveActivityEvents([]);
    setLiveExecutionSteps([]);
    setHistoricalActivities({});
    setHistoricalTotalTimes({});
    setError(null);
    setIsLoading(false);
  }, []);

  const forceLogout = useCallback(() => {
    api.auth.logout();
    setUser(null);
    setIsAuthChecking(false);
    resetConversationState();
    setChatHistory([]);
    setHistoryError(null);
    setSearchParams({});
  }, [resetConversationState, setSearchParams]);

  const fetchChatHistory = useCallback(async () => {
    setIsHistoryLoading(true);
    try {
      const sessions = await api.chatHistory.list();
      setChatHistory(sessions);
      setHistoryError(null);
    } catch (err) {
      console.error("Failed to fetch chat history:", err);
      if (err instanceof APIError && err.status === 401) {
        forceLogout();
      } else {
        setHistoryError("Không thể tải lịch sử chat.");
      }
    } finally {
      setIsHistoryLoading(false);
    }
  }, [forceLogout]);

  const loadChatSession = useCallback(
    async (sessionId: string) => {
      try {
        const session = await api.chatHistory.get(sessionId);
        const orderedMessages: Message[] = [...session.messages]
          .sort((a, b) => {
            const aTime = parseBackendTimestamp(a.timestamp)?.getTime() ?? 0;
            const bTime = parseBackendTimestamp(b.timestamp)?.getTime() ?? 0;
            return aTime - bTime;
          })
          .map((message) => ({
            id: message.id,
            type: (message.sender === "user"
              ? "human"
              : "ai") as Message["type"],
            content: message.content,
            timestamp: message.timestamp,
            attachments: (() => {
              const mapped = mapHistoryAttachments(message.attachments);
              return mapped.length > 0 ? mapped : undefined;
            })(),
          }));
        setMessages(orderedMessages);
        setLiveActivityEvents([]);
        setLiveExecutionSteps([]);
        setHistoricalActivities({});
        setHistoricalTotalTimes({});
        setError(null);
        setIsLoading(false);
        setHistoryError(null);
      } catch (err) {
        console.error(`Failed to load chat session ${sessionId}:`, err);
        if (err instanceof APIError && err.status === 401) {
          forceLogout();
        } else if (err instanceof APIError && err.status === 404) {
          setSearchParams({});
          resetConversationState();
          setError("The chat session does not exist or has been deleted.");
          setHistoryError(
            "The chat session does not exist or has been deleted."
          );
        } else {
          setError("This chat session could not be loaded.");
          setHistoryError("This chat session could not be loaded.");
        }
      }
    },
    [forceLogout, resetConversationState, setSearchParams]
  );

  useEffect(() => {
    const initializeAuth = async () => {
      try {
        const session = api.auth.getSession();
        if (!session) {
          return;
        }

        const authenticatedUser = await api.auth.me();
        setUser(authenticatedUser);
      } catch (err) {
        console.error("Failed to restore session:", err);
        forceLogout();
      } finally {
        setIsAuthChecking(false);
      }
    };

    void initializeAuth();
  }, [forceLogout]);

  useEffect(() => {
    if (!user) {
      return;
    }
    void fetchChatHistory();
  }, [user, fetchChatHistory]);

  useEffect(() => {
    if (!user || !activeSessionId) {
      return;
    }
    void loadChatSession(activeSessionId);
  }, [user, activeSessionId, loadChatSession]);

  const handleNewChat = useCallback(() => {
    resetConversationState();
    setHistoryError(null);
    setSearchParams({});
  }, [resetConversationState, setSearchParams]);

  const handleSubmit = useCallback(
  async ({
    inputValue,
    attachment,
  }: {
    inputValue: string;
    attachment?: ChatAttachmentDraft | null;
  }) => {
      if (!user) {
        setError("Your session has expired. Please sign in again.");
        forceLogout();
        return;
      }

      const trimmedInput = inputValue.trim();
      if (!trimmedInput) return;

      setIsLoading(true);
      setError(null);
      setLiveActivityEvents([]);
      setLiveExecutionSteps([]);

      const localAttachmentUrls: string[] = [];
      let localAttachments: MessageAttachment[] | undefined;

      if (attachment) {
        if (attachment.kind === "image") {
          const previewUrl = URL.createObjectURL(attachment.file);
          localAttachmentUrls.push(previewUrl);
          localAttachments = [
            {
              type: "image",
              fileName: attachment.file.name,
              contentType: attachment.file.type,
              size: attachment.file.size,
              localUrl: previewUrl,
            },
          ];
        } else if (attachment.kind === "csv_file") {
          localAttachments = [
            {
              type: "csv",
              fileName: attachment.file.name,
              contentType: attachment.file.type,
              size: attachment.file.size,
            },
          ];
        } else if (attachment.kind === "csv_url") {
          localAttachments = [
            {
              type: "csv",
              url: attachment.url,
              sourceUrl: attachment.url,
            },
          ];
        }
      }

      // Add user message
      const userMessage: Message = {
        id: Date.now().toString(),
        type: "human",
        content: trimmedInput,
        timestamp: new Date().toISOString(),
        attachments: localAttachments,
      };

      setMessages((prev) => [...prev, userMessage]);

      let didRefreshFromServer = false;

      try {
        const steps: ExecutionStep[] = [];
        let finalResult = "";
        let sessionId: string | null = activeSessionId ?? null;
        const startTime = Date.now(); // Track start time

        // Stream the agent execution
        for await (const event of api.chatStream(
          trimmedInput,
          activeSessionId ?? undefined,
          attachment ?? null
        )) {
          console.log("Received stream event:", event);

          if (event.type === "step") {
            const step = event.data as ExecutionStep;
            steps.push(step);

            // Update live activity events and steps
            const processedEvents = convertExecutionStepsToEvents(steps);
            setLiveActivityEvents(processedEvents);
            setLiveExecutionSteps([...steps]);
          } else if (event.type === "result") {
            const response = event.data as ChatResponse;
            finalResult = response.result;
            if (typeof response.chat_session_id === "string") {
              sessionId = response.chat_session_id;
            }
          } else if (event.type === "error") {
            const response = event.data as ChatResponse;
            if (response && typeof response.chat_session_id === "string") {
              sessionId = response.chat_session_id;
            }
            setError(response?.error || "Unknown error occurred");
            setLiveActivityEvents([]);
            setLiveExecutionSteps([]);
            if (sessionId) {
              setSearchParams({ session: sessionId });
              await Promise.all([
                fetchChatHistory(),
                loadChatSession(sessionId),
              ]);
              didRefreshFromServer = true;
            } else {
              setSearchParams({});
            }
            return;
          } else if (event.type === "done") {
            break;
          }
        }

        if (finalResult) {
          const endTime = Date.now();
          const totalElapsedTime = (endTime - startTime) / 1000; // Calculate total time in seconds

          // Add AI response
          const aiMessage: Message = {
            id: (Date.now() + 1).toString(),
            type: "ai",
            content: finalResult,
            timestamp: new Date().toISOString(),
          };

          setMessages((prev) => [...prev, aiMessage]);

          // Save historical activity and use frontend calculated time
          if (steps.length > 0) {
            const processedEvents = convertExecutionStepsToEvents(steps);

            setHistoricalActivities((prev) => ({
              ...prev,
              [aiMessage.id]: processedEvents,
            }));

            setHistoricalTotalTimes((prev) => ({
              ...prev,
              [aiMessage.id]: totalElapsedTime, // Use frontend calculated time
            }));
          }

          // Clear live events
          setLiveActivityEvents([]);
          setLiveExecutionSteps([]);

          if (sessionId) {
            setSearchParams({ session: sessionId });
            await Promise.all([fetchChatHistory(), loadChatSession(sessionId)]);
            didRefreshFromServer = true;
          } else {
            setSearchParams({});
            await fetchChatHistory();
          }
        }
      } catch (err) {
        console.error("API call failed:", err);
        if (err instanceof APIError) {
          if (err.status === 401) {
            forceLogout();
            setError("Your session has expired. Please sign in again.");
          } else {
            setError(`API Error: ${err.message}`);
          }
        } else {
          setError("Failed to connect to the API");
        }
        setLiveActivityEvents([]);
        setLiveExecutionSteps([]);
        setIsLoading(false);
        return;
      } finally {
        if (didRefreshFromServer) {
          localAttachmentUrls.forEach((url) => URL.revokeObjectURL(url));
        }
        setIsLoading(false);
      }
    },
    [
      activeSessionId,
      fetchChatHistory,
      forceLogout,
      loadChatSession,
      setSearchParams,
      user,
    ]
  );

  const handleCancel = useCallback(() => {
    setIsLoading(false);
    setError(null);
    setLiveActivityEvents([]);
    setLiveExecutionSteps([]);
  }, []);

  const handleAuthenticated = useCallback(
    (authenticatedUser: User) => {
      setUser(authenticatedUser);
      setIsAuthChecking(false);
      resetConversationState();
      setSearchParams({});
    },
    [resetConversationState, setSearchParams]
  );

  const handleLogout = useCallback(() => {
    forceLogout();
  }, [forceLogout]);

  const handleSelectSession = useCallback(
    (sessionId: string) => {
      if (!sessionId || sessionId === activeSessionId) {
        return;
      }
      setSearchParams({ session: sessionId });
    },
    [activeSessionId, setSearchParams]
  );

  if (isAuthChecking) {
    return (
      <div className="flex h-screen items-center justify-center bg-background text-foreground">
        Checking authentication status...
      </div>
    );
  }

  if (!user) {
    return <AuthScreen onAuthenticated={handleAuthenticated} />;
  }

  return (
    <div className="flex h-screen bg-background text-foreground font-sans antialiased">
      {/* Fixed positioned header icons */}
      <Header
        hasHistory={chatHistory.length > 0 || messages.length > 0}
        onNewChat={handleNewChat}
        onLogout={handleLogout}
        userEmail={user.email}
      />

      <ChatHistorySidebar
        sessions={chatHistory}
        activeSessionId={activeSessionId}
        isLoading={isHistoryLoading}
        error={historyError}
        onSelect={handleSelectSession}
        onNewChat={handleNewChat}
      />

      <main className="flex-1 flex flex-col overflow-hidden">
        <div
          className={`flex-1 overflow-y-auto ${
            messages.length === 0 ? "flex" : ""
          }`}
        >
          {messages.length === 0 ? (
            <WelcomeScreen
              handleSubmit={handleSubmit}
              isLoading={isLoading}
              onCancel={handleCancel}
            />
          ) : (
            <ChatMessagesView
              messages={messages}
              isLoading={isLoading}
              onSubmit={handleSubmit}
              onCancel={handleCancel}
              liveActivityEvents={liveActivityEvents}
              liveExecutionSteps={liveExecutionSteps}
              historicalActivities={historicalActivities}
              historicalTotalTimes={historicalTotalTimes}
              error={error}
              userFullName={user?.full_name ?? user?.email ?? undefined}
            />
          )}
        </div>
      </main>
    </div>
  );
}

export default function App() {
  return (
    <ThemeProvider defaultTheme="light" storageKey="ii-chat-ui-theme">
      <AppContent />
    </ThemeProvider>
  );
}
