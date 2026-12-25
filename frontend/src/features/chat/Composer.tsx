import { useQuery } from "@tanstack/react-query";
import { FilterIcon, Loader2Icon, MicIcon, SendIcon, SquareIcon, XIcon } from "lucide-react";
import { forwardRef, type KeyboardEvent, useCallback, useImperativeHandle, useRef, useState } from "react";
import { toast } from "sonner";

import { errorMessage } from "@/api/client";
import { documentApi, voiceApi } from "@/api/endpoints";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Textarea } from "@/components/ui/input";
import { Tooltip } from "@/components/ui/tooltip";
import { documentsKey } from "@/hooks/useDocumentEvents";
import { recordingSupported, useRecorder } from "@/hooks/useRecorder";
import { useShortcut } from "@/hooks/useShortcut";

export interface ComposerHandle {
  focus: () => void;
}

interface Props {
  workspaceId: string;
  streaming: boolean;
  documentIds: string[];
  onDocumentIdsChange: (ids: string[]) => void;
  onSend: (question: string) => void;
  onStop: () => void;
}

export const Composer = forwardRef<ComposerHandle, Props>(function Composer(
  { workspaceId, streaming, documentIds, onDocumentIdsChange, onSend, onStop },
  ref,
) {
  const [text, setText] = useState("");
  const textarea = useRef<HTMLTextAreaElement>(null);
  useImperativeHandle(ref, () => ({ focus: () => textarea.current?.focus() }));
  useShortcut("/", () => textarea.current?.focus());
  const [transcribing, setTranscribing] = useState(false);

  const transcribe = useCallback(
    async (audio: Blob | null) => {
      if (!audio) return;
      setTranscribing(true);
      try {
        const result = await voiceApi.transcribe(audio);
        if (!result.text.trim()) toast.info("No speech was recognised. Try again a little closer to the microphone.");
        else setText((prev) => (prev.trim() ? `${prev.trimEnd()} ${result.text}` : result.text));
        textarea.current?.focus();
      } catch (error) {
        toast.error(errorMessage(error));
      } finally {
        setTranscribing(false);
      }
    },
    [],
  );
  const recorder = useRecorder((audio) => void transcribe(audio));

  const toggleRecording = async () => {
    if (recorder.recording) {
      void transcribe(await recorder.stop());
      return;
    }
    try {
      await recorder.start();
    } catch {
      toast.error("Microphone access was blocked. Allow it in your browser's site settings to dictate questions.");
    }
  };

  const ready = useQuery({
    queryKey: [...documentsKey(workspaceId), { status: "ready", limit: 100 }],
    queryFn: () => documentApi.list(workspaceId, { status: "ready", limit: 100 }),
  });
  const docs = ready.data?.items ?? [];
  const selected = docs.filter((d) => documentIds.includes(d.id));

  const send = () => {
    const question = text.trim();
    if (!question || streaming) return;
    onSend(question);
    setText("");
  };

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      send();
    } else if (event.key === "Escape" && streaming) {
      onStop();
    }
  };

  const toggle = (id: string) =>
    onDocumentIdsChange(documentIds.includes(id) ? documentIds.filter((d) => d !== id) : [...documentIds, id]);

  return (
    <div className="mx-auto w-full max-w-3xl px-4 pb-4">
      {selected.length > 0 && (
        <div className="mb-2 flex flex-wrap gap-1.5">
          {selected.map((d) => (
            <span key={d.id} className="flex items-center gap-1 rounded-full bg-accent py-0.5 pr-1 pl-2.5 text-xs">
              <span className="max-w-48 truncate">{d.title}</span>
              <button type="button" aria-label={`Stop limiting to ${d.title}`} onClick={() => toggle(d.id)} className="rounded-full p-0.5 hover:bg-background">
                <XIcon className="size-3" />
              </button>
            </span>
          ))}
        </div>
      )}
      <div className="flex items-end gap-2 rounded-2xl border bg-card p-2 shadow-sm focus-within:ring-2 focus-within:ring-ring/40">
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="ghost" size="icon" aria-label="Limit to documents" className={documentIds.length ? "text-primary" : undefined}>
              <FilterIcon />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" className="max-h-80 w-72 overflow-y-auto">
            <DropdownMenuLabel>Search only in…</DropdownMenuLabel>
            {docs.length === 0 && <p className="px-2 py-1.5 text-sm text-muted-foreground">No ready documents.</p>}
            {docs.map((d) => (
              <DropdownMenuItem key={d.id} onSelect={(e) => { e.preventDefault(); toggle(d.id); }}>
                <input type="checkbox" readOnly checked={documentIds.includes(d.id)} className="accent-primary" tabIndex={-1} />
                <span className="truncate">{d.title}</span>
              </DropdownMenuItem>
            ))}
            {documentIds.length > 0 && (
              <DropdownMenuItem onSelect={() => onDocumentIdsChange([])} className="text-muted-foreground">
                Search all documents
              </DropdownMenuItem>
            )}
          </DropdownMenuContent>
        </DropdownMenu>
        <Textarea
          ref={textarea}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={onKeyDown}
          rows={1}
          maxLength={2000}
          placeholder={transcribing ? "Transcribing…" : "Ask a question… (Enter to send, Shift+Enter for a new line)"}
          aria-label="Question"
          className="max-h-48 min-h-9 flex-1 resize-none border-0 bg-transparent px-1 py-2 shadow-none [field-sizing:content] focus-visible:ring-0"
        />
        {recordingSupported() && (
          <div className="flex items-center gap-1">
            {recorder.recording && (
              <>
                <span className="flex items-center gap-1.5 text-xs text-destructive tabular-nums" aria-live="polite">
                  <span className="size-2 animate-pulse rounded-full bg-destructive" />
                  {Math.floor(recorder.seconds / 60)}:{String(recorder.seconds % 60).padStart(2, "0")}
                </span>
                <Button variant="ghost" size="icon-sm" aria-label="Cancel recording" onClick={recorder.cancel}>
                  <XIcon />
                </Button>
              </>
            )}
            <Tooltip content={recorder.recording ? "Stop and transcribe" : "Dictate a question"}>
              <Button
                variant={recorder.recording ? "destructive" : "ghost"}
                size="icon"
                aria-label={recorder.recording ? "Stop recording" : "Dictate a question"}
                aria-pressed={recorder.recording}
                disabled={transcribing || streaming}
                onClick={() => void toggleRecording()}
              >
                {transcribing ? <Loader2Icon className="animate-spin" /> : recorder.recording ? <SquareIcon className="fill-current" /> : <MicIcon />}
              </Button>
            </Tooltip>
          </div>
        )}
        {streaming ? (
          <Button size="icon" variant="secondary" aria-label="Stop answering" onClick={onStop}>
            <SquareIcon className="fill-current" />
          </Button>
        ) : (
          <Button size="icon" aria-label="Send" onClick={send} disabled={!text.trim()}>
            <SendIcon />
          </Button>
        )}
      </div>
      <p className="mt-2 text-center text-xs text-muted-foreground">
        AI-generated answers can be wrong. Check the cited sources for important information.
      </p>
    </div>
  );
});
