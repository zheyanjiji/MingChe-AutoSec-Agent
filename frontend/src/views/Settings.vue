<script setup lang="ts">
import { account } from "../api/client";
import { onMounted, ref } from "vue";
import { settings, save } from "../api/client";
import type { Settings } from "../api/types";
const config = ref<Settings>(),
  message = ref(""),
  failed = ref(false);
/** 读取服务端配置，提交后以服务器返回值为准。 */
async function load(write = false) {
  try {
    config.value =
      write && config.value
        ? await save(config.value.timeout)
        : await settings();
    message.value = write ? "已保存，将应用于新建的回归任务。" : "";
    failed.value = false;
  } catch (e) {
    message.value = String(e);
    failed.value = true;
  }
}
onMounted(() => load());
</script>
<template>
  <div class="head">
    <h1>环境配置</h1>
    <small>本地工作区 · API + 独立 Worker</small>
  </div>
  <div v-if="config" class="split">
    <form class="panel" @submit.prevent="load(true)">
      <h2>固定回归环境</h2>
      <p>Docker 镜像　{{ config.image }}</p>
      <label
        >客户端等待时间（秒）
        <input
          type="number"
          min="5"
          max="120"
          required
          v-model.number="config.timeout"
      /></label>
      <p>范围 5 – 120 秒，仅对新建的内置回归生效。</p>
      <button v-if="account?.role === 'admin'" class="primary">保存配置</button>
    </form>
    <section class="panel">
      <h2>运行边界</h2>
      <div v-for="(items, lang) in config.runtimes" :key="lang">
        <small v-for="(tag, version) in items" :key="version"
          >{{ lang }} {{ version }} · {{ tag }}</small
        >
      </div>
      <p>ZIP 上传上限　{{ config.limit / 1048576 }} MiB</p>
      <p>网络隔离　断网 · 只读根目录</p>
      <p>容器资源　0.5 CPU · 64 MiB · 16 进程</p>
      <p>多栈清单检查无需 Docker 或模型密钥。</p>
    </section>
  </div>
  <p role="status" :class="failed ? 'red' : 'green'">{{ message }}</p>
</template>
