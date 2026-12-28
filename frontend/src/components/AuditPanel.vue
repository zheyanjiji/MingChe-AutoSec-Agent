<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { base, request } from "../api/client";
import type { Detail, Finding, EvidenceSet } from "../api/types";
import FindingDetail from "./FindingDetail.vue";
const props = defineProps<{ run: Detail; report?: boolean }>();
const path = "/runs/" + props.run.id;
const evidence = ref<EvidenceSet>(),
  versions = ref<{ number: number; created: string }[]>([]);
const selected = ref(""),
  error = ref(""),
  feedback = ref<string[]>([]),
  search = ref(""),
  busy = ref(false);
const filter = computed(
  () =>
    evidence.value?.items.filter((f) =>
      [f.external_key, f.category, f.path, f.origin]
        .join(" ")
        .toLowerCase()
        .includes(search.value.toLowerCase()),
    ) ?? [],
);
const active = computed(
  () => filter.value.find((f) => f.id === selected.value) ?? filter.value[0],
);
const source = props.run.summary?.source;
const example = source === "v1" || source === "v2";
const input = ref(
  JSON.stringify(
    [
      {
        schema_version: 1,
        revision_digest: props.run.summary?.digest,
        external_key: "F01",
        category: "字段复核",
        origin: "人工复核示例",
        path: example
          ? "fields.json"
          : (props.run.summary?.manifests[0]?.path ?? "请填写文件路径"),
        line: 1,
        trace: [],
        expected: "",
        observed: "",
        attachment: "",
      },
    ],
    null,
    2,
  ),
);
/** 获取当前记录和冻结快照列表。 */
async function refresh() {
  evidence.value = await request<EvidenceSet>(path + "/findings");
  versions.value = await request(path + "/snapshots");
}
/** 防止多次点击并统一处理请求异常。 */
async function act(fn: () => Promise<void>) {
  busy.value = true;
  error.value = "";
  try {
    await fn();
  } catch (e) {
    error.value = String(e);
  } finally {
    busy.value = false;
  }
}
onMounted(() => act(refresh));
/** 文件仅在浏览器中解析，确认导入后才提交有效记录。 */
async function pick(e: Event) {
  const file = (e.target as HTMLInputElement).files?.[0];
  if (file)
    await act(async () => {
      if (file.size > 1024 * 1024) throw Error("请选择 1 MiB 内的 JSON");
      input.value = await file.text();
      feedback.value = [];
    });
}
/** 首次预检和正式录入使用相同的校验规则。 */
async function submit(commit: boolean) {
  const raw = JSON.parse(input.value);
  feedback.value = await request<string[]>(path + "/findings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ commit, records: Array.isArray(raw) ? raw : [raw] }),
  });
  if (commit) await refresh();
}
/** 固化本次复核和整改内容，不覆盖历史文件。 */
async function freeze() {
  await request(path + "/snapshots", { method: "POST" });
  await refresh();
}
</script>
<template>
  <section class="panel audit">
    <div class="row">
      <h2>审计证据与整改</h2>
      <div class="tools">
        <button @click="act(refresh)">刷新记录</button
        ><button
          v-if="run.can_stop && !report"
          :disabled="busy"
          @click="act(freeze)"
        >
          保存复核快照
        </button>
      </div>
    </div>
    <p v-if="evidence">
      外部证据已复核 {{ evidence.verified }}　待核对
      {{ evidence.pending }}　排除误报 {{ evidence.excluded }}
    </p>
    <small
      >下方显示最新复核状态。顶部下载保留原始评估报告，含复核历史的版本从此处下载。</small
    >
    <div v-for="v in versions" :key="v.number" class="tools">
      复核版 {{ v.number }} · {{ v.created }} UTC
      <a :href="base + path + '/report?snapshot=' + v.number">下载 MD</a
      ><a :href="base + path + '/report?format=html&snapshot=' + v.number"
        >下载 HTML</a
      >
    </div>
    <details v-if="!report && run.can_stop">
      <summary>导入审计 JSON</summary>
      <p>
        模板已填入当前版本摘要。请核对并替换示例，仅提交脱敏资料。每批最多 100
        条。
      </p>
      <input type="file" accept=".json" @change="pick" />
      <textarea
        v-model="input"
        rows="10"
        aria-label="审计 JSON"
        @input="feedback = []"
      />
      <div class="tools">
        <button :disabled="busy" @click="act(() => submit(false))">预检</button
        ><button
          class="primary"
          :disabled="busy"
          @click="act(() => submit(true))"
        >
          导入有效记录
        </button>
      </div>
      <div v-for="msg in feedback" :key="msg">{{ msg }}</div>
    </details>
    <p class="red">{{ error }}</p>
    <template v-if="evidence?.items.length">
      <input v-model="search" placeholder="搜索编号、类型、来源和路径" />
      <div class="tools">
        <button
          v-for="f in filter"
          :key="f.id"
          :class="{ primary: active?.id === f.id }"
          @click="selected = f.id"
        >
          {{ f.external_key }} · {{ f.category }}
        </button>
      </div>
      <FindingDetail
        v-if="active"
        :key="active.id + ':' + active.version"
        :finding="active"
        :path="path"
        :editable="run.can_stop && !report"
        @refresh="act(refresh)"
      />
    </template>
  </section>
</template>
<style>
.audit textarea,
.audit pre {
  padding: 12px;
  background: #070f1d;
  color: #bcd2e8;
  display: block;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  border: 1px solid var(--line);
  border-radius: 8px;
  width: 100%;
  margin: 12px 0;
}
.audit summary {
  cursor: pointer;
  color: var(--accent);
  padding: 12px 0;
}
.audit .tools {
  margin: 12px 0;
}
.audit input {
  max-width: 100%;
}
</style>
