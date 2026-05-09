<template>
  <div class="editor">
    <header>
      <h1>PSD Translate</h1>
      <p>上传 PSD 工程文件 + 翻译对照表，自动替换文本并导出素材</p>
    </header>

    <section class="upload-section">
      <div class="upload-block">
        <h3>1. 上传 PSD 文件</h3>
        <input type="file" accept=".psd,.psb" @change="onPsdUpload" />
        <span v-if="psdFilename" class="tag">{{ psdFilename }}</span>
      </div>

      <div class="upload-block">
        <h3>2. 上传翻译对照表 (CSV)</h3>
        <input type="file" accept=".csv" @change="onSheetUpload" />
        <label>项目ID: <input v-model="projectId" placeholder="如: game_ui_v1" /></label>
        <span v-if="sheetLoaded" class="tag success">已加载 {{ sheetTotal }} 条对照</span>
      </div>

      <div class="upload-block">
        <h3>3. 操作</h3>
        <button :disabled="!psdFilename" @click="doParse">解析 PSD</button>
        <button :disabled="!psdFilename || !sheetLoaded" @click="doMatch">预览匹配</button>
        <button :disabled="!psdFilename || !sheetLoaded" @click="doReplacePsd">直接修改 PSD（推荐）</button>
        <button :disabled="!psdFilename || !sheetLoaded" @click="doReplace">Cairo 渲染导出</button>
      </div>
    </section>

    <section v-if="parsed" class="result-section">
      <h3>解析结果</h3>
      <p>画布: {{ parsed.width }}×{{ parsed.height }} | 文本图层: {{ parsed.text_count }} | 栅格化候选: {{ parsed.rasterized_count }}</p>

      <table v-if="texts.length">
        <thead>
          <tr><th>图层名</th><th>原文</th><th>译文</th><th>字体</th><th>字号</th><th>状态</th></tr>
        </thead>
        <tbody>
          <tr v-for="t in texts" :key="t.layer_id">
            <td>{{ t.layer_name }}</td>
            <td>{{ t.text }}</td>
            <td :class="{ matched: t.translated }">{{ t.translated || '-' }}</td>
            <td>{{ t.style?.font }}</td>
            <td>{{ t.style?.size }}</td>
            <td>
              <span v-if="t.translated" class="badge success">已匹配</span>
              <span v-else class="badge warn">未匹配</span>
            </td>
          </tr>
        </tbody>
      </table>
    </section>

    <section v-if="replaceResult" class="result-section">
      <h3>替换结果</h3>
      <p>成功: {{ replaceResult.replaced_layers }} / {{ replaceResult.total_layers }} 图层</p>
      <p v-if="replaceResult.failed_layers.length">失败: {{ replaceResult.failed_layers.map((x: any) => x.layer || x.layer_id || 'unknown').join(', ') }}</p>
      <div v-if="replaceResult.exported_files.length">
        <h4>导出文件</h4>
        <ul>
          <li v-for="f in replaceResult.exported_files" :key="f">
            <a :href="`/uploads/../exports/${f}`" target="_blank">{{ f }}</a>
          </li>
        </ul>
      </div>
    </section>

    <section class="log-section">
      <h3>日志</h3>
      <pre>{{ log.join('\n') }}</pre>
    </section>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue';
import {
  uploadFile, parsePsd, uploadSheetCsv, previewMatch, replaceTexts, replaceTextsPsd,
} from '../api';

const psdFilename = ref('');
const projectId = ref('game_ui_v1');
const sheetLoaded = ref(false);
const sheetTotal = ref(0);
const parsed = ref<any>(null);
const texts = ref<any[]>([]);
const replaceResult = ref<any>(null);
const log = ref<string[]>([]);

function pushLog(msg: string) {
  log.value.push(`[${new Date().toLocaleTimeString()}] ${msg}`);
}

async function onPsdUpload(e: Event) {
  const target = e.target as HTMLInputElement;
  if (!target.files?.length) return;
  const file = target.files[0];
  try {
    const res = await uploadFile(file);
    psdFilename.value = res.filename;
    pushLog(`PSD 上传成功: ${res.filename}`);
  } catch (err) {
    pushLog(`PSD 上传失败: ${String(err)}`);
  }
}

async function onSheetUpload(e: Event) {
  const target = e.target as HTMLInputElement;
  if (!target.files?.length) return;
  const file = target.files[0];
  if (!projectId.value) {
    pushLog('请先填写项目ID');
    return;
  }
  try {
    const res = await uploadSheetCsv(projectId.value, file);
    sheetLoaded.value = true;
    sheetTotal.value = res.total_mappings;
    pushLog(`对照表加载成功: ${res.total_mappings} 条映射`);
  } catch (err) {
    pushLog(`对照表上传失败: ${String(err)}`);
  }
}

async function doParse() {
  if (!psdFilename.value) return;
  try {
    pushLog('开始解析 PSD...');
    const res = await parsePsd(psdFilename.value);
    parsed.value = res;
    texts.value = res.texts.map((t: any) => ({ ...t, translated: '' }));
    pushLog(`解析完成: ${res.text_count} 个文本图层, ${res.rasterized_count} 个栅格化候选`);
  } catch (err) {
    pushLog(`解析失败: ${String(err)}`);
  }
}

async function doMatch() {
  if (!psdFilename.value || !projectId.value) return;
  try {
    pushLog('对照表匹配中...');
    const res = await previewMatch(projectId.value, psdFilename.value);
    // 回填译文
    for (const m of res.mappings) {
      const item = texts.value.find((t) => t.text === m.原文);
      if (item) item.translated = m.译文;
    }
    pushLog(`匹配完成: ${res.matched} 匹配, ${res.unmatched} 未匹配`);
  } catch (err) {
    pushLog(`匹配失败: ${String(err)}`);
  }
}

async function doReplacePsd() {
  if (!psdFilename.value || !projectId.value) return;
  try {
    pushLog('开始直接修改 PSD 文本引擎...');
    const res = await replaceTextsPsd(psdFilename.value, projectId.value);
    replaceResult.value = res;
    pushLog(`PSD 修改完成: ${res.replaced_layers}/${res.total_layers} 成功`);
    if (res.exported_files.length) {
      pushLog(`导出 ${res.exported_files.length} 个文件`);
    }
  } catch (err) {
    pushLog(`PSD 修改失败: ${String(err)}`);
  }
}

async function doReplace() {
  if (!psdFilename.value || !projectId.value) return;
  try {
    pushLog('开始替换 & 导出...');
    const res = await replaceTexts(psdFilename.value, projectId.value);
    replaceResult.value = res;
    pushLog(`替换完成: ${res.replaced_layers}/${res.total_layers} 成功`);
    if (res.exported_files.length) {
      pushLog(`导出 ${res.exported_files.length} 个文件`);
    }
  } catch (err) {
    pushLog(`替换失败: ${String(err)}`);
  }
}
</script>

<style scoped>
.editor { max-width: 1200px; margin: 0 auto; padding: 20px; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; }
header { margin-bottom: 24px; }
header h1 { margin: 0; font-size: 28px; }
header p { color: #666; margin: 4px 0 0; }

.upload-section { display: flex; gap: 20px; flex-wrap: wrap; margin-bottom: 24px; }
.upload-block { flex: 1; min-width: 260px; border: 1px solid #e0e0e0; border-radius: 8px; padding: 16px; background: #fafafa; }
.upload-block h3 { margin: 0 0 12px; font-size: 16px; }
.upload-block input[type="file"] { display: block; margin-bottom: 8px; }
.upload-block label { display: block; margin-top: 8px; font-size: 14px; }
.upload-block label input { margin-left: 4px; padding: 4px 8px; border: 1px solid #ccc; border-radius: 4px; }
button { margin: 4px 4px 0 0; padding: 8px 16px; border: none; border-radius: 6px; background: #2563eb; color: #fff; cursor: pointer; font-size: 14px; }
button:hover { background: #1d4ed8; }
button:disabled { background: #94a3b8; cursor: not-allowed; }

.tag { display: inline-block; padding: 2px 8px; border-radius: 4px; background: #e2e8f0; font-size: 12px; margin-top: 4px; }
.tag.success { background: #dcfce7; color: #166534; }

.result-section { margin-bottom: 24px; }
.result-section h3 { margin: 0 0 12px; font-size: 18px; }

 table { width: 100%; border-collapse: collapse; font-size: 14px; }
 th, td { border: 1px solid #e5e7eb; padding: 8px; text-align: left; }
 th { background: #f3f4f6; font-weight: 600; }
 td.matched { color: #166534; font-weight: 500; }

.badge { display: inline-block; padding: 2px 8px; border-radius: 4px; font-size: 12px; }
.badge.success { background: #dcfce7; color: #166534; }
.badge.warn { background: #fef3c7; color: #92400e; }

.log-section { border: 1px solid #e0e0e0; border-radius: 8px; padding: 16px; background: #fafafa; }
.log-section h3 { margin: 0 0 8px; font-size: 16px; }
.log-section pre { margin: 0; padding: 8px; background: #1e293b; color: #e2e8f0; border-radius: 6px; max-height: 200px; overflow-y: auto; font-size: 12px; line-height: 1.5; }
</style>
