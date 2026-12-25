/** Client-side checks that mirror the backend's upload limits. */
export const ACCEPTED_EXTENSIONS = [".pdf", ".docx", ".pptx", ".txt", ".md", ".markdown", ".csv"];
export const MAX_FILE_MB = 50;
export const MAX_FILES = 20;

export interface Rejected {
  name: string;
  reason: string;
}

export function partitionFiles(files: File[]): { accepted: File[]; rejected: Rejected[] } {
  const accepted: File[] = [];
  const rejected: Rejected[] = [];
  for (const file of files) {
    const dot = file.name.lastIndexOf(".");
    const ext = dot >= 0 ? file.name.slice(dot).toLowerCase() : "";
    if (!ACCEPTED_EXTENSIONS.includes(ext)) rejected.push({ name: file.name, reason: "unsupported file type" });
    else if (file.size > MAX_FILE_MB * 1024 * 1024) rejected.push({ name: file.name, reason: `larger than ${MAX_FILE_MB} MB` });
    else if (file.size === 0) rejected.push({ name: file.name, reason: "empty file" });
    else if (accepted.length >= MAX_FILES) rejected.push({ name: file.name, reason: `more than ${MAX_FILES} files at once` });
    else accepted.push(file);
  }
  return { accepted, rejected };
}
