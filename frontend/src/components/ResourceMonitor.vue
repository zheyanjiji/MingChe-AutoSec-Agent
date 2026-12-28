<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from "vue";
import { request } from "../api/client";
import type { Entry } from "../api/types";
type ProcessSample = {
  cpu: number | null;
  rss: number;
  threads: number;
  read: number | null;
  write: number | null;
  cpu_seconds: number;
};
type ContainerSample = {
  CPUPerc: string;
  MemUsage: string;
  MemPerc: string;
  PIDs: string;
  NetIO: string;
  BlockIO: string;
};
const props = defineProps<{ entries: Entry[] }>();
const live = ref<{ api: ProcessSample; free: number; total: number }>();
let timer: number | undefined,
  closed = false;
/** 按顺序刷新，避免慢请求叠加。 */
async function refresh() {
  try {
    live.value = await request("/resources");
  } catch {
    live.value = undefined;
  }
  if (!closed) timer = window.setTimeout(refresh, 2000);
}
onMounted(refresh);
onUnmounted(() => {
  closed = true;
  clearTimeout(timer);
});
/** 旧版纯文本指标不参与统计。 */
function series<T>(stage: string) {
  const rows: T[] = [];
  for (const e of props.entries)
    if (e.stage === stage && e.message.startsWith("{")) {
      try {
        rows.push(JSON.parse(e.message));
      } catch {
        continue;
      }
    }
  return rows;
}
const samples = computed(() => series<ContainerSample>("metric"));
const container = computed(() => samples.value.at(-1));
const workers = computed(() => series<ProcessSample>("worker"));
const processes = computed(() => [
  { title: "API · 当前", data: live.value?.api },
  { title: "Worker · 任务末次采样", data: workers.value.at(-1) },
]);
/** 以 MiB 展示常驻内存和累计 IO。 */
function size(bytes?: number | null) {
  return bytes == null ? "—" : (bytes / 1048576).toFixed(1) + " MiB";
}
const peak = computed(() =>
  Math.max(0, ...samples.value.map((s) => parseFloat(s.CPUPerc) || 0)).toFixed(
    2,
  ),
);
</script>
<template>
  <section class="panel">
    <div class="row">
      <h2>资源监控</h2>
      <small v-if="live"
        >数据盘可用 {{ size(live.free) }} / {{ size(live.total) }}</small
      >
    </div>
    <div class="scroll">
      <table>
        <thead>
          <tr>
            <th>进程</th>
            <th>CPU</th>
            <th>内存</th>
            <th>线程 / PID</th>
            <th>读 / 写</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="p in processes" :key="p.title">
            <td>{{ p.title }}</td>
            <td>
              {{ p.data?.cpu == null ? "—" : p.data.cpu + "%"
              }}<small v-if="p.data">累计 {{ p.data.cpu_seconds }} s</small>
            </td>
            <td>{{ size(p.data?.rss) }}</td>
            <td>{{ p.data?.threads ?? "—" }}</td>
            <td>{{ size(p.data?.read) }} / {{ size(p.data?.write) }}</td>
          </tr>
          <tr v-if="container">
            <td>容器 · 末次采样</td>
            <td>{{ container.CPUPerc }}</td>
            <td>{{ container.MemUsage }} · {{ container.MemPerc }}</td>
            <td>{{ container.PIDs }}</td>
            <td>{{ container.BlockIO }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <small v-if="container"
      >容器网络收 / 发 {{ container.NetIO }} · {{ samples.length }} 个样本 · CPU
      峰值 {{ peak }}%</small
    >
    <small v-else
      >容器暂无采样。清单任务不启动容器，短任务可能早于首次采样结束。</small
    >
    <small
      >API 每两秒刷新。Worker 及容器来自该任务的事件记录，CPU
      首次采样或无数据时显示 —。</small
    >
    <details v-if="samples.length">
      <summary>容器采样记录</summary>
      <div class="scroll" style="max-height: 200px">
        <p v-for="(s, i) in samples" :key="i">
          {{ i + 1 }} · CPU {{ s.CPUPerc }} · {{ s.MemUsage }} · {{ s.BlockIO }}
        </p>
      </div>
    </details>
  </section>
</template>
