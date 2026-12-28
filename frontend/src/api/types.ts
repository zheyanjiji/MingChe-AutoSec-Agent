// 列表只包含概览，进入工作台后再读取完整证据。
export type Mode = "zip" | "v1" | "v2" | "multi";
export type Status = "running" | "completed" | "failed";
export interface Task {
  id: string;
  name: string;
  created: string;
  status: Status;
}
export interface Overview extends Task {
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
  message: string;
  checks: Record<string, boolean> | null;
  summary: null | {
    files: number;
    digest: string;
    manifests: Manifest[];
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
  timeout: number;
  image: string;
  limit: number;
  version: string;
}
