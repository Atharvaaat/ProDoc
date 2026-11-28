/**
 * Typed client for the ProDoc FastAPI backend.
 *
 * All calls go to same-origin `/api/v1/*` (and `/health`), which `next.config.ts` rewrites to
 * PRODOC_API_URL. Every request carries `X-Workspace-Id` (persisted in localStorage, default
 * "default"). Errors are thrown as `ApiError` carrying the backend's `{"detail": ...}` message.
 */

export const API_BASE = "/api/v1";
const WS_KEY = "prodoc.workspace";

// ---------------------------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------------------------

export type DocumentKind = "pdf" | "image" | "ebook" | "text" | "office" | "audio" | "video" | "archive";

export interface Document {
  id: string;
  filename: string;
  content_type: string;
  kind: DocumentKind | string;
  size_bytes: number;
  checksum: string;
  page_count: number | null;
  doc_type: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
  duplicate?: boolean | null;
  execution_id?: string | null;
}

export interface Paged<T> {
  items: T[];
  total: number;
}

export interface Stats {
  documents: number;
  processed: number;
  running_jobs: number;
  workflows: number;
}

export interface Health {
  status: string;
  version: string;
}

/** [x0, y0, x1, y1], top-left origin, in the page's unit. */
export type BBox = [number, number, number, number];

export interface Word {
  text: string;
  bbox: BBox;
}

export type BlockType = "paragraph" | "heading" | "table" | "image" | "line";

export interface Block {
  block_id: string;
  type: BlockType;
  text: string;
  bbox: BBox;
  confidence: number | null;
  words: Word[];
  rows: (string | null)[][] | null;
  metadata: Record<string, unknown>;
}

export interface Page {
  page_number: number;
  width: number;
  height: number;
  unit: "pt" | "px";
  needs_ocr: boolean;
  blocks: Block[];
  metadata?: { ocr?: PageOcrInfo | null; [k: string]: unknown };
}

export interface Entity {
  entity_id: string;
  type: string;
  text: string;
  page_number: number;
  block_id: string;
  bbox: BBox;
  boxes: BBox[];
  confidence: number;
  source: string;
  /** Location precision of the bbox: word | line | block | page. */
  precision?: Granularity;
}

export interface Classification {
  label: string;
  confidence: number;
  scores: Record<string, number>;
  evidence: string[];
  [k: string]: unknown;
}

export interface ProcessingRecord {
  engine_id: string;
  engine_version: string;
  provider: string;
  job_id: string | null;
  config: Record<string, unknown>;
}

export interface DocumentModel {
  document_id: string;
  file: { name: string; type: string };
  metadata: Record<string, unknown>;
  pages: Page[];
  entities: Entity[];
  classification: Classification | null;
  processing: ProcessingRecord[];
}

export interface Artifact {
  id: string;
  document_id: string;
  job_id: string | null;
  artifact_type: string;
  path: string;
  format: string;
  content_type: string;
  version: number;
  size_bytes: number;
  checksum: string;
  engine_id: string | null;
  engine_version: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
  download_url: string;
}

export interface ProviderInfo {
  name: string;
  description: string;
  available: boolean;
}

export interface JsonSchema {
  type?: string;
  properties?: Record<string, JsonSchema & { description?: string; default?: unknown }>;
  items?: JsonSchema;
  enum?: unknown[];
  description?: string;
  default?: unknown;
  [k: string]: unknown;
}

export interface EngineInfo {
  engine_id: string;
  name: string;
  version: string;
  description: string;
  input_types: string[];
  output_types: string[];
  capabilities: string[];
  providers: ProviderInfo[];
  default_provider: string | null;
  requires: string[];
  config_schema: JsonSchema;
  configurable: boolean;
}

export type JobStatus = "pending" | "running" | "completed" | "failed";

export interface Job {
  id: string;
  document_id: string;
  engine_id: string;
  engine_version: string | null;
  provider: string | null;
  config: Record<string, unknown>;
  status: JobStatus | string;
  depends_on: string[];
  attempts: number;
  max_attempts: number;
  error: string | null;
  result: ({ artifact_ids?: string[] } & Record<string, unknown>) | null;
  workflow_execution_id: string | null;
  node_id: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  /** When the current attempt was (re)queued, if the backend reports it. */
  queued_at?: string | null;
  retried_at?: string | null;
}

export interface JobResult {
  job_id: string;
  status: string;
  result: Record<string, unknown> | null;
  artifacts: Artifact[];
}

export interface WorkflowNode {
  id: string;
  engine: string;
  provider?: string | null;
  config?: Record<string, unknown>;
  depends_on?: string[];
}

export interface WorkflowDefinition {
  nodes: WorkflowNode[];
}

export interface WorkflowTemplate {
  id: string;
  name: string;
  description: string;
  definition: WorkflowDefinition;
}

export interface Workflow {
  id: string;
  name: string;
  description: string;
  definition: WorkflowDefinition;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface WorkflowIn {
  name: string;
  description?: string;
  definition: WorkflowDefinition;
}

export interface Execution {
  id: string;
  workflow_id: string;
  workflow_version: number;
  document_id: string;
  status: string;
  jobs: Job[];
  created_at: string;
}

export interface ArtifactDependencies {
  depends_on: Artifact[];
  dependents: Artifact[];
}

// ----- OCR providers & integrations -----

export type OcrCategory = "builtin" | "local" | "cloud" | "vlm";
export type Granularity = "word" | "line" | "block" | "page";

export interface SettingField {
  type: "string" | "number" | "integer" | "boolean";
  label: string;
  description?: string;
  default?: unknown;
  required?: boolean;
  secret?: boolean;
  enum?: string[];
}

export interface OcrPreset {
  id: string;
  name: string;
  description: string;
  settings: Record<string, unknown>;
}

export interface OcrProviderType {
  type: string;
  name: string;
  category: OcrCategory;
  description: string;
  granularity: Granularity;
  installed: boolean;
  install_hint: string | null;
  requires_integration: boolean;
  settings_schema: Record<string, SettingField>;
  presets: OcrPreset[];
}

export interface IntegrationTestResult {
  ok: boolean;
  message: string;
  sample_text: string | null;
  latency_ms: number | null;
  at?: string;
}

export interface Integration {
  id: string;
  provider_type: string;
  name: string;
  settings: Record<string, unknown>;
  secrets_set: string[];
  enabled: boolean;
  is_default: boolean;
  last_test: IntegrationTestResult | null;
  created_at: string;
  updated_at: string;
}

export interface IntegrationIn {
  provider_type: string;
  name: string;
  settings: Record<string, unknown>;
  /** Omitted key = keep existing secret; null = remove it. */
  secrets?: Record<string, string | null>;
  enabled?: boolean;
  is_default?: boolean;
}

/** OCR page metadata written when OCR ran on a page. */
export interface PageOcrInfo {
  provider?: string | null;
  provider_type?: string | null;
  integration_id?: string | null;
  model?: string | null;
}

export interface OcrJobConfig {
  ocr_mode?: "fallback" | "force";
  dpi?: number;
  language?: string;
  pages?: number[];
}


// ----- Modules (aggregated per processing area) -----

export type ModuleId = "ocr" | "pii" | "translation" | "vision" | "media" | "conversion";

export interface ModuleSummary {
  module: string;
  engine_ids: string[];
  documents_total: number;
  documents_processed: number;
  documents_pending: number;
  documents_unprocessed?: number;
  jobs: { pending: number; running: number; completed: number; failed: number };
  recent_jobs: Job[];
  extra: Record<string, unknown>;
}

// ----- Collections -----

export interface Collection {
  id: string;
  name: string;
  description: string;
  color?: string | null;
  document_count: number;
  created_at: string;
  updated_at: string;
  [k: string]: unknown;
}

export interface CollectionIn {
  name: string;
  description?: string;
  color?: string | null;
}

export interface CollectionAddResult {
  added: number | string[];
  already_present: number | string[];
  document_count: number;
}

// ----- Connections (storage sources) -----

export interface ConnectionProviderType {
  type: string;
  name: string;
  /** object_storage | filesystem | http */
  connection_type: string;
  description: string;
  can_browse: boolean;
  installed: boolean;
  install_hint?: string | null;
  settings_schema: Record<string, SettingField>;
  [k: string]: unknown;
}

export interface ConnectionTestResult {
  ok: boolean;
  message: string;
  latency_ms: number | null;
  at?: string;
}

export interface Connection {
  id: string;
  name: string;
  provider: string;
  connection_type: string;
  settings: Record<string, unknown>;
  secrets_set: string[];
  status: "untested" | "healthy" | "error" | string;
  last_health: ConnectionTestResult | null;
  created_at: string;
  updated_at: string;
  [k: string]: unknown;
}

export interface ConnectionIn {
  name: string;
  provider: string;
  connection_type?: string;
  settings: Record<string, unknown>;
  /** Omitted key = keep existing secret; null = remove it. */
  secrets?: Record<string, string | null>;
}

export interface RemoteObject {
  key: string;
  size: number | null;
  modified: string | null;
}

export interface BrowseResult {
  prefix: string;
  objects: RemoteObject[];
  /** "Folders" directly under the prefix (derived from keys when the backend doesn't send them). */
  prefixes: string[];
  truncated: boolean;
}

export interface SyncJob {
  id: string;
  connection_id: string;
  mode: string;
  /** running | completed | partial | failed */
  status: string;
  params: Record<string, unknown>;
  objects_seen: number;
  imported_count: number;
  duplicate_count: number;
  skipped_count: number;
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface ImportResult {
  sync_job: SyncJob | null;
  imported: Document[];
  duplicates: { key: string; document: Document }[];
  skipped: { key: string; reason: string }[];
}

// ----- Artifacts search & storage -----

export type ArtifactRow = Artifact & { document_filename?: string | null; filename?: string | null };

export interface ArtifactQuery {
  document_id?: string;
  artifact_type?: string;
  engine_id?: string;
  format?: string;
  q?: string;
  limit?: number;
  offset?: number;
}

export interface UsageBucket {
  count: number;
  bytes: number;
  artifact_type?: string;
  engine_id?: string | null;
  [k: string]: unknown;
}

export interface StorageUsage {
  total_bytes: number;
  artifact_bytes?: number;
  artifact_count: number;
  document_count: number;
  originals_bytes: number;
  by_artifact_type: UsageBucket[];
  by_engine: UsageBucket[];
}

// ----- API keys -----

export interface ApiKey {
  id: string;
  name: string;
  prefix: string | null;
  scopes: string[] | null;
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
  active: boolean;
}

export type ApiKeyCreated = ApiKey & { secret: string };

// ---------------------------------------------------------------------------------------------
// Core request helper
// ---------------------------------------------------------------------------------------------

export class ApiError extends Error {
  status: number;
  detail: unknown;
  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

export function getWorkspaceId(): string {
  if (typeof window === "undefined") return "default";
  return window.localStorage.getItem(WS_KEY) || "default";
}

export function setWorkspaceId(id: string) {
  window.localStorage.setItem(WS_KEY, id.trim() || "default");
}

function detailToMessage(detail: unknown, fallback: string): string {
  if (typeof detail === "string") return detail;
  // FastAPI validation errors: [{loc, msg, type}, ...]
  if (Array.isArray(detail)) {
    return detail
      .map((d) => (d && typeof d === "object" && "msg" in d ? `${(d as { loc?: unknown[] }).loc?.slice(1).join(".") ?? ""} ${(d as { msg: string }).msg}`.trim() : String(d)))
      .join("; ");
  }
  if (detail != null) return JSON.stringify(detail);
  return fallback;
}

type Query = Record<string, string | number | boolean | null | undefined>;

function withQuery(path: string, query?: Query): string {
  if (!query) return path;
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) {
    if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
  }
  const s = qs.toString();
  return s ? `${path}?${s}` : path;
}

async function raw(path: string, init: RequestInit = {}, query?: Query): Promise<Response> {
  const headers = new Headers(init.headers);
  headers.set("X-Workspace-Id", getWorkspaceId());
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const url = path.startsWith("/health") || path.startsWith("http") || path.startsWith(API_BASE) ? path : `${API_BASE}${path}`;
  const res = await fetch(withQuery(url, query), { ...init, headers, cache: "no-store" });
  if (!res.ok) {
    let detail: unknown = undefined;
    try {
      const body = await res.json();
      detail = body?.detail ?? body;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, detailToMessage(detail, `${res.status} ${res.statusText}`), detail);
  }
  return res;
}

async function json<T>(path: string, init: RequestInit = {}, query?: Query): Promise<T> {
  const res = await raw(path, init, query);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

const post = <T>(path: string, body?: unknown) =>
  json<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });
const put = <T>(path: string, body: unknown) => json<T>(path, { method: "PUT", body: JSON.stringify(body) });
const del = (path: string) => json<void>(path, { method: "DELETE" });

// ---------------------------------------------------------------------------------------------
// Endpoints
// ---------------------------------------------------------------------------------------------

export const api = {
  health: () => json<Health>("/health"),
  stats: () => json<Stats>("/stats"),

  // Documents
  uploadDocument: (file: File, template?: string, collectionId?: string) => {
    const fd = new FormData();
    fd.append("file", file);
    if (template) fd.append("template", template);
    if (collectionId) fd.append("collection_id", collectionId);
    return json<Document>("/documents", { method: "POST", body: fd });
  },
  listDocuments: (limit = 50, offset = 0, q: { collection_id?: string } = {}) =>
    json<Paged<Document>>("/documents", {}, { limit, offset, ...q }),
  importUrl: (body: { url: string; template?: string; collection_id?: string }) => post<Document>("/documents/import-url", body),
  getDocument: (id: string) => json<Document>(`/documents/${id}`),
  deleteDocument: (id: string) => del(`/documents/${id}`),
  previewUrl: (id: string, page = 1, zoom = 2) => withQuery(`${API_BASE}/documents/${id}/preview`, { page, zoom }),
  contentUrl: (id: string) => `${API_BASE}/documents/${id}/content`,
  /** Returns null when the document has no model yet (404). */
  getDocumentModel: async (id: string): Promise<DocumentModel | null> => {
    try {
      return await json<DocumentModel>(`/documents/${id}/model`);
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) return null;
      throw e;
    }
  },
  documentArtifacts: (id: string) => json<Artifact[]>(`/documents/${id}/artifacts`),

  // Engines & processing
  listEngines: () => json<EngineInfo[]>("/engines"),
  process: (engineId: string, body: { document_id: string; provider?: string | null; config?: Record<string, unknown> }) =>
    post<Job>(`/process/${engineId}`, body),

  // Jobs
  listJobs: (q: { document_id?: string; status?: string; limit?: number } = {}) =>
    json<Paged<Job>>("/jobs", {}, { limit: 100, ...q }),
  getJob: (id: string) => json<Job>(`/jobs/${id}`),
  jobResult: (id: string) => json<JobResult>(`/jobs/${id}/result`),
  retryJob: (id: string) => post<Job>(`/jobs/${id}/retry`),

  // Artifacts
  listArtifacts: (documentId?: string) => json<Artifact[]>("/artifacts", {}, { document_id: documentId }),
  getArtifact: (id: string) => json<Artifact>(`/artifacts/${id}`),
  deleteArtifact: (id: string) => del(`/artifacts/${id}`),
  artifactDependencies: (id: string) => json<ArtifactDependencies>(`/artifacts/${id}/dependencies`),
  artifactDownloadUrl: (a: Pick<Artifact, "id" | "download_url">) => a.download_url || `${API_BASE}/artifacts/${a.id}/download`,

  // Workflows
  listTemplates: () => json<WorkflowTemplate[]>("/workflows/templates"),
  listWorkflows: () => json<Workflow[]>("/workflows"),
  getWorkflow: (id: string) => json<Workflow>(`/workflows/${id}`),
  createWorkflow: (body: WorkflowIn) => post<Workflow>("/workflows", body),
  updateWorkflow: (id: string, body: WorkflowIn) => put<Workflow>(`/workflows/${id}`, body),
  executeWorkflow: (id: string, documentIds: string[]) =>
    post<Execution[]>(`/workflows/${id}/execute`, { document_ids: documentIds }),
  workflowExecutions: (id: string) => json<Execution[]>(`/workflows/${id}/executions`),
  getExecution: (id: string) => json<Execution>(`/executions/${id}`),
  executionArtifacts: (id: string) => json<Artifact[]>(`/executions/${id}/artifacts`),

  // OCR providers & integrations
  listOcrProviders: () => json<OcrProviderType[]>("/ocr/providers"),
  listIntegrations: () => json<Integration[]>("/integrations"),
  getIntegration: (id: string) => json<Integration>(`/integrations/${id}`),
  createIntegration: (body: IntegrationIn) => post<Integration>("/integrations", body),
  updateIntegration: (id: string, body: IntegrationIn) => put<Integration>(`/integrations/${id}`, body),
  deleteIntegration: (id: string) => del(`/integrations/${id}`),
  testIntegration: (id: string) => post<IntegrationTestResult>(`/integrations/${id}/test`),

  // Modules
  moduleSummary: (module: string) => json<ModuleSummary>(`/modules/${module}`),

  // Collections
  listCollections: async (q: { document_id?: string } = {}) => asList<Collection>(await json<unknown>("/collections", {}, q)),
  getCollection: (id: string) => json<Collection>(`/collections/${id}`),
  createCollection: (body: CollectionIn) => post<Collection>("/collections", body),
  updateCollection: (id: string, body: CollectionIn) => put<Collection>(`/collections/${id}`, body),
  deleteCollection: (id: string) => del(`/collections/${id}`),
  addToCollection: (id: string, documentIds: string[]) =>
    post<CollectionAddResult>(`/collections/${id}/documents`, { document_ids: documentIds }),
  removeFromCollection: (id: string, documentId: string) => del(`/collections/${id}/documents/${documentId}`),
  collectionDocuments: (id: string, limit = 50, offset = 0) =>
    json<Paged<Document>>(`/collections/${id}/documents`, {}, { limit, offset }),

  // Connections
  listConnectionProviders: async () => asList<ConnectionProviderType>(await json<unknown>("/connections/providers")),
  listConnections: async () => asList<Connection>(await json<unknown>("/connections")),
  getConnection: (id: string) => json<Connection>(`/connections/${id}`),
  createConnection: (body: ConnectionIn) => post<Connection>("/connections", body),
  updateConnection: (id: string, body: ConnectionIn) => put<Connection>(`/connections/${id}`, body),
  deleteConnection: (id: string) => del(`/connections/${id}`),
  testConnection: (id: string) => post<ConnectionTestResult>(`/connections/${id}/test`),
  browseConnection: async (id: string, prefix = "", limit = 200): Promise<BrowseResult> =>
    normalizeBrowse(await json<unknown>(`/connections/${id}/browse`, {}, { prefix, limit }), prefix),
  importFromConnection: async (
    id: string,
    body: { keys?: string[]; prefix?: string; template?: string; collection_id?: string; limit?: number },
  ): Promise<ImportResult> => {
    const r = (await post<Partial<ImportResult>>(`/connections/${id}/import`, body)) ?? {};
    return { sync_job: r.sync_job ?? null, imported: r.imported ?? [], duplicates: r.duplicates ?? [], skipped: r.skipped ?? [] };
  },
  connectionSyncJobs: async (id: string) => asList<SyncJob>(await json<unknown>(`/connections/${id}/sync-jobs`)),

  // Artifact search & storage
  searchArtifacts: (q: ArtifactQuery = {}) =>
    json<Paged<ArtifactRow>>("/artifacts/search", {}, { limit: 50, ...q } as Query),
  storageUsage: () => json<StorageUsage>("/storage/usage"),

  // API keys
  listApiKeys: async () => asList<ApiKey>(await json<unknown>("/api-keys")),
  createApiKey: (body: { name: string; scopes?: string[] }) => post<ApiKeyCreated>("/api-keys", body),
  revokeApiKey: (id: string) => del(`/api-keys/${id}`),

  /** Fetch a binary resource with the workspace header (for <img> / downloads). */
  blob: async (url: string): Promise<Blob> => (await raw(url)).blob(),
};

/** Download a URL via fetch (so the workspace header is sent) and save it with a filename. */
export async function downloadFile(url: string, filename: string) {
  const blob = await api.blob(url);
  const href = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = href;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(href), 10_000);
}

/** Accept either a bare array or a `{items: [...]}` page from list endpoints. */
function asList<T>(v: unknown): T[] {
  if (Array.isArray(v)) return v as T[];
  if (v && typeof v === "object") {
    const o = v as Record<string, unknown>;
    for (const k of ["items", "results", "data", "objects"]) if (Array.isArray(o[k])) return o[k] as T[];
  }
  return [];
}

function normalizeBrowse(v: unknown, prefix: string): BrowseResult {
  const o = (v && typeof v === "object" && !Array.isArray(v) ? v : {}) as Record<string, unknown>;
  const raw = asList<Record<string, unknown>>(Array.isArray(v) ? v : (o.objects ?? o.items ?? []));
  const objects: RemoteObject[] = raw.map((x) => ({
    key: String(x.key ?? x.name ?? x.path ?? ""),
    size: typeof x.size === "number" ? x.size : typeof x.size_bytes === "number" ? x.size_bytes : null,
    modified: (x.modified ?? x.last_modified ?? x.modified_at ?? null) as string | null,
  }));
  const sent = (o.prefixes ?? o.common_prefixes ?? o.folders) as unknown;
  let prefixes = Array.isArray(sent) ? sent.map((p) => (typeof p === "string" ? p : String((p as { prefix?: string }).prefix ?? ""))) : [];
  // Keys deeper than one level become folders when the backend lists recursively.
  const files: RemoteObject[] = [];
  const derived = new Set(prefixes);
  for (const ob of objects) {
    const rest = ob.key.startsWith(prefix) ? ob.key.slice(prefix.length) : ob.key;
    const slash = rest.indexOf("/");
    if (slash >= 0 && slash < rest.length - 1) derived.add(prefix + rest.slice(0, slash + 1));
    else if (!rest.endsWith("/") || rest === "") files.push(ob);
    else derived.add(ob.key);
  }
  prefixes = [...derived].filter((p) => p && p !== prefix).sort();
  return { prefix: typeof o.prefix === "string" ? o.prefix : prefix, objects: files, prefixes, truncated: !!o.truncated };
}

/**
 * True when an endpoint isn't deployed on this backend: FastAPI's bare route 404 ("Not Found"),
 * 405 (path matched another route's method) or 501. Pass `any404` for paths like
 * `/artifacts/search` that would otherwise be captured by `/artifacts/{id}`.
 */
export function isUnavailable(e: unknown, any404 = false): boolean {
  if (!(e instanceof ApiError)) return false;
  if (e.status === 501 || e.status === 405) return true;
  return e.status === 404 && (any404 || e.detail === "Not Found" || e.detail === undefined);
}

export const isActive = (status: string) => status === "pending" || status === "running";

export function errorMessage(e: unknown): string {
  if (e instanceof Error) return e.message;
  return String(e);
}
