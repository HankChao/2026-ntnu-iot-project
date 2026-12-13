<template>
  <section aria-label="新增衣夾" class="section">
    <div class="row-head">
      <h2 class="section-title">新增衣夾</h2>
    </div>
    <div class="panel claim-panel">
      <p class="muted-2">新衣夾連上伺服器後不會直接出現，要掃描衣夾上的 QR code 新增，別人的衣夾不會跑進來。先替衣夾印一張貼紙：</p>
      <form class="make" @submit.prevent="show(typedId)">
        <input v-model="typedId" class="ui-input mono" aria-label="衣夾編號" placeholder="衣夾編號，例如 FC012CD245E0" autocomplete="off" />
        <button type="submit" class="ui-btn" :disabled="!typedId.trim()">產生 QR code</button>
      </form>
      <p class="hint">衣夾編號是 ESP32 的 Wi-Fi MAC（12 位英數字），開機時序列埠會印出；連上伺服器後也會列在下面。</p>
      <p v-if="error" class="ui-note ui-note--error" role="alert">{{ error }}</p>

      <div v-if="unclaimed.length" class="list">
        <span class="label">已連上、還沒新增的衣夾</span>
        <div v-for="d in unclaimed" :key="d.device_id" class="item">
          <span class="item-text"><b class="mono">{{ d.device_id }}</b><small>最後回報 {{ agoText(Date.now() - Date.parse(d.last_seen_at)) }}</small></span>
          <button type="button" class="ui-btn" @click="show(d.device_id)">QR code</button>
          <button type="button" class="ui-btn ui-btn--primary" @click="addNow(d.device_id)">新增</button>
        </div>
      </div>
      <p v-else-if="loaded" class="hint">目前沒有等待新增的衣夾。</p>
    </div>

    <dialog ref="dialog" class="qr-dialog" aria-labelledby="qr-title" @click="onBackdrop">
      <div v-if="qr" class="qr-body">
        <div class="qr-head">
          <h2 id="qr-title">衣夾 QR code</h2>
          <button type="button" class="ui-btn ui-btn--ghost" aria-label="關閉" @click="dialog?.close()">✕</button>
        </div>
        <!-- eslint-disable-next-line vue/no-v-html -- generated locally from the id and code -->
        <div class="qr" v-html="qr.svg"></div>
        <dl class="facts">
          <div><dt>衣夾編號</dt><dd class="mono">{{ qr.deviceId }}</dd></div>
          <div><dt>認領碼</dt><dd class="mono">{{ codeText(qr.code) }}</dd></div>
        </dl>
        <p class="hint">用手機相機掃描就會打開這個網站的新增頁（{{ origin }}）。貼紙會連到印出它的網址，請從大家平常開的網址列印。</p>
        <div class="btns">
          <button type="button" class="ui-btn ui-btn--primary" @click="print">列印貼紙</button>
          <button type="button" class="ui-btn ui-btn--ghost" @click="dialog?.close()">關閉</button>
        </div>
      </div>
    </dialog>
  </section>
</template>

<script setup lang="ts">
// Devices page: clips that reported but are not added yet, and the QR sticker of any clip id.
// The list follows /ws drying_changed (a new device is announced on its first message).
import { onMounted, onUnmounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { ApiError } from '../../api';
import { claimsApi, type UnclaimedDevice } from '../../api/claims.api';
import { subscribe } from '../../realtime/wsClient';
import { agoText } from '../../utils/format';
import { claimUrl, codeText, printSticker, qrSvg } from '../../utils/claimQr';

const router = useRouter();
const origin = window.location.origin;
const unclaimed = ref<UnclaimedDevice[]>([]);
const loaded = ref(false);
const error = ref('');
const typedId = ref('');
const dialog = ref<HTMLDialogElement>();
const qr = ref<{ deviceId: string; code: string; svg: string } | null>(null);

const message = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback);

async function load() {
  try {
    unclaimed.value = (await claimsApi.unclaimed()).unclaimed;
    loaded.value = true;
  } catch (e) {
    error.value = message(e, '無法讀取待新增的衣夾');
  }
}
async function codeFor(id: string) {
  const deviceId = id.trim().toUpperCase().replace(/[:-]/g, '');
  return claimsApi.code(deviceId);
}
async function show(id: string) {
  error.value = '';
  try {
    const { device_id, code } = await codeFor(id);
    qr.value = { deviceId: device_id, code, svg: qrSvg(claimUrl(device_id, code)) };
    dialog.value?.showModal();
  } catch (e) {
    error.value = message(e, '無法產生 QR code');
  }
}
async function addNow(id: string) {
  try {
    const { device_id, code } = await codeFor(id);
    void router.push({ path: '/claim', query: { d: device_id, c: code } });
  } catch (e) {
    error.value = message(e, '無法新增這支衣夾');
  }
}
function print() {
  if (qr.value && !printSticker(qr.value.deviceId, qr.value.code)) error.value = '瀏覽器擋住了列印視窗，請允許彈出視窗後再試';
}
function onBackdrop(event: MouseEvent) {
  if (event.target instanceof HTMLDialogElement) event.target.close();
}

let stop: (() => void) | undefined;
onMounted(() => {
  void load();
  stop = subscribe('drying_changed', (m) => { if (m.entity === 'clip') void load(); });
});
onUnmounted(() => stop?.());
</script>

<style scoped>
.section { display: flex; flex-direction: column; gap: 16px; }
.row-head { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; }
.section-title { font-size: 1.5rem; }
.claim-panel { display: flex; flex-direction: column; gap: 14px; }
.make { display: flex; flex-wrap: wrap; gap: 10px; }
.make .ui-input { flex: 1 1 260px; }
.hint { margin: 0; font-size: 0.875rem; color: var(--mu); }
.muted-2 { margin: 0; color: var(--tx2); }
.label { font-size: 0.875rem; color: var(--mu); }
.list { display: flex; flex-direction: column; gap: 8px; }
.item { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; padding: 12px 16px; border-radius: 12px; background: var(--sf2); }
.item-text { flex: 1 1 200px; display: flex; flex-direction: column; min-width: 0; }
.item-text small { color: var(--mu); }
.mono { font-family: ui-monospace, monospace; }
.qr-dialog { width: min(420px, calc(100vw - 32px)); margin: auto; padding: 0; border: 1px solid var(--bd2); border-radius: 20px; background: var(--sf); color: var(--tx); }
.qr-dialog::backdrop { background: rgb(0 0 0 / 0.6); }
.qr-body { display: flex; flex-direction: column; gap: 16px; padding: 24px; }
.qr-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.qr-head h2 { font-size: 1.375rem; }
.qr { align-self: center; width: min(240px, 70vw); padding: 12px; border-radius: 12px; background: #fff; }
.qr :deep(svg) { display: block; width: 100%; height: auto; }
.facts { display: flex; flex-direction: column; gap: 8px; margin: 0; }
.facts div { display: flex; justify-content: space-between; gap: 16px; padding: 12px 14px; border-radius: 12px; background: var(--sf2); }
.facts dt { color: var(--mu); }
.facts dd { margin: 0; font-weight: 700; }
.btns { display: flex; gap: 10px; flex-wrap: wrap; }
</style>
