<script setup lang="ts">
import { ref, onMounted, computed } from "vue";
import { useRouter } from "vue-router";
import { request, settings, account, type Project } from "../api/client";
const router = useRouter(),
  projects = ref<Project[]>([]),
  pid = ref(""),
  name = ref(""),
  user = ref(""),
  role = ref("developer"),
  url = ref(""),
  branch = ref("main"),
  urls = ref<string[]>([]),
  error = ref(""),
  busy = ref(false);
const members = ref<{ name: string; role: string }[]>([]),
  versions = ref<
    {
      id: string;
      created: string;
      commit_id: string;
      digest: string;
      source: string;
    }[]
  >([]);
const selected = computed(() => projects.value.find((p) => p.id === pid.value));
const path = computed(() => "/projects/" + pid.value);
/** 在提交完成前禁止重复操作。 */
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
/** 切换项目时清空旧数据。 */
async function refresh() {
  members.value = [];
  versions.value = [];
  if (!pid.value) return;
  versions.value = await request(path.value + "/revisions");
  if (selected.value?.role === "owner")
    members.value = await request(path.value + "/members");
}
/** 新建后选中该项目。 */
async function load() {
  projects.value = await request("/projects");
  pid.value = projects.value[0]?.id ?? "";
  urls.value = (await settings()).repositories;
  await refresh();
}
onMounted(() => act(load));
/** 封装写请求。 */
function body(data: object, method = "POST") {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  };
}
/** 创建独立项目。 */
async function add() {
  await request("/projects", body({ name: name.value }));
  name.value = "";
  await load();
}
/** 授权或移除本地账号。 */
async function grant() {
  await request(
    path.value + "/members/" + encodeURIComponent(user.value),
    body({ role: role.value }, "PUT"),
  );
  await refresh();
}
/** 仅从服务器提供的来源中选择。 */
async function fetchGit() {
  await request(
    path.value +
      "/revisions?" +
      new URLSearchParams({ url: url.value, ref: branch.value }),
    { method: "POST" },
  );
  await refresh();
}
/** 复用原清单快照。 */
async function run(id: string) {
  const options = body({ revision_id: id });
  const r = await request<{ id: string }>(path.value + "/runs", {
    ...options,
    headers: { ...options.headers, "Idempotency-Key": crypto.randomUUID() },
  });
  await router.push("/runs/" + r.id);
}
</script>
<template>
  <h1 class="head">项目管理</h1>
  <p class="red">{{ error }}</p>
  <section class="panel tools">
    <select v-model="pid" :disabled="busy" @change="act(refresh)">
      <option v-for="p in projects" :key="p.id" :value="p.id">
        {{ p.name }}
      </option>
    </select>
    <template v-if="account?.role !== 'developer'"
      ><input placeholder="新项目名称" v-model="name" /><button
        :disabled="busy || !name.trim()"
        @click="act(add)"
      >
        创建项目
      </button></template
    >
  </section>
  <section class="panel" v-if="selected?.role === 'owner'">
    <h2>成员授权</h2>
    <p v-for="m in members" :key="m.name">{{ m.name }} · {{ m.role }}</p>
    <div class="tools">
      <input v-model="user" placeholder="已创建的用户名" /><select
        v-model="role"
      >
        <option value="developer">研发只读</option>
        <option value="auditor">审计员</option>
        <option value="remove">移除</option></select
      ><button @click="act(grant)" :disabled="busy || !user">更新成员</button>
    </div>
  </section>
  <section class="panel" v-if="selected && selected.role !== 'developer'">
    <h2>Git 版本接入</h2>
    <p v-if="!urls.length">
      请在启动服务前配置 CHENGMING_GIT_URLS 授权仓库列表。
    </p>
    <div v-else class="tools">
      <select v-model="url">
        <option v-for="u in urls" :key="u">{{ u }}</option></select
      ><input v-model="branch" placeholder="分支或标签" /><button
        :disabled="busy || !url"
        @click="act(fetchGit)"
      >
        导入清单
      </button>
    </div>
  </section>
  <section class="panel">
    <h2>工程版本 · {{ versions.length }}</h2>
    <div class="rule" v-for="v in versions" :key="v.id">
      <b>{{ v.source }}</b>
      <div>
        {{ v.created }} UTC<small>{{ v.commit_id || v.digest }}</small>
      </div>
      <div>
        <button
          v-if="selected?.role !== 'developer' && v.source !== 'legacy'"
          :disabled="busy"
          @click="act(() => run(v.id))"
        >
          重新评估
        </button>
      </div>
    </div>
  </section>
</template>
