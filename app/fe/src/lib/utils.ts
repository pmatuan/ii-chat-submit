import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";
import type { ChatAttachmentDraft } from "@/types/chat";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export const isBrowser = typeof window !== "undefined";

export function getCookie(name: string): string | null {
  if (!isBrowser || typeof document === "undefined") return null;

  const cookieSource = document.cookie;
  if (!cookieSource) return null;

  const cookies = cookieSource.split(";");
  for (const rawCookie of cookies) {
    const [cookieName, ...rest] = rawCookie.trim().split("=");
    if (cookieName === name) {
      return decodeURIComponent(rest.join("="));
    }
  }

  return null;
}

export function setCookie(name: string, value: string, maxAgeSeconds?: number) {
  if (!isBrowser || typeof document === "undefined") return;
  const encodedValue = encodeURIComponent(value);
  const secureAttr = window.location.protocol === "https:" ? "; Secure" : "";
  const maxAgeAttr =
    typeof maxAgeSeconds === "number" ? `; Max-Age=${maxAgeSeconds}` : "";
  document.cookie = `${name}=${encodedValue}${maxAgeAttr}; path=/; SameSite=Lax${secureAttr}`;
}

export function deleteCookie(name: string): void {
  if (!isBrowser || typeof document === "undefined") return;
  const secureAttr = window.location.protocol === "https:" ? "; Secure" : "";
  document.cookie = `${name}=; Max-Age=0; path=/; SameSite=Lax${secureAttr}`;
}

const MARKDOWN_STRIP_REGEXES: Array<[RegExp, string]> = [
  [/```[\s\S]*?```/g, ""],
  [/`([^`]+)`/g, "$1"],
  [/\*\*([^*]+)\*\*/g, "$1"],
  [/\*([^*]+)\*/g, "$1"],
  [/__([^_]+)__/g, "$1"],
  [/_(.+?)_/g, "$1"],
  [/\[(.*?)\]\((.*?)\)/g, "$1"],
  [/^>\s?/gm, ""],
  [/^#+\s?/gm, ""],
  [/!\[(.*?)\]\((.*?)\)/g, "$1"],
  [/\|/g, " "],
  [/\s+/g, " "],
];

export function stripMarkdown(value: string | null | undefined): string {
  if (!value) return "";
  let result = value;
  for (const [pattern, replacement] of MARKDOWN_STRIP_REGEXES) {
    result = result.replace(pattern, replacement);
  }
  return result.trim();
}

export function buildHeaders(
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

export function buildChatFormData(
  task: string,
  sessionId?: string,
  attachment?: ChatAttachmentDraft | null
): FormData {
  const formData = new FormData();
  formData.append("task", task);
  if (sessionId) {
    formData.append("session_id", sessionId);
  }
  if (attachment) {
    if (attachment.kind === "image") {
      formData.append("attachment_kind", "image");
      formData.append("image", attachment.file);
    } else if (attachment.kind === "csv_file") {
      formData.append("attachment_kind", "csv_file");
      formData.append("csv_file", attachment.file);
    } else if (attachment.kind === "csv_url") {
      formData.append("attachment_kind", "csv_url");
      formData.append("csv_url", attachment.url);
    }
  }

  return formData;
}
