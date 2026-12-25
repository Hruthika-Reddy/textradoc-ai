import { AlertCircleIcon, CheckCircle2Icon, Loader2Icon } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import type { DocumentStatus } from "@/types/api";

const LABELS: Record<DocumentStatus, string> = {
  queued: "Queued",
  parsing: "Parsing",
  ocr: "OCR",
  chunking: "Chunking",
  embedding: "Embedding",
  ready: "Ready",
  failed: "Failed",
};

export function StatusChip({ status, progress }: { status: DocumentStatus; progress?: number }) {
  if (status === "ready")
    return (
      <Badge variant="success">
        <CheckCircle2Icon /> Ready
      </Badge>
    );
  if (status === "failed")
    return (
      <Badge variant="destructive">
        <AlertCircleIcon /> Failed
      </Badge>
    );
  return (
    <Badge variant={status === "queued" ? "secondary" : "default"}>
      <Loader2Icon className="animate-spin" />
      {LABELS[status]}
      {progress !== undefined && progress > 0 && <span className="tabular-nums">{progress}%</span>}
    </Badge>
  );
}
