import { ref, onMounted, onUnmounted } from "vue";
import { base, detail } from "../api/client";
import type { Detail, Entry } from "../api/types";

/** 将 SSE 生命周期绑定到任务页，事件流中断时降级为查询任务。 */
export function useRun(id: string) {
  const run = ref<Detail>(),
    entries = ref<Entry[]>([]),
    error = ref(""),
    fallback = ref(false);
  let source: EventSource | undefined,
    timer: number | undefined,
    alive = true,
    errors = 0;
  /** 拉取业务快照，轮询只持续到任务进入终态。 */
  async function sync() {
    try {
      run.value = await detail(id);
      error.value = "";
    } catch (e) {
      run.value = undefined;
      entries.value = [];
      error.value = String(e);
    }
    if (
      alive &&
      fallback.value &&
      ["running", "queued"].includes(run.value?.status ?? "")
    )
      timer = window.setTimeout(sync, 3000);
  }
  /** 先读详情再订阅完整事件历史，自动重连时按事件号去重。 */
  async function connect() {
    await sync();
    if (!alive || !run.value) return;
    const stream = (source = new EventSource(
      base + "/runs/" + encodeURIComponent(id) + "/events",
    ));
    stream.onmessage = (e) => {
      const item: Entry = JSON.parse(e.data);
      if (item.id > (entries.value.at(-1)?.id ?? 0)) entries.value.push(item);
    };
    stream.addEventListener("done", () => {
      stream.close();
      void sync();
    });
    stream.addEventListener("revoked", () => {
      stream.close();
      void sync();
    });
    stream.onerror = () => {
      if (++errors >= 3) {
        stream.close();
        fallback.value = true;
        void sync();
      }
    };
  }
  onMounted(connect);
  // 防止切换任务后旧事件继续更新。
  onUnmounted(() => {
    alive = false;
    source?.close();
    clearTimeout(timer);
  });
  return { run, entries, error, fallback };
}
