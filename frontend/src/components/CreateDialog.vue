<script setup lang="ts">
import { ref } from "vue";
import { useRouter } from "vue-router";
import { UploadCloud, X } from "lucide-vue-next";
import { request, type Project, create } from "../api/client";
import type { Mode } from "../api/types";
import { onMounted } from "vue";
const project = ref(""),
  keep = ref(false),
  projects = ref<Project[]>([]);
const key = crypto.randomUUID();
/** 只提供当前账号可写的项目。 */
onMounted(async () => {
  try {
    projects.value = (await request<Project[]>("/projects")).filter(
      (p) => p.role !== "developer",
    );
    project.value = projects.value[0]?.id ?? "";
  } catch (e) {
    error.value = String(e);
  }
});
const emit = defineEmits(["close"]);
const router = useRouter(),
  mode = ref<Mode>("zip"),
  file = ref<File>(),
  name = ref(""),
  error = ref(""),
  busy = ref(false);
const options = [
  ["zip", "上传 ZIP"],
  ["multi", "多栈示例"],
  ["v1", "回归基线"],
  ["v2", "修订版"],
] as const;
/** 默认采用上传文件名，用户可以重命名本次任务。 */
function pick(e: Event) {
  file.value = (e.target as HTMLInputElement).files?.[0];
  name.value = file.value?.name ?? "";
}
/** 先确认上传限制，再进入服务器返回的任务地址。 */
async function submit() {
  busy.value = true;
  try {
    if (
      mode.value === "zip" &&
      (!file.value || file.value.size > 20 * 1024 * 1024)
    )
      throw Error("请选择 20 MiB 以内的 ZIP");
    const result = await create(
      mode.value,
      name.value,
      file.value,
      project.value,
      keep.value,
      key,
    );
    await router.push("/runs/" + result.id);
  } catch (e) {
    error.value = String(e);
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <div class="overlay" @click.self="emit('close')">
    <form
      class="panel dialog"
      @submit.prevent="submit"
      role="dialog"
      aria-label="新建评估"
    >
      <div class="row">
        <h2>新建评估</h2>
        <button type="button" aria-label="关闭" @click="emit('close')">
          <X :size="16" />
        </button>
      </div>
      <div class="tools">
        <button
          v-for="[key, label] in options"
          type="button"
          :key="key"
          :class="{ primary: mode === key }"
          @click="
            mode = key;
            error = '';
          "
        >
          {{ label }}
        </button>
      </div>
      <select v-model="project" required>
        <option v-for="p in projects" :key="p.id" :value="p.id">
          {{ p.name }}
        </option>
      </select>
      <div v-show="mode === 'zip'">
        <label class="drop"
          ><UploadCloud />选择源码压缩包 · 最大 20 MiB<input
            id="file"
            type="file"
            accept=".zip"
            @change="pick"
        /></label>
        <input
          v-model="name"
          placeholder="工程名称"
          maxlength="100"
          :required="mode === 'zip'"
        />
        <p>
          默认仅存清单，不执行上传代码。勾选后在本机持久保存原包用于版本核对。
        </p>
        <label><input type="checkbox" v-model="keep" /> 保留源码包</label>
        <p></p>
      </div>
      <p v-if="mode === 'multi'">
        使用内置 Python、Node.js、Java、Go 和 Rust 清单，无需 Docker。
      </p>
      <p v-if="mode === 'v1' || mode === 'v2'">
        在断网容器中运行用户中心字段回归，需 Docker 与本地 Python 镜像。
      </p>
      <p v-if="error" class="red">{{ error }}</p>
      <button id="submit" class="primary" :disabled="busy">开始评估</button>
    </form>
  </div>
</template>
