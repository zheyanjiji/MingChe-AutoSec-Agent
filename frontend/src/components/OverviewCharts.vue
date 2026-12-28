<script setup lang="ts">
import { computed } from "vue";
import type { Overview } from "../api/types";
const props = defineProps<{ rows: Overview[] }>();
/** 一个工程可包含多个技术栈，每个栈最多计入一次。 */
const stacks = computed(() => {
  const counts = new Map<string, number>();
  for (const r of props.rows)
    for (const name of r.stacks) counts.set(name, (counts.get(name) || 0) + 1);
  return [...counts].sort((a, b) => b[1] - a[1]);
});
/** 将执行状态转换为环图的累计角度。 */
const ratio = computed(() => {
  const n = props.rows.length || 1;
  const ok = props.rows.filter((r) => r.status === "completed").length;
  const running = props.rows.filter((r) =>
    ["running", "queued"].includes(r.status),
  ).length;
  return {
    ok,
    running,
    first: (100 * ok) / n,
    second: (100 * (ok + running)) / n,
  };
});
</script>
<template>
  <div class="split">
    <section class="panel">
      <h2>任务状态分布</h2>
      <div class="chart">
        <div
          class="ring"
          :style="{
            background: rows.length
              ? 'conic-gradient(#38d8b5 ' +
                ratio.first +
                '%,#52acff 0 ' +
                ratio.second +
                '%,#fb7185 0)'
              : '#253954',
          }"
        >
          <div>
            <strong>{{ rows.length }}</strong>任务总数
          </div>
        </div>
        <div>
          <p class="green">●　已完成　{{ ratio.ok }}</p>
          <p class="blue">●　排队或进行中　{{ ratio.running }}</p>
          <p class="red">
            ●　失败或停止　{{ rows.length - ratio.ok - ratio.running }}
          </p>
        </div>
      </div>
    </section>
    <section class="panel">
      <div class="row">
        <h2>技术栈分布</h2>
        <small>按任务计数</small>
      </div>
      <div class="bars" v-if="stacks.length">
        <div class="bar" v-for="[name, n] in stacks" :key="name">
          {{ name }}
          <div><i :style="{ width: (n / stacks[0]![1]) * 100 + '%' }"></i></div>
          {{ n }}
        </div>
      </div>
      <p v-else class="empty">接入源码后显示技术栈分布</p>
    </section>
  </div>
</template>
