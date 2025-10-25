import {
  ActivityTimeline,
  ProcessedEvent,
} from "@/components/ActivityTimeline";
import { Copy, Loader2, FileSpreadsheet, Link2 } from "lucide-react";
import { ReactNode, useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { ExecutionStep } from "@/lib/api";
import { InputForm } from "@/components/InputForm";
import type React from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { ScrollArea } from "@/components/ui/scroll-area";
import { cn } from "@/lib/utils";
import type { Message, MessageAttachment, ChatAttachmentDraft } from "@/types/chat";

const AGENT_AVATAR_URL = "https://ii.inc/web/logo_400x400.jpg";
const AGENT_DISPLAY_NAME = "II-Chat";

// Markdown component props type
type MdComponentProps = {
  className?: string;
  children?: ReactNode;
  [key: string]: any;
};

const mdComponents = {
  h1: ({ className, children, ...props }: MdComponentProps) => (
    <h1 className={cn("text-2xl font-bold mt-4 mb-2", className)} {...props}>
      {children}
    </h1>
  ),
  h2: ({ className, children, ...props }: MdComponentProps) => (
    <h2 className={cn("text-xl font-bold mt-3 mb-2", className)} {...props}>
      {children}
    </h2>
  ),
  h3: ({ className, children, ...props }: MdComponentProps) => (
    <h3 className={cn("text-lg font-bold mt-3 mb-1", className)} {...props}>
      {children}
    </h3>
  ),
  p: ({ className, children, ...props }: MdComponentProps) => (
    <p className={cn("mb-3 leading-7", className)} {...props}>
      {children}
    </p>
  ),
  a: ({ className, children, href, ...props }: MdComponentProps) => (
    <a
      className={cn(
        "text-blue-500 underline underline-offset-2 hover:text-blue-400",
        className
      )}
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      {...props}
    >
      {children}
    </a>
  ),
  ul: ({ className, children, ...props }: MdComponentProps) => (
    <ul className={cn("list-disc pl-6 mb-3", className)} {...props}>
      {children}
    </ul>
  ),
  ol: ({ className, children, ...props }: MdComponentProps) => (
    <ol className={cn("list-decimal pl-6 mb-3", className)} {...props}>
      {children}
    </ol>
  ),
  li: ({ className, children, ...props }: MdComponentProps) => (
    <li className={cn("mb-1", className)} {...props}>
      {children}
    </li>
  ),
  blockquote: ({ className, children, ...props }: MdComponentProps) => (
    <blockquote
      className={cn(
        "border-l-4 border-border pl-4 italic my-3 text-sm",
        className
      )}
      {...props}
    >
      {children}
    </blockquote>
  ),
  code: ({ className, children, ...props }: MdComponentProps) => (
    <code
      className={cn(
        "bg-muted rounded px-1 py-0.5 font-mono text-xs",
        className
      )}
      {...props}
    >
      {children}
    </code>
  ),
  pre: ({ className, children, ...props }: MdComponentProps) => (
    <pre
      className={cn(
        "bg-muted p-3 rounded-lg overflow-x-auto font-mono text-xs my-3",
        className
      )}
      {...props}
    >
      {children}
    </pre>
  ),
  hr: ({ className, ...props }: MdComponentProps) => (
    <hr className={cn("border-border my-4", className)} {...props} />
  ),
  table: ({ className, children, ...props }: MdComponentProps) => (
    <div className="my-3 overflow-x-auto">
      <table className={cn("border-collapse w-full", className)} {...props}>
        {children}
      </table>
    </div>
  ),
  th: ({ className, children, ...props }: MdComponentProps) => (
    <th
      className={cn(
        "border border-border px-3 py-2 text-left font-bold",
        className
      )}
      {...props}
    >
      {children}
    </th>
  ),
  td: ({ className, children, ...props }: MdComponentProps) => (
    <td
      className={cn("border border-border px-3 py-2", className)}
      {...props}
    >
      {children}
    </td>
  ),
};

const formatMessageTime = (timestamp?: string | null): string => {
  if (!timestamp) return "";
  const date = new Date(timestamp);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
};

interface MessageAttachmentsProps {
  attachments?: MessageAttachment[];
  isHuman: boolean;
}

const MessageAttachments: React.FC<MessageAttachmentsProps> = ({ attachments, isHuman }) => {
  if (!attachments || attachments.length === 0) {
    return null;
  }

  return (
    <div
      className={cn(
        "flex flex-col gap-2 w-full",
        isHuman ? "items-end" : "items-start"
      )}
    >
      {attachments.map((attachment, index) => {
        const key = attachment.id ?? attachment.objectKey ?? `attachment-${index}`;

        if (attachment.type === "image") {
          const src = attachment.localUrl ?? attachment.url;
          if (!src) {
            return null;
          }

          return (
            <div
              key={key}
              className="max-w-full overflow-hidden rounded-xl border border-border bg-muted/50"
            >
              <img
                src={src}
                alt={attachment.fileName ?? "Uploaded image"}
                className="max-h-64 w-full object-contain bg-background"
                loading="lazy"
              />
            </div>
          );
        }

        if (attachment.type === "csv") {
          const displayName =
            attachment.fileName ??
            attachment.objectKey ??
            attachment.sourceUrl ??
            "CSV file";
          const sizeLabel =
            typeof attachment.size === "number"
              ? `${(attachment.size / 1024).toFixed(1)} KB`
              : undefined;

          return (
            <div
              key={key}
              className="flex w-full items-center gap-3 rounded-xl border border-border bg-muted/60 px-3 py-2"
            >
              <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-border bg-background">
                <FileSpreadsheet className="h-4 w-4 text-blue-500" />
              </div>
              <div className="flex-1 min-w-0">
                <p className="text-sm font-medium truncate">{displayName}</p>
                {sizeLabel && (
                  <p className="text-xs text-muted-foreground">{sizeLabel}</p>
                )}
                {attachment.sourceUrl && (
                  <p className="text-xs text-muted-foreground truncate">
                    Source:{" "}
                    <a
                      href={attachment.sourceUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="underline"
                    >
                      {attachment.sourceUrl}
                    </a>
                  </p>
                )}
              </div>
              {attachment.url ? (
                <Button asChild variant="ghost" size="sm">
                  <a
                    href={attachment.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="flex items-center gap-1 text-blue-500"
                  >
                    <Link2 className="h-3 w-3" />
                    Open
                  </a>
                </Button>
              ) : null}
            </div>
          );
        }

        return null;
      })}
    </div>
  );
};

// Props for HumanMessageBubble
interface HumanMessageBubbleProps {
  message: Message;
  mdComponents: typeof mdComponents;
}

// HumanMessageBubble Component
const HumanMessageBubble: React.FC<HumanMessageBubbleProps> = ({
  message,
  mdComponents,
}) => {
  return (
    <div className="w-full text-left text-accent-foreground rounded-3xl break-words min-h-7 bg-accent px-4 pt-3 pb-3 rounded-br-lg border border-border shadow-sm">
      <ReactMarkdown components={mdComponents} remarkPlugins={[remarkGfm]}>
        {message.content}
      </ReactMarkdown>
      {message.attachments && message.attachments.length > 0 && (
        <div className="mt-3">
          <MessageAttachments attachments={message.attachments} isHuman />
        </div>
      )}
    </div>
  );
};

// Props for AiMessageBubble
interface AiMessageBubbleProps {
  message: Message;
  historicalActivity: ProcessedEvent[] | undefined;
  historicalTotalTime: number | undefined;
  liveActivity: ProcessedEvent[] | undefined;
  isLastMessage: boolean;
  isOverallLoading: boolean;
  mdComponents: typeof mdComponents;
  handleCopy: (text: string, messageId: string) => void;
  copiedMessageId: string | null;
}

// AiMessageBubble Component
const AiMessageBubble: React.FC<AiMessageBubbleProps> = ({
  message,
  historicalActivity,
  historicalTotalTime,
  liveActivity,
  isLastMessage,
  isOverallLoading,
  mdComponents,
  handleCopy,
  copiedMessageId,
}) => {
  const [elapsedTime, setElapsedTime] = useState(0);
  const [startTime, setStartTime] = useState<number | null>(null);

  // Timer logic for live activity
  const isLiveActivityForThisBubble = isLastMessage && isOverallLoading;

  useEffect(() => {
    if (isLiveActivityForThisBubble && !startTime) {
      setStartTime(Date.now());
      setElapsedTime(0);
    } else if (!isLiveActivityForThisBubble) {
      setStartTime(null);
      setElapsedTime(0);
    }
  }, [isLiveActivityForThisBubble, startTime]);

  useEffect(() => {
    if (!isLiveActivityForThisBubble || !startTime) return;

    const interval = setInterval(() => {
      const now = Date.now();
      const elapsed = (now - startTime) / 1000;
      setElapsedTime(elapsed);
    }, 100);

    return () => clearInterval(interval);
  }, [isLiveActivityForThisBubble, startTime]);

  // Determine which activity events to show
  const activityForThisBubble =
    isLastMessage && isOverallLoading ? liveActivity : historicalActivity;

  return (
    <div className="relative break-words flex flex-col w-full">
      {activityForThisBubble && activityForThisBubble.length > 0 && (
        <div className="mb-3">
          <ActivityTimeline
            processedEvents={activityForThisBubble}
            isLoading={isLiveActivityForThisBubble}
            thinkingTime={isLiveActivityForThisBubble ? elapsedTime : undefined}
            totalCompletedTime={!isLiveActivityForThisBubble ? historicalTotalTime : undefined}
          />
        </div>
      )}

      <div className="prose prose-sm max-w-none text-foreground">
      <ReactMarkdown components={mdComponents} remarkPlugins={[remarkGfm]}>
        {message.content}
      </ReactMarkdown>
      </div>

      {message.attachments && message.attachments.length > 0 && (
        <div className="mt-3">
          <MessageAttachments attachments={message.attachments} isHuman={false} />
        </div>
      )}

      {/* Simple copy button below response, left aligned like ChatGPT */}
      <div className="flex items-center gap-2 mt-3">
        <Button
          variant="ghost"
          size="sm"
          className="text-muted-foreground hover:text-foreground hover:bg-accent p-1 h-8 w-8"
          onClick={() => handleCopy(message.content, message.id)}
        >
          <Copy className="h-4 w-4" />
        </Button>
        {copiedMessageId === message.id && (
          <span className="text-xs text-muted-foreground">Copied!</span>
        )}
      </div>
    </div>
  );
};

interface ChatMessagesViewProps {
  messages: Message[];
  isLoading: boolean;
  onSubmit: (data: {
    inputValue: string;
    attachment?: ChatAttachmentDraft | null;
  }) => void;
  onCancel: () => void;
  liveActivityEvents?: ProcessedEvent[];
  liveExecutionSteps?: ExecutionStep[];
  historicalActivities?: Record<string, ProcessedEvent[]>;
  historicalTotalTimes?: Record<string, number>;
  error?: string | null;
  userFullName?: string | null;
}

export function ChatMessagesView({
  messages,
  isLoading,
  onSubmit,
  onCancel,
  liveActivityEvents = [],
  historicalActivities = {},
  historicalTotalTimes = {},
  error,
  userFullName,
}: ChatMessagesViewProps) {
  const [copiedMessageId, setCopiedMessageId] = useState<string | null>(null);
  const [elapsedTime, setElapsedTime] = useState(0);
  const [startTime, setStartTime] = useState<number | null>(null);

  // Timer logic for initial loading
  useEffect(() => {
    if (isLoading && !startTime) {
      setStartTime(Date.now());
      setElapsedTime(0);
    } else if (!isLoading) {
      setStartTime(null);
      setElapsedTime(0);
    }
  }, [isLoading, startTime]);

  useEffect(() => {
    if (!isLoading || !startTime) return;

    const interval = setInterval(() => {
      const now = Date.now();
      const elapsed = (now - startTime) / 1000;
      setElapsedTime(elapsed);
    }, 100);

    return () => clearInterval(interval);
  }, [isLoading, startTime]);

  const handleCopy = async (text: string, messageId: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedMessageId(messageId);
      setTimeout(() => setCopiedMessageId(null), 2000);
    } catch (err) {
      console.error("Failed to copy text: ", err);
    }
  };

  return (
    <div className="flex flex-col h-full">
      <ScrollArea className="flex-grow">
        <div className="p-4 md:p-6 space-y-6 max-w-4xl mx-auto pt-4">
          {messages.map((message, index) => {
            const isLast = index === messages.length - 1;
            const isHuman = message.type === "human";
            const displayName =
              (isHuman ? userFullName?.trim() : AGENT_DISPLAY_NAME) ||
              (isHuman ? "You" : AGENT_DISPLAY_NAME);
            const displayTimestamp = formatMessageTime(message.timestamp);

            return (
              <div key={message.id || `msg-${index}`} className="space-y-3">
                <div
                  className={cn(
                    "flex items-start gap-3",
                    isHuman ? "justify-end" : ""
                  )}
                >
                  {!isHuman && (
                    <img
                      src={AGENT_AVATAR_URL}
                      alt={AGENT_DISPLAY_NAME}
                      className="h-10 w-10 rounded-full border border-border object-cover shadow-sm flex-shrink-0"
                    />
                  )}

                  <div
                    className={cn(
                      "flex flex-col gap-2 text-left",
                      isHuman
                        ? "items-end max-w-[90%] sm:max-w-[60%]"
                        : "items-start max-w-[90%] sm:max-w-[65%]"
                    )}
                  >
                    <div
                      className={cn(
                        "flex items-center gap-2 text-xs font-semibold text-muted-foreground",
                        isHuman ? "justify-end" : "justify-start"
                      )}
                    >
                      <span className="uppercase tracking-wide">{displayName}</span>
                      {displayTimestamp && (
                        <time
                          className="text-[11px] font-medium normal-case tracking-normal text-muted-foreground/80"
                          dateTime={message.timestamp ?? undefined}
                        >
                          {displayTimestamp}
                        </time>
                      )}
                    </div>
                    {isHuman ? (
                      <HumanMessageBubble
                        message={message}
                        mdComponents={mdComponents}
                      />
                    ) : (
                      <AiMessageBubble
                        message={message}
                        historicalActivity={historicalActivities[message.id]}
                        historicalTotalTime={historicalTotalTimes[message.id]}
                        liveActivity={liveActivityEvents}
                        isLastMessage={isLast}
                        isOverallLoading={isLoading}
                        mdComponents={mdComponents}
                        handleCopy={handleCopy}
                        copiedMessageId={copiedMessageId}
                      />
                    )}
                  </div>
                </div>
              </div>
            );
          })}

          {error && (
            <div className="flex items-start gap-3 mt-3">
              <div className="relative group max-w-[85%] md:max-w-[80%] rounded-xl p-3 shadow-sm break-words bg-destructive text-destructive-foreground rounded-bl-none w-full">
                <strong>Error:</strong> {error}
              </div>
            </div>
          )}

          {isLoading &&
            (messages.length === 0 ||
              messages[messages.length - 1].type === "human") && (
              <div className="w-full">
                {liveActivityEvents.length > 0 ? (
                  <ActivityTimeline
                    processedEvents={liveActivityEvents}
                    isLoading={true}
                    thinkingTime={elapsedTime}
                    totalCompletedTime={undefined}
                  />
                ) : (
                  <div className="flex items-center justify-between p-6 bg-card rounded-xl border">
                    <div className="flex items-center">
                      <Loader2 className="h-5 w-5 animate-spin text-muted-foreground mr-2" />
                      <span className="text-card-foreground">II-Chat is thinking...</span>
                    </div>
                    <span className="text-muted-foreground text-sm font-mono">
                      {elapsedTime.toFixed(1)}s
                    </span>
                  </div>
                )}
              </div>
            )}
        </div>
      </ScrollArea>
      <div className="w-full max-w-4xl mx-auto px-4 md:px-6">
        <InputForm
          onSubmit={onSubmit}
          isLoading={isLoading}
          onCancel={onCancel}
          hasHistory={messages.length > 0}
        />
      </div>
    </div>
  );
}
