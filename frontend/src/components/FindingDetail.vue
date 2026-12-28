<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { request, base } from "../api/client";
import type { Finding } from "../api/types";
const props = defineProps<{
  finding: Finding;
  path: string;
  editable: boolean;
}>();
const emit = defineEmits(["refresh"]);
const endpoint = props.path + "/findings/" + props.finding.id;
const points = [props.finding, ...props.finding.trace];
const lines = ref<{ number: number; text: string }[]>([]);
const step = ref(0),
  reason = ref(""),
  decision = ref("pending"),
  replacement = ref(""),
  goal = ref(""),
  busy = ref(false),
  error = ref(""),
  comment = ref("");
const original = computed(
  () => lines.value.find((l) => l.number === props.finding.line)?.text,
);
const names: Record<string, string> = {
  pending: "待核对",
  verified: "外部证据已复核",
  false_positive: "误报",
  disputed: "争议",
  adopted: "已采纳",
  rejected: "已退回",
};
/** 一次仅请求一个已登记位置，避免旧响应覆盖新位置。 */
async function show(index: number) {
  busy.value = true;
  step.value = index;
  lines.value = [];
  error.value = "";
  try {
    lines.value = await request(endpoint + "/snippet?step=" + index);
  } catch (e) {
    error.value = String(e);
  } finally {
    busy.value = false;
  }
}
onMounted(() => {
  if (props.finding.located) void show(0);
});
/** 写操作完成后刷新，版本冲突保留输入并提示刷新。 */
async function post(suffix: string, body: object) {
  busy.value = true;
  error.value = "";
  try {
    await request(endpoint + suffix, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    emit("refresh");
  } catch (e) {
    error.value = String(e);
  } finally {
    busy.value = false;
  }
}
/** 仅提交原行与目标，不传递文件路径或执行命令。 */
function propose(model: boolean) {
  return post("/patches", {
    model,
    goal: goal.value,
    original: original.value,
    replacement: replacement.value,
  });
}
</script>
<template>
  <h2>
    {{ finding.external_key }} · {{ finding.category }} ·
    {{ names[finding.status] }}
  </h2>
  <small
    >来源 {{ finding.origin }} · {{ finding.verification }} · 复核版本
    {{ finding.version }}</small
  >
  <div class="tools">
    <b>{{ finding.external_key }}</b> →
    <a
      :href="'#proof-' + finding.id"
      @click.prevent="($refs.proof as HTMLElement).scrollIntoView()"
      >外部证据</a
    >
    <template v-for="(p, i) in finding.patches" :key="p.id"
      >→
      <button
        @click="($refs['patch' + i] as HTMLElement[])[0]?.scrollIntoView()"
      >
        补丁 {{ i + 1 }}
      </button></template
    >
  </div>
  <div class="tools">
    <button
      v-for="(point, i) in points"
      :key="i"
      :disabled="busy || !finding.located"
      :class="{ primary: i === step }"
      @click="show(i)"
    >
      {{ i === 0 ? "定位" : "轨迹 " + i }} · {{ point.path }}:{{ point.line }}
    </button>
  </div>
  <pre
    v-if="lines.length"
  ><div v-for="l in lines" :key="l.number" :class="{amber:l.number===points[step]?.line}">{{l.number}}　{{l.text}}</div></pre>
  <p v-if="!finding.located">
    仅外部引用，未保留源码，无法核对行号或生成补丁。
  </p>
  <div ref="proof">
    预期 · {{ finding.expected || "未提供" }}　实测 ·
    {{ finding.observed || "未提供" }}　<a
      v-if="finding.has_attachment"
      :href="base + endpoint + '/attachment'"
      >下载脱敏文本</a
    >
  </div>
  <div v-for="item in finding.reviews" :key="item.created + item.reason">
    <small
      >{{ item.created }} · {{ item.name }} · {{ names[item.decision] }} ·
      {{ item.reason }}</small
    >
  </div>
  <div class="tools" v-if="editable">
    <select v-model="decision" aria-label="复核结论">
      <option
        v-for="k in ['pending', 'verified', 'disputed', 'false_positive']"
        :key="k"
        :value="k"
      >
        {{ names[k] }}
      </option>
    </select>
    <input v-model="reason" placeholder="复核理由" /><button
      :disabled="busy || !reason.trim()"
      @click="post('/reviews', { version: finding.version, decision, reason })"
    >
      提交复核
    </button>
  </div>
  <details v-if="editable && step === 0 && original !== undefined">
    <summary>生成单行修订补丁</summary>
    <p>在临时副本校验，不写入仓库。模型仅接收脱敏原行和整改目标。</p>
    <textarea
      rows="2"
      v-model="replacement"
      placeholder="填写修订后的完整一行"
    />
    <div class="tools">
      <button :disabled="busy || !replacement" @click="propose(false)">
        生成并校验 Diff</button
      ><input v-model="goal" placeholder="本地模型整改目标" /><button
        :disabled="busy || !goal.trim()"
        @click="propose(true)"
      >
        请求本地模型
      </button>
    </div>
  </details>
  <p v-if="error" class="red">{{ error }}</p>
  <section v-for="(p, i) in finding.patches" :key="p.id" :ref="'patch' + i">
    <h2>
      补丁 {{ i + 1 }} · {{ p.origin === "local" ? "本地模型" : "人工修订" }}
    </h2>
    <small>{{ p.digest }}</small>
    <p>
      副本可应用 · 回归
      {{
        p.regression === "pass"
          ? "通过"
          : p.regression === "fail"
            ? "失败"
            : "未执行"
      }}　<a :href="base + endpoint + '/patches/' + p.id">下载 .patch</a>
    </p>
    <pre><div v-for="(line,j) in p.diff.split('\n')" :key="j" :class="{green:line.startsWith('+'),red:line.startsWith('-')}">{{line}}</div></pre>
    <small v-for="d in p.decisions" :key="d.created + d.reason"
      >{{ d.created }} · {{ d.name }} · {{ names[d.decision] }} ·
      {{ d.reason }}</small
    >
    <div v-if="editable" class="tools">
      <input v-model="comment" placeholder="采纳或退回理由" />
      <button
        v-for="k in ['adopted', 'rejected']"
        :key="k"
        :disabled="
          busy ||
          !comment.trim() ||
          (k === 'adopted' && p.regression !== 'pass')
        "
        @click="
          post('/patches/' + p.id + '/decisions', {
            decision: k,
            reason: comment,
          })
        "
      >
        {{ k === "adopted" ? "登记采纳" : "退回" }}
      </button>
    </div>
  </section>
</template>
