import { Image as ImageIcon, Send, StopCircle, X } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { useEffect, useRef, useState } from "react";

// Updated InputFormProps
interface InputFormProps {
  onSubmit: (params: { inputValue: string; attachment?: File | null }) => void;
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
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    return () => {
      if (previewUrl) {
        URL.revokeObjectURL(previewUrl);
      }
    };
  }, [previewUrl]);

  const handleInternalSubmit = (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!internalInputValue.trim()) return;
    onSubmit({ inputValue: internalInputValue, attachment: selectedFile });
    setInternalInputValue("");
    setSelectedFile(null);
    if (previewUrl) {
      URL.revokeObjectURL(previewUrl);
      setPreviewUrl(null);
    }
  };

  const handleInternalKeyDown = (
    e: React.KeyboardEvent<HTMLTextAreaElement>
  ) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleInternalSubmit();
    }
  };

  const handleFileChange = (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) {
      return;
    }

    if (previewUrl) {
      URL.revokeObjectURL(previewUrl);
    }

    setSelectedFile(file);
    const objectUrl = URL.createObjectURL(file);
    setPreviewUrl(objectUrl);

    // Allow selecting the same file again later
    event.target.value = "";
  };

  const handleRemoveFile = () => {
    setSelectedFile(null);
    if (previewUrl) {
      URL.revokeObjectURL(previewUrl);
      setPreviewUrl(null);
    }
  };

  const triggerFileDialog = () => {
    if (!isLoading) {
      fileInputRef.current?.click();
    }
  };

  const isSubmitDisabled = !internalInputValue.trim() || isLoading;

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
              ref={fileInputRef}
              className="hidden"
              onChange={handleFileChange}
            />
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="text-muted-foreground hover:text-foreground hover:bg-blue-500/10 p-2 cursor-pointer rounded-full transition-all duration-200"
              onClick={triggerFileDialog}
              disabled={isLoading}
            >
              <ImageIcon className="h-5 w-5" />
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
        {previewUrl && selectedFile && (
          <div className="flex items-center gap-3 rounded-2xl border border-border bg-muted/60 px-3 py-2">
            <div className="h-12 w-12 overflow-hidden rounded-xl border border-border bg-background">
              <img
                src={previewUrl}
                alt={selectedFile.name}
                className="h-full w-full object-cover"
              />
            </div>
            <div className="flex-1 min-w-0">
              <p className="text-sm font-medium truncate">{selectedFile.name}</p>
              <p className="text-xs text-muted-foreground">{(selectedFile.size / 1024).toFixed(1)} KB</p>
            </div>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="text-muted-foreground hover:text-foreground"
              onClick={handleRemoveFile}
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
