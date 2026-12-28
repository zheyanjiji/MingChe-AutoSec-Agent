<script setup lang="ts">
import { account } from "../api/client";
import { computed, onMounted, onUnmounted, ref } from "vue";
import {
  Plus,
  RefreshCw,
  Search,
  FolderOpen,
  Layers,
  ClipboardCheck,
  FileSearch,
  Boxes,
} from "lucide-vue-next";
import { history, labels, create } from "../api/client";
import type { Overview } from "../api/types";
import CreateDialog from "../components/CreateDialog.vue";
import OverviewCharts from "../components/OverviewCharts.vue";
import { useRouter } from "vue-router";
const props = defineProps<{ reports?: boolean }>();
const router = useRouter(),
  rows = ref<Overview[]>([]),
  show = ref(false),
  query = ref(""),
  filter = ref(""),
  error = ref(""),
  busy = ref(false);
let timer: number | undefined,
  alive = true;
/** 仅有运行中任务时定时刷新列表。 */
async function refresh() {
  clearTimeout(timer);
  try {
    rows.value = await history();
    error.value = "";
  } catch (e) {
    error.value = String(e);
  }
  if (alive && rows.value.some((r) => ["running", "queued"].includes(r.status)))
    timer = window.setTimeout(refresh, 3000);
}
/** 首次体验可直接运行，无需安装 Docker。 */
async function example() {
  busy.value = true;
  try {
    const r = await create("multi", "");
    await router.push("/runs/" + r.id);
  } catch (e) {
    error.value = String(e);
  } finally {
    busy.value = false;
  }
}
onMounted(refresh);
// 离开页面时释放刷新定时器。
onUnmounted(() => {
  alive = false;
  clearTimeout(timer);
});
// 报告中心只展示已完成任务；关键词同时匹配工程名和技术栈。
const visible = computed(() =>
  rows.value.filter(
    (r) =>
      (!props.reports || r.status === "completed") &&
      (!filter.value || filter.value === r.status) &&
      [r.name, ...r.stacks]
        .join(" ")
        .toLowerCase()
        .includes(query.value.trim().toLowerCase()),
  ),
);
const metrics = computed(
  () =>
    [
      ["评估任务", rows.value.length, FolderOpen, "blue"],
      [
        "技术栈",
        new Set(rows.value.flatMap((r) => r.stacks)).size,
        Layers,
        "cyan",
      ],
      [
        "待复核项",
        rows.value.reduce((sum, r) => sum + r.pending, 0),
        FileSearch,
        "amber",
      ],
      [
        "已生成报告",
        rows.value.filter((r) => r.status === "completed").length,
        ClipboardCheck,
        "green",
      ],
    ] as const,
);
</script>
<template>
  <div class="row head">
    <div>
      <h1>{{ reports ? "报告中心" : "项目概览" }}</h1>
      <small
        >最近 50 次任务 ·
        {{ reports ? "按工程查询并导出报告" : "依赖管理基线与固定回归" }}</small
      >
    </div>
    <div class="tools">
      <button @click="refresh"><RefreshCw :size="15" />刷新</button
      ><button
        v-if="account?.role !== 'developer'"
        class="primary"
        id="new"
        @click="show = true"
      >
        <Plus :size="16" />新建评估
      </button>
    </div>
  </div>
  <p v-if="error" class="red">{{ error }}</p>
  <template v-if="!reports">
    <div class="metrics">
      <div
        v-for="[title, n, icon, color] in metrics"
        :key="title"
        class="panel metric"
        :class="color"
      >
        <div class="row">
          <span>{{ title }}</span><component :is="icon" :size="19" />
        </div>
        <strong>{{ n }}</strong>
      </div>
    </div>
    <section v-if="!rows.length && !error" class="panel welcome">
      <Boxes :size="50" />
      <div>
        <h2>从一个多技术栈工程开始</h2>
        <p>查看五种技术栈的清单、配套文件与复核建议。无需 Docker。</p>
      </div>
      <button
        id="sample"
        v-if="account?.role !== 'developer'"
        class="primary"
        :disabled="busy"
        @click="example"
      >
        运行多栈示例
      </button>
    </section>
    <OverviewCharts v-else :rows="rows" />
  </template>
  <section class="panel">
    <div class="row">
      <h2>{{ reports ? "评估报告" : "工程任务" }} · {{ visible.length }}</h2>
      <div class="tools">
        <label class="search"
          ><Search :size="16" /><input
            v-model="query"
            placeholder="搜索工程或技术栈"
        /></label>
        <select v-if="!reports" v-model="filter">
          <option value="">全部状态</option>
          <option v-for="(label, key) in labels" :key="key" :value="key">
            {{ label }}
          </option>
        </select>
      </div>
    </div>
    <div class="scroll">
      <table>
        <thead>
          <tr>
            <th>工程名称</th>
            <th>技术栈</th>
            <th>状态</th>
            <th>待复核</th>
            <th>创建时间 · UTC</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody id="list">
          <tr v-for="r in visible" :key="r.id">
            <td>
              <small>{{ r.project }}</small><b>{{ r.name }}</b
              ><small>{{ r.files }} 个文件</small>
            </td>
            <td>{{ r.stacks.join(" / ") || "—" }}</td>
            <td>
              <span class="tag" :class="r.status">{{ labels[r.status] }}</span>
            </td>
            <td :class="{ amber: r.pending }">
              {{ r.status === "completed" ? r.pending : "—" }}
            </td>
            <td>{{ r.created }}</td>
            <td>
              <div class="tools">
                <RouterLink :to="'/runs/' + r.id">工作台</RouterLink
                ><RouterLink
                  v-if="r.status === 'completed'"
                  :to="'/reports/' + r.id"
                  >报告</RouterLink
                >
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-if="!visible.length" class="empty">暂无匹配记录</p>
  </section>
  <CreateDialog v-if="show" @close="show = false" />
</template>
