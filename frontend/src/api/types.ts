// 列表只包含概览，进入工作台后再读取完整证据。
export type Mode = "zip" | "v1" | "v2" | "multi";
export type Status = "queued" | "stopped" | "running" | "completed" | "failed";
export interface Task {
  id: string;
  name: string;
  created: string;
  status: Status;
}
export interface Overview extends Task {
  project: string;
  stacks: string[];
  files: number;
  pending: number;
  source: string;
}
export interface Manifest {
  path: string;
  language: string;
  frameworks: string[];
  runtime: string;
  dependencies: number;
}
export interface Rule {
  title: string;
  path: string;
  evidence: string;
  ok: boolean;
  advice: string;
}
export interface Detail extends Task {
  can_stop: boolean;
  stop_requested: number;
  commit_id?: string;
  kept: number;
  revision_id: string;
  message: string;
  checks: Record<string, boolean> | null;
  summary: null | {
    files: number;
    workflow?: { pending: number; notes: Record<string, string> };
    skipped?: string;
    digest: string;
    manifests: Manifest[];
    matches?: {
      path: string;
      rule: string;
      language: string;
      status: string;
      version?: string;
      image?: string;
      image_id?: string;
    }[];
    warnings: string[];
    languages: Record<string, number>;
    policy?: Rule[];
    timeout?: number;
  };
}
export interface Entry {
  id: number;
  stage: string;
  at: string;
  message: string;
}
export interface Settings {
  runtimes: Record<string, Record<string, string>>;
  repositories: string[];
  timeout: number;
  image: string;
  limit: number;
  version: string;
}
