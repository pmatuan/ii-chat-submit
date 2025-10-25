export interface MessageAttachment {
  id?: string;
  type: "image" | "csv";
  objectKey?: string;
  url?: string | null;
  fileName?: string | null;
  contentType?: string | null;
  size?: number | null;
  sourceUrl?: string | null;
  /**
   * Client-side preview URL created with URL.createObjectURL.
   * Should be revoked once the final URL is available.
   * Only applicable for image attachments.
   */
  localUrl?: string | null;
}

export interface Message {
  id: string;
  type: "human" | "ai";
  content: string;
  timestamp?: string | null;
  attachments?: MessageAttachment[];
}

export type ChatAttachmentDraft =
  | { kind: "image"; file: File }
  | { kind: "csv_file"; file: File }
  | { kind: "csv_url"; url: string };
