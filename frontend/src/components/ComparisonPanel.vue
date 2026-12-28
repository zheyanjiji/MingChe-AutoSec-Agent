<script setup lang="ts">
import { onMounted, ref } from "vue";
import { history, request } from "../api/client";
import type { Detail, Comparison, Overview } from "../api/types";
const props = defineProps<{ run: Detail; report?: boolean }>();
const choices = ref<Overview[]>([]),
  baseline = ref(""),
  error = ref(""),
  result = ref<Comparison | null>();
const path = "/runs/" + props.run.id + "/comparison";
/** 只提供同项目、更早且已完成的候选；服务端再次验证。 */
onMounted(async () => {
  try {
    result.value = await request<Comparison | null>(path);
    if (!result.value && !props.report) {
      const rows = await history();
      const index = rows.findIndex((r) => r.id === props.run.id);
      if (index >= 0)
        choices.value = rows
          .slice(index + 1)
          .filter((r) => r.pid === props.run.pid && r.status === "completed");
    }
  } catch (e) {
    error.value = String(e);
  }
});
/** 一次性绑定已完成的基线任务。 */
async function link() {
  try {
    result.value = await request<Comparison>(path + "/" + baseline.value, {
      method: "PUT",
    });
    error.value = "";
  } catch (e) {
    error.value = String(e);
  }
}
</script>
<template>
  <section v-if="result || error || (!report && run.can_stop)" class="panel">
    <h2>版本复测</h2>
    <template v-if="result"
      ><p>基线 · {{ result.name }}</p>
      <p v-if="!result.comparable" class="amber">
        缺少同口径的套件、环境或断言，无法判断修复效果。
      </p>
      <div class="rule" v-for="item in result.items" :key="item.case_id">
        <b>{{ item.case_id }}</b
        ><span>{{ item.before ?? "—" }} → {{ item.after ?? "—" }}</span
        ><span>{{ item.status }}</span>
      </div>
      <small
        >版本对照仅描述回归项变化，不证明某个补丁已经合入。</small
      ></template
    >
    <div v-else-if="choices.length" class="tools">
      <select v-model="baseline" aria-label="复测基线">
        <option value="">选择基线任务</option>
        <option v-for="r in choices" :key="r.id" :value="r.id">
          {{ r.name }} · {{ r.created }} · {{ r.id.slice(0, 8) }}
        </option></select
      ><button :disabled="!baseline" @click="link">确认绑定（不可更换）</button>
    </div>
    <p v-else>暂无更早的同项目任务。先运行基线，再打开修订版进行比较。</p>
    <p class="red" v-if="error">{{ error }}</p>
  </section>
</template>
