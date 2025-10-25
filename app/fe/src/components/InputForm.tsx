import {
  FileSpreadsheet,
  Image as ImageIcon,
  Link2,
  Send,
  StopCircle,
  X,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useEffect, useRef, useState } from "react";
import type { ChatAttachmentDraft } from "@/types/chat";

interface InputFormProps {
  onSubmit: (params: {
    inputValue: string;
    attachment?: ChatAttachmentDraft | null;
  }) => void;
  onCancel: () => void;
  isLoading: boolean;
  hasHistory: boolean;
}

export const InputForm: React.FC<InputFormProps> = ({
  onSubmit,
  onCancel,
  isLoading,
}) => {
  const [internalInputValue, setInternalInputValue] = useState("");
  const [selectedAttachment, setSelectedAttachment] =
    useState<ChatAttachmentDraft | null>(null);
  const [imagePreviewUrl, setImagePreviewUrl] = useState<string | null>(null);
  const [isCsvUrlMode, setIsCsvUrlMode] = useState(false);
  const [csvUrlInput, setCsvUrlInput] = useState("");
  const imageInputRef = useRef<HTMLInputElement | null>(null);
  const csvFileInputRef = useRef<HTMLInputElement | null>(null);
  const csvUrlInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    return () => {
      if (imagePreviewUrl) {
        URL.revokeObjectURL(imagePreviewUrl);
      }
    };
  }, [imagePreviewUrl]);

  const resetAttachmentState = () => {
    if (selectedAttachment?.kind === "image" && imagePreviewUrl) {
      URL.revokeObjectURL(imagePreviewUrl);
    }
    setSelectedAttachment(null);
    setImagePreviewUrl(null);
    if (imageInputRef.current) {
      imageInputRef.current.value = "";
    }
    if (csvFileInputRef.current) {
      csvFileInputRef.current.value = "";
    }
  };

  const handleInternalSubmit = (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!internalInputValue.trim()) return;
    onSubmit({
      inputValue: internalInputValue,
      attachment: selectedAttachment ?? undefined,
    });
    setInternalInputValue("");
    resetAttachmentState();
    setIsCsvUrlMode(false);
    setCsvUrlInput("");
  };

  const handleInternalKeyDown = (
    e: React.KeyboardEvent<HTMLTextAreaElement>
  ) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleInternalSubmit();
    }
  };

  const handleImageChange = (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;

    resetAttachmentState();
    const preview = URL.createObjectURL(file);
    setImagePreviewUrl(preview);
    setSelectedAttachment({ kind: "image", file });
    setIsCsvUrlMode(false);
    setCsvUrlInput("");
    event.target.value = "";
  };

  const handleCsvFileChange = (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;

    resetAttachmentState();
    setSelectedAttachment({ kind: "csv_file", file });
    setIsCsvUrlMode(false);
    setCsvUrlInput("");
    event.target.value = "";
  };

  const handleAttachCsvUrl = () => {
    const trimmed = csvUrlInput.trim();
    if (!trimmed) return;

    resetAttachmentState();
    setSelectedAttachment({ kind: "csv_url", url: trimmed });
    setIsCsvUrlMode(false);
    setCsvUrlInput("");
  };

  const handleRemoveAttachment = () => {
    resetAttachmentState();
    setCsvUrlInput("");
  };

  const triggerImageDialog = () => {
    if (isLoading) return;
    setIsCsvUrlMode(false);
    setCsvUrlInput("");
    imageInputRef.current?.click();
  };

  const triggerCsvFileDialog = () => {
    if (isLoading) return;
    setIsCsvUrlMode(false);
    setCsvUrlInput("");
    csvFileInputRef.current?.click();
  };

  const toggleCsvUrlInput = () => {
    if (isLoading) return;
    if (isCsvUrlMode) {
      setIsCsvUrlMode(false);
      setCsvUrlInput("");
      return;
    }
    resetAttachmentState();
    setIsCsvUrlMode(true);
    setTimeout(() => csvUrlInputRef.current?.focus(), 0);
  };

  const handleCsvUrlKeyDown = (event: React.KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Enter") {
      event.preventDefault();
      if (csvUrlInput.trim()) {
        handleAttachCsvUrl();
      }
    }
  };

  const isSubmitDisabled = !internalInputValue.trim() || isLoading;
  const canAttachCsvUrl = Boolean(csvUrlInput.trim());

  return (
    <div className="p-3">
      <form onSubmit={handleInternalSubmit} className="flex flex-col gap-2">
        <div className="flex flex-row items-center justify-between rounded-3xl break-words min-h-7 bg-muted border border-border px-4 pt-3">
          <Textarea
            value={internalInputValue}
            onChange={(e) => setInternalInputValue(e.target.value)}
            onKeyDown={handleInternalKeyDown}
            placeholder="Ask II-Chat anything..."
            className="w-full text-foreground placeholder-muted-foreground resize-none border-0 focus:outline-none focus:ring-0 outline-none focus-visible:ring-0 shadow-none md:text-base min-h-[56px] max-h-[200px] bg-transparent !bg-transparent dark:!bg-transparent"
            rows={1}
          />
          <div className="flex items-center gap-1 -mt-3">
            <input
              type="file"
              accept="image/png,image/jpeg"
              ref={imageInputRef}
              className="hidden"
              onChange={handleImageChange}
            />
            <input
              type="file"
              accept=".csv,text/csv"
              ref={csvFileInputRef}
              className="hidden"
              onChange={handleCsvFileChange}
            />
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className={`p-2 cursor-pointer rounded-full transition-all duration-200 ${
                selectedAttachment?.kind === "image"
                  ? "text-blue-500 hover:text-blue-400 hover:bg-blue-500/10"
                  : "text-muted-foreground hover:text-foreground hover:bg-blue-500/10"
              }`}
              onClick={triggerImageDialog}
              disabled={isLoading}
            >
              <ImageIcon className="h-5 w-5" />
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className={`p-2 cursor-pointer rounded-full transition-all duration-200 ${
                selectedAttachment?.kind === "csv_file"
                  ? "text-blue-500 hover:text-blue-400 hover:bg-blue-500/10"
                  : "text-muted-foreground hover:text-foreground hover:bg-blue-500/10"
              }`}
              onClick={triggerCsvFileDialog}
              disabled={isLoading}
            >
              <FileSpreadsheet className="h-5 w-5" />
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              aria-pressed={isCsvUrlMode || selectedAttachment?.kind === "csv_url"}
              className={`p-2 cursor-pointer rounded-full transition-all duration-200 ${
                isCsvUrlMode || selectedAttachment?.kind === "csv_url"
                  ? "text-blue-500 hover:text-blue-400 hover:bg-blue-500/10"
                  : "text-muted-foreground hover:text-foreground hover:bg-blue-500/10"
              }`}
              onClick={toggleCsvUrlInput}
              disabled={isLoading}
            >
              <Link2 className="h-5 w-5" />
            </Button>
            {isLoading ? (
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="text-red-500 hover:text-red-400 hover:bg-red-500/10 p-2 cursor-pointer rounded-full transition-all duration-200"
                onClick={onCancel}
              >
                <StopCircle className="h-5 w-5" />
              </Button>
            ) : (
              <Button
                type="submit"
                variant="ghost"
                className={`${isSubmitDisabled
                  ? "text-muted-foreground"
                  : "text-blue-500 hover:text-blue-400 hover:bg-blue-500/10"
                  } p-2 cursor-pointer rounded-full transition-all duration-200 text-base`}
                disabled={isSubmitDisabled}
              >
                <Send className="h-5 w-5" />
              </Button>
            )}
          </div>
        </div>
        {isCsvUrlMode && (
          <div className="flex items-center gap-2 rounded-2xl border border-border bg-muted/60 px-3 py-2">
            <Input
              ref={csvUrlInputRef}
              value={csvUrlInput}
              onChange={(event) => setCsvUrlInput(event.target.value)}
              onKeyDown={handleCsvUrlKeyDown}
              placeholder="https://example.com/data.csv"
              className="flex-1 text-sm"
              disabled={isLoading}
            />
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={handleAttachCsvUrl}
              disabled={!canAttachCsvUrl || isLoading}
            >
              Attach
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="text-muted-foreground hover:text-foreground"
              onClick={toggleCsvUrlInput}
            >
              <X className="h-4 w-4" />
            </Button>
          </div>
        )}

        {selectedAttachment?.kind === "image" && imagePreviewUrl && (
          <div className="flex items-center gap-3 rounded-2xl border border-border bg-muted/60 px-3 py-2">
            <div className="h-12 w-12 overflow-hidden rounded-xl border border-border bg-background">
              <img
                src={imagePreviewUrl}
                alt={selectedAttachment.file.name}
                className="h-full w-full object-cover"
              />
            </div>
            <div className="flex-1 min-w-0">
              <p className="text-sm font-medium truncate">{selectedAttachment.file.name}</p>
              <p className="text-xs text-muted-foreground">
                {(selectedAttachment.file.size / 1024).toFixed(1)} KB
              </p>
            </div>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="text-muted-foreground hover:text-foreground"
              onClick={handleRemoveAttachment}
            >
              <X className="h-4 w-4" />
            </Button>
          </div>
        )}

        {selectedAttachment?.kind === "csv_file" && (
          <div className="flex items-center gap-3 rounded-2xl border border-border bg-muted/60 px-3 py-2">
            <div className="h-12 w-12 flex items-center justify-center rounded-xl border border-border bg-background">
              <FileSpreadsheet className="h-5 w-5 text-blue-500" />
            </div>
            <div className="flex-1 min-w-0">
              <p className="text-sm font-medium truncate">{selectedAttachment.file.name}</p>
              <p className="text-xs text-muted-foreground">
                {(selectedAttachment.file.size / 1024).toFixed(1)} KB
              </p>
            </div>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="text-muted-foreground hover:text-foreground"
              onClick={handleRemoveAttachment}
            >
              <X className="h-4 w-4" />
            </Button>
          </div>
        )}

        {selectedAttachment?.kind === "csv_url" && (
          <div className="flex items-center gap-3 rounded-2xl border border-border bg-muted/60 px-3 py-2">
            <div className="h-10 w-10 flex items-center justify-center rounded-lg border border-border bg-background">
              <Link2 className="h-4 w-4 text-blue-500" />
            </div>
            <div className="flex-1 min-w-0">
              <p className="text-sm font-medium truncate">{selectedAttachment.url}</p>
              <p className="text-xs text-muted-foreground">Attached from URL</p>
            </div>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="text-muted-foreground hover:text-foreground"
              onClick={handleRemoveAttachment}
            >
              <X className="h-4 w-4" />
            </Button>
          </div>
        )}
      </form>

      {/* Add disclaimer like ChatGPT */}
      <div className="text-center text-xs text-muted-foreground mt-2">
        II-Chat can make mistakes. Check important info.
      </div>
    </div>
  );
};
