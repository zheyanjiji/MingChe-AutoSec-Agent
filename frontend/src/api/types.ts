// 列表只包含概览，进入工作台后再读取完整证据。
export type Mode = "zip" | "v1" | "v2" | "multi";
export type Status = "queued" | "stopped" | "running" | "completed" | "failed";
export interface Task {
  pid: string;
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
    source?: string;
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

// 外部审计资料和整改记录。
export interface Point {
  path: string;
  line: number;
}
export interface Decision {
  name: string;
  created: string;
  reason: string;
  decision: string;
}
export interface Patch {
  id: string;
  origin: string;
  diff: string;
  regression: string;
  decisions: Decision[];
  digest: string;
}
export interface Finding extends Point {
  id: string;
  version: number;
  category: string;
  external_key: string;
  origin: string;
  verification: string;
  status: string;
  trace: Point[];
  expected: string;
  observed: string;
  located: boolean;
  has_attachment: boolean;
  reviews: Decision[];
  patches: Patch[];
}
export interface EvidenceSet {
  items: Finding[];
  verified: number;
  pending: number;
  excluded: number;
}
export interface Comparison {
  name: string;
  comparable: boolean;
  items: {
    case_id: string;
    before: boolean | null;
    after: boolean | null;
    status: string;
  }[];
}
