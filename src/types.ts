export interface Project {
  id: string;
  name: string;
  question: string;
  demo: boolean;
  created: number;
}
export interface Paper {
  id: string;
  project_id: string;
  title: string;
  authors: string[];
  year: number;
  source: string;
  url: string;
  doi: string;
  status: string;
  pages: number;
  filename: string;
  created: number;
}
export interface SearchPaper {
  external_id: string;
  title: string;
  authors: string[];
  year: number;
  source: string;
  url: string;
  doi: string;
  abstract: string;
}
export interface Artifact {
  id: string;
  kind: string;
  body: Record<string, unknown>;
  created: number;
  run_id?: string;
  supersedes?: string;
  superseded?: boolean;
  needs_revalidation?: boolean;
  decision?: string;
}
export interface Run {
  id: string;
  objective: string;
  status: string;
  stage: string;
  created: number;
  error: string;
  usage: { calls: number; strong_calls: number; tokens: number };
  budget: {
    max_calls: number;
    max_strong_calls: number;
    max_tokens: number;
    deadline_seconds: number;
  };
}
export interface RunEvent {
  id: number;
  run_id: string;
  kind: string;
  message: string;
  created: number;
  data: Record<string, unknown>;
}
export interface Snapshot {
  project: Project;
  documents: Paper[];
  claims: Artifact[];
  gaps: Artifact[];
  reviews: Artifact[];
  reports: Artifact[];
  experiments: Artifact[];
  resources: Artifact[];
  updates: Artifact[];
  runs: Run[];
}
export interface Evidence {
  id: string;
  text: string;
  page: number;
  start: number;
  end: number;
  document_id: string;
  document?: Paper;
  [key: string]: unknown;
}
export const text = (value: unknown, fallback = ""): string =>
  typeof value === "string" ? value : fallback;
export const strings = (value: unknown): string[] =>
  Array.isArray(value)
    ? value.filter((item): item is string => typeof item === "string")
    : [];
export const objects = (value: unknown): Record<string, unknown>[] =>
  Array.isArray(value)
    ? value.filter(
        (item): item is Record<string, unknown> =>
          item !== null && typeof item === "object",
      )
    : [];
