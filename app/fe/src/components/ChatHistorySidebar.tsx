import { Button } from "@/components/ui/button";
import { type ChatHistorySession } from "@/lib/api";
import { formatLocalTimestamp } from "@/lib/datetime";
import { cn, stripMarkdown } from "@/lib/utils";
import { Clock, SquarePen } from "lucide-react";
import { useMemo } from "react";

interface ChatHistorySidebarProps {
  sessions: ChatHistorySession[];
  activeSessionId: string | null;
  isLoading?: boolean;
  error?: string | null;
  onSelect: (sessionId: string) => void;
  onNewChat: () => void;
}

export const ChatHistorySidebar = ({
  sessions,
  activeSessionId,
  isLoading = false,
  error,
  onSelect,
  onNewChat,
}: ChatHistorySidebarProps) => {
  const content = useMemo(() => {
    if (isLoading) {
      return (
        <div className="px-4 py-6 text-sm text-muted-foreground">
          Loading chat history...
        </div>
      );
    }

    if (error) {
      return (
        <div className="px-4 py-6 text-sm text-destructive">
          {error}
        </div>
      );
    }

    if (sessions.length === 0) {
      return (
        <div className="px-4 py-6 text-sm text-muted-foreground">
          No chat history yet. Start a new conversation!
        </div>
      );
    }

    return (
      <ul className="flex-1 overflow-y-auto">
        {sessions.map((session) => {
          const firstUserMessage = session.messages.find(
            (message) => message.sender === "user"
          );
          const latestMessage = session.messages[session.messages.length - 1];
          const title = stripMarkdown(firstUserMessage?.content) || "Untitled conversation";

          return (
            <li key={session.id}>
              <button
                type="button"
                onClick={() => onSelect(session.id)}
                className={cn(
                  "w-full text-left px-4 py-3 transition-colors border-b border-border/40 hover:bg-accent/40",
                  activeSessionId === session.id
                    ? "bg-accent text-accent-foreground"
                    : "bg-background"
                )}
              >
                <div className="flex items-center gap-2 text-xs text-muted-foreground">
                  <Clock className="h-3.5 w-3.5" />
                  <span>{formatLocalTimestamp(session.updated_at)}</span>
                </div>
                <div className="mt-1 text-sm font-medium truncate">
                  {title}
                </div>
                {latestMessage && (
                  <div className="mt-1 text-xs text-muted-foreground truncate">
                    {stripMarkdown(latestMessage.content)}
                  </div>
                )}
              </button>
            </li>
          );
        })}
      </ul>
    );
  }, [activeSessionId, error, isLoading, onSelect, sessions]);

  return (
    <aside className="hidden sm:flex sm:flex-col w-72 border-r border-border bg-muted/10">
      <div className="px-4 py-4 border-b border-border/60 flex items-center justify-between">
        <Button size="sm" variant="outline" onClick={onNewChat}>
          <SquarePen className="h-4 w-4 text-muted-foreground" />
          New chat
        </Button>
      </div>
      {content}
    </aside>
  );
};
