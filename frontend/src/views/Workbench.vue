<script setup lang="ts">
import AuditPanel from "../components/AuditPanel.vue";
import ComparisonPanel from "../components/ComparisonPanel.vue";
import ResourceMonitor from "../components/ResourceMonitor.vue";
import { computed, ref } from "vue";
import { useRoute } from "vue-router";
import { ArrowLeft, Download, Printer } from "lucide-vue-next";
import { base, labels, request } from "../api/client";
import { useRun } from "../composables/useRun";
defineProps<{ report?: boolean }>();
const id = String(useRoute().params.id);
const { run, entries, error, fallback } = useRun(id);
const summary = computed(() => run.value?.summary);
const stages = ["排队", "清单解析", "技术栈识别", "基线检查", "报告生成"];
const onlyPending = ref(false);
const rules = computed(
  () => summary.value?.policy?.filter((r) => !onlyPending.value || !r.ok) ?? [],
);
/** 调用系统打印对话框，允许另存 PDF。 */
function printReport() {
  window.print();
}
/** 等待后端确认终态再显示已停止。 */
async function stop() {
  try {
    await request("/runs/" + id + "/stop", { method: "POST" });
  } catch (e) {
    error.value = String(e);
  }
}
</script>
<template>
  <RouterLink class="back" :to="report ? '/reports' : '/'"
    ><ArrowLeft :size="16" />返回{{
      report ? "报告中心" : "项目概览"
    }}</RouterLink
  >
  <p class="red" v-if="error">{{ error }}</p>
  <template v-if="run">
    <div class="row head">
      <div>
        <h1 id="title">{{ run.name }}</h1>
        <small
          >{{ report ? "工程依赖基线报告" : "评估工作台" }} ·
          {{ run.created }} UTC</small
        >
      </div>
      <div class="tools">
        <button
          v-if="run.can_stop && ['queued', 'running'].includes(run.status)"
          @click="stop"
        >
          停止任务</button
        ><span id="state" :class="['tag', run.status]">{{
          labels[run.status]
        }}</span>
        <template v-if="run.status === 'completed'"
          ><RouterLink
            class="button"
            :to="(report ? '/runs/' : '/reports/') + id"
            >{{ report ? "查看工作台" : "预览报告" }}</RouterLink
          >
          <a
            id="download"
            class="button primary"
            :href="base + '/runs/' + id + '/report'"
            ><Download :size="16" />Markdown</a
          >
          <template v-if="report"
            ><a
              class="button"
              :href="base + '/runs/' + id + '/report?format=html'"
              >HTML</a
            ><button @click="printReport">
              <Printer :size="16" />打印 / PDF
            </button></template
          ></template
        >
      </div>
    </div>
    <section v-if="!report" class="panel">
      <div class="row">
        <h2>执行进度</h2>
        <span class="chip" v-if="entries.some((e) => e.stage === 'engine')">{{
          entries.find((e) => e.stage === "engine")?.message
        }}</span>
      </div>
      <p v-if="entries.some((e) => e.stage === 'resume')">
        已从保存的节点结果恢复
      </p>
      <div class="steps">
        <span
          v-for="(stage, i) in stages"
          :key="stage"
          :class="{
            cyan: entries.some(
              (e) =>
                e.stage ===
                ['queued', 'inventory', 'profile', 'check', 'report'][i],
            ),
          }"
          >0{{ i + 1 }}　{{ stage }}</span
        >
      </div>
      <div id="log">
        <div
          v-for="entry in entries.filter(
            (e) => !['metric', 'worker'].includes(e.stage),
          )"
          :key="entry.id"
        >
          <time>{{ entry.at }}</time>　{{ entry.message }}
        </div>
      </div>
      <small v-if="fallback">连接中断，已切换到任务轮询</small>
    </section>
    <p
      v-if="run.status !== 'completed'"
      :class="{ red: run.status === 'failed' }"
    >
      {{ run.message }}
    </p>
    <ResourceMonitor v-if="!report" :entries="entries" />
    <section class="panel" v-if="summary?.matches?.length">
      <h2>运行时镜像匹配</h2>
      <small
        >按配置的版本和本地镜像 ID
        匹配，仅展示候选环境，不执行上传的工程。</small
      >
      <div class="rule" v-for="m in summary.matches" :key="m.path">
        <b>{{ m.language }}</b>
        <div>
          {{ m.path }}<small>{{ m.rule }}</small>
        </div>
        <div>
          {{ m.status }} · {{ m.image ?? "—" }}<small>{{ m.image_id }}</small>
        </div>
      </div>
    </section>
    <section class="panel" v-if="summary?.workflow">
      <h2>工作流摘要 · {{ summary.workflow.pending }} 项待复核</h2>
      <small v-if="summary.skipped">{{ summary.skipped }}</small>
      <p v-for="(note, key) in summary.workflow.notes" :key="key">{{ note }}</p>
    </section>
    <template v-if="summary && run.status === 'completed'">
      <ComparisonPanel :run="run" :report="report" />
      <AuditPanel :run="run" :report="report" />
    </template>
    <div v-if="summary" id="facts">
      <section class="panel">
        <div class="row">
          <div>
            <h2>清单与环境</h2>
            <small
              >版本 {{ run.revision_id }} ·
              {{ run.kept ? "已保留源码" : "仅清单" }}</small
            ><small v-if="run.commit_id">Git {{ run.commit_id }}</small>
          </div>
          <small>{{ summary.files }} 个文件</small>
        </div>
        <p>仅核对声明与配套文件，未执行上传代码。待复核项不代表已确认漏洞。</p>
        <div class="tools">
          <span class="chip" v-for="(n, lang) in summary.languages" :key="lang"
            >{{ lang }} × {{ n }}</span
          >
        </div>
        <div class="scroll">
          <table>
            <thead>
              <tr>
                <th>依据文件</th>
                <th>技术栈</th>
                <th>运行时</th>
                <th>框架</th>
                <th>依赖数</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="m in summary.manifests" :key="m.path">
                <td>{{ m.path }}</td>
                <td>{{ m.language }}</td>
                <td>{{ m.runtime }}</td>
                <td>{{ m.frameworks.join(", ") || "—" }}</td>
                <td>{{ m.dependencies ?? "—" }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-for="w in summary.warnings" :key="w" class="amber">{{ w }}</p>
        <small>ZIP SHA-256 · {{ summary.digest }}</small>
      </section>
      <section class="panel">
        <div class="row">
          <h2>依赖管理检查 · {{ rules.length }}</h2>
          <label v-if="!report"
            ><input type="checkbox" v-model="onlyPending" /> 只看待复核</label
          >
        </div>
        <p v-if="!rules.length">
          {{ onlyPending ? "没有待复核的规则" : "本次无适用规则或未记录基线" }}
        </p>
        <div class="rule" v-for="r in rules" :key="r.title + r.path">
          <span :class="r.ok ? 'green' : 'amber'">{{
            r.ok ? "已记录" : "待复核"
          }}</span>
          <div>
            <b>{{ r.title }}</b><small>{{ r.path }}</small>
          </div>
          <div>
            {{ r.evidence }}<small v-if="!r.ok">{{ r.advice }}</small>
          </div>
        </div>
      </section>
      <section v-if="run.checks" class="panel">
        <h2>合成字段回归 · 超时 {{ summary.timeout ?? 30 }} 秒</h2>
        <p
          v-for="(ok, key) in run.checks"
          :key="key"
          :class="ok ? 'green' : 'amber'"
        >
          {{ key }} {{ key === "T01" ? "仅含允许字段" : "包含显示名" }} ·
          {{ ok ? "通过" : "未通过" }}
        </p>
      </section>
    </div></template
  >
</template>
