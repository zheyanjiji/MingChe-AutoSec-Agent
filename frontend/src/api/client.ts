import { ref } from "vue";
export interface Account {
  name: string;
  role: string;
  id: string;
  csrf: string;
}
export interface Project {
  id: string;
  name: string;
  role: string;
}
export const account = ref<Account>();
import type { Mode, Overview, Detail, Settings } from "./types";

export const base = "/api/v1";
export const labels = {
  queued: "排队中",
  stopped: "已停止",
  running: "进行中",
  completed: "已完成",
  failed: "执行失败",
};

/** 将接口错误统一转换为可展示的消息。 */
export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (account.value && init?.method)
    headers.set("X-CSRF-Token", account.value.csrf);
  const res = await fetch(base + path, { ...init, headers });
  if (res.status === 401) account.value = undefined;
  if (res.status === 204) return undefined as T;
  const body = await res.json();
  if (!res.ok)
    throw Error(
      typeof body.detail === "string" ? body.detail : "请求参数不符合要求",
    );
  return body;
}

/** 加载最近五十条任务。 */
export function history() {
  return request<Overview[]>("/runs");
}
/** 读取指定快照。 */
export function detail(id: string) {
  return request<Detail>("/runs/" + encodeURIComponent(id));
}
/** 区分原始 ZIP 与内置样例，避免上传无关文件。 */
export function create(
  mode: Mode,
  name: string,
  file?: File,
  project_id = "",
  keep = false,
  key = crypto.randomUUID(),
) {
  return request<{ id: string }>(
    "/runs?" +
      new URLSearchParams({ mode, name, project_id, keep: String(keep) }),
    {
      method: "POST",
      headers: { "X-Workbench": "local", "Idempotency-Key": key },
      body: mode === "zip" ? file : null,
    },
  );
}
/** 读取当前运行环境。 */
export function settings() {
  return request<Settings>("/settings");
}
/** 保存新任务的客户端等待上限。 */
export function save(timeout: number) {
  return request<Settings>("/settings", {
    method: "PUT",
    headers: { "X-Workbench": "local", "Content-Type": "application/json" },
    body: JSON.stringify({ timeout }),
  });
}
