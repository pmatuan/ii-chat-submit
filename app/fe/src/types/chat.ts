export interface MessageAttachment {
  id?: string;
  type: "image";
  objectKey?: string;
  url?: string | null;
  fileName?: string | null;
  contentType?: string | null;
  size?: number | null;
  /**
   * Client-side preview URL created with URL.createObjectURL.
   * Should be revoked once the final URL is available.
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
