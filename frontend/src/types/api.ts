/** Types mirroring the backend's Pydantic schemas (app/schemas). */

export type Role = "owner" | "editor" | "viewer";
export type DocumentStatus = "queued" | "parsing" | "ocr" | "chunking" | "embedding" | "ready" | "failed";
export type FileType = "pdf" | "docx" | "pptx" | "txt" | "md" | "csv" | "url";

export interface User {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: "bearer";
  expires_at: string;
  user: User;
}

export interface Workspace {
  id: string;
  name: string;
  description: string | null;
  role: Role;
  created_at: string;
}

export interface DocumentItem {
  id: string;
  workspace_id: string;
  title: string;
  original_filename: string | null;
  source_url: string | null;
  file_type: FileType;
  mime_type: string;
  size_bytes: number;
  status: DocumentStatus;
  progress: number;
  error_message: string | null;
  language: string | null;
  page_count: number | null;
  warnings: string[];
  created_at: string;
  updated_at: string;
  processed_at: string | null;
}

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface UploadResult {
  document: DocumentItem;
  duplicate: boolean;
}

export interface DocumentStatusEvent {
  workspace_id: string;
  document_id: string;
  status: DocumentStatus;
  progress: number;
  error: string | null;
}

export interface BBox {
  page: number;
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export interface Citation {
  index: number;
  chunk_id: string;
  chunk_ids: string[];
  document_id: string;
  document_title: string;
  file_type: FileType;
  page: number | null;
  page_end: number | null;
  heading_path: string[];
  chunk_type: string;
  bboxes: BBox[];
  snippet: string;
  score: number;
}

export interface Thread {
  id: string;
  workspace_id: string;
  title: string;
  created_at: string;
  updated_at: string;
  last_message_at: string | null;
}

export interface Message {
  id: string;
  thread_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  citations: Citation[];
  language: string | null;
  groundedness_score: number | null;
  unsupported_claims: string[];
  not_found: boolean;
  suggestions: string[];
  model: string | null;
  provider: string | null;
  latency_ms: number | null;
  tokens_in: number | null;
  tokens_out: number | null;
  /** How the question was answered (null for user messages and older answers). */
  route: Route | null;
  route_details: Record<string, unknown>;
  /** Replayed from the semantic answer cache. */
  cached: boolean;
  /** The current user's rating of this answer. */
  feedback: FeedbackItem | null;
  created_at: string;
}

export interface FeedbackItem {
  rating: 1 | -1;
  comment: string | null;
  updated_at: string;
}

export interface Member {
  user_id: string;
  email: string;
  full_name: string;
  role: Role;
  joined_at: string;
  is_you: boolean;
}

export interface Invitation {
  id: string;
  email: string;
  role: Role;
  expires_at: string;
  created_at: string;
}

export interface InviteResult {
  status: "added" | "invited";
  member: Member | null;
  invitation: Invitation | null;
  /** Shown once: lets the owner pass the link on when no email went out. */
  invite_url: string | null;
  email_sent: boolean;
}

export interface InvitationPreview {
  workspace_name: string;
  role: Role;
  email: string;
  expires_at: string;
}

export interface Note {
  id: string;
  workspace_id: string;
  message_id: string | null;
  question: string;
  answer: string;
  citations: Citation[];
  note: string | null;
  created_by_id: string | null;
  created_by_name: string | null;
  created_at: string;
  updated_at: string;
}

export type Route = "rag" | "summary" | "compare" | "table" | "multi_hop";

export interface Transcript {
  text: string;
  language: string;
  language_probability: number;
  duration_seconds: number;
}

export type InsightKind =
  | "summary"
  | "topics"
  | "entities"
  | "suggested_questions"
  | "flashcards"
  | "quiz"
  | "glossary"
  | "mind_map";
export type StudyKind = "flashcards" | "quiz" | "glossary" | "mind_map";

export interface InsightContentMap {
  summary: { summary: string };
  topics: { topics: { name: string; description: string }[] };
  entities: { entities: { name: string; type: string }[] };
  suggested_questions: { questions: string[] };
  flashcards: { cards: { front: string; back: string }[] };
  quiz: { questions: { question: string; options: string[]; answer_index: number; explanation: string }[] };
  glossary: { terms: { term: string; definition: string }[] };
  mind_map: { root: MindMapNode };
}

export interface MindMapNode {
  title: string;
  children: MindMapNode[];
}

export interface Insight {
  id: string;
  document_id: string;
  kind: InsightKind;
  language: string;
  content: Record<string, unknown>;
  model: string | null;
  updated_at: string;
}

export interface InsightList {
  items: Insight[];
  /** The automatic overview is still being generated. */
  generating: boolean;
}

export interface SearchFilters {
  document_ids?: string[];
  file_types?: FileType[];
  uploaded_from?: string | null;
  uploaded_to?: string | null;
}

export interface ApiErrorBody {
  error: { code: string; message: string; details?: unknown; request_id?: string | null };
}

// --- Exam prep and progress ------------------------------------------------------------
export type Difficulty = "easy" | "medium" | "hard" | "mixed";

export interface PracticeTestCreate {
  document_ids: string[];
  question_count: 5 | 10 | 15 | 20;
  difficulty: Difficulty;
  time_limit_minutes: number | null;
}

export interface PracticeQuestion {
  question: string;
  options: string[];
  topic: string;
  document_title: string;
}

export interface PracticeTest {
  id: string;
  title: string;
  document_ids: string[];
  difficulty: Difficulty;
  language: string;
  time_limit_minutes: number | null;
  questions: PracticeQuestion[];
  created_at: string;
}

export interface PracticeTestSummary {
  id: string;
  title: string;
  question_count: number;
  difficulty: Difficulty;
  time_limit_minutes: number | null;
  created_at: string;
  attempts: number;
  best_percent: number | null;
  last_percent: number | null;
}

export interface ReviewedQuestion extends PracticeQuestion {
  answer_index: number;
  chosen_index: number | null;
  is_correct: boolean;
  explanation: string;
}

export interface TopicScore {
  topic: string;
  correct: number;
  total: number;
}

export interface AttemptResult {
  id: string;
  test_id: string;
  title: string;
  correct: number;
  total: number;
  percent: number;
  duration_seconds: number | null;
  created_at: string;
  questions: ReviewedQuestion[];
  topics: TopicScore[];
}

export interface FlashcardReview {
  front: string;
  known: boolean;
}

export interface TopicProgress extends TopicScore {
  percent: number;
}

export interface ProgressOverview {
  tests_taken: number;
  average_percent: number | null;
  best_percent: number | null;
  questions_answered: number;
  history: { attempt_id: string; test_id: string; title: string; percent: number; created_at: string }[];
  weak_topics: TopicProgress[];
  strong_topics: TopicProgress[];
  flashcards_known: number;
  flashcards_learning: number;
  flashcards: { document_id: string; title: string; known: number; learning: number }[];
  study_days: string[];
  streak_days: number;
}
