// Unread drying notices from the automatic dryness detection (docs/DRY-DETECTION.md「通知」): the
// clip started a session by itself, the clothes are almost dry / dry through, or they were taken down.
// The overview shows them first in its alert line. Nothing is polled: the list is loaded when the
// first page uses it, and again on /ws drying_changed (a notice, or a session it names, changed) and
// after a reconnect. Read state is shared by the whole site (there is one login).
import { onMounted, onUnmounted, ref } from 'vue';
import { noticesApi } from '../api/notices.api';
import { onReconnect, subscribe } from '../realtime/wsClient';
import { UNASSIGNED_GARMENT } from '../constants/garments';
import { clock } from '../utils/format';

export type NoticeKind = 'auto_start' | 'stage1' | 'stage2' | 'auto_end';
export interface Notice {
  id: string; kind: NoticeKind; createdAt: number; at: number | null;
  sessionId: string; clipId: string; clipName: string; garmentId: string | null; garmentName: string | null;
  outcome: 'dry' | 'early' | null;
}

const notices = ref<Notice[]>([]);
const loadError = ref('');

/* eslint-disable @typescript-eslint/no-explicit-any */
const toNotice = (n: any): Notice => ({
  id: n.id, kind: n.kind, createdAt: new Date(n.created_at).getTime(), at: n.at ? new Date(n.at).getTime() : null,
  sessionId: n.session_id, clipId: n.clip_id, clipName: n.clip_name, garmentId: n.garment_id ?? null, garmentName: n.garment_name ?? null,
  outcome: n.outcome ?? null,
});
/* eslint-enable @typescript-eslint/no-explicit-any */

let request = 0;
async function load() {
  const id = ++request;
  try {
    const data = await noticesApi.list(true);
    if (id !== request) return;
    // auto_start first (it asks for something), then the newest.
    notices.value = data.notices.map(toNotice).sort((a, b) => Number(b.kind === 'auto_start') - Number(a.kind === 'auto_start') || b.createdAt - a.createdAt);
    loadError.value = '';
  } catch (err) {
    if (id === request) loadError.value = `無法讀取通知：${(err as Error).message}`;
  }
}

// The alert line's text: what happened, and what to do.
export function noticeText(n: Notice): { msg: string; action: string } {
  const name = n.garmentName ?? (n.kind === 'auto_start' ? '' : `${n.clipName}上的${UNASSIGNED_GARMENT}`);
  const at = n.at ? ` ${clock(n.at)}` : '';
  switch (n.kind) {
    case 'auto_start':
      return n.garmentName ? { msg: `${n.clipName}偵測到掛上濕衣服（${n.garmentName}），`, action: '自動開始晾衣' }
        : { msg: `${n.clipName}偵測到掛上濕衣服，`, action: '請選擇衣物' };
    case 'stage1': return { msg: `${name}${at} 差不多乾了，`, action: '夾子附近可能還有點濕' };
    case 'stage2': return { msg: `${name}${at} 乾透了，`, action: '可以收了' };
    default: return { msg: `${name}已收下，`, action: `記為「${n.outcome === 'dry' ? '已乾' : '提早收起'}」` };
  }
}

// Where a click on the notice goes: choosing the garment, or the record.
export const noticeLink = (n: Notice) => (n.kind === 'auto_start' && !n.garmentId ? `/sessions/${n.sessionId}?pick=1` : `/sessions/${n.sessionId}`);

async function markRead(id: string) {
  notices.value = notices.value.filter((n) => n.id !== id);  // gone at once; the reload confirms it
  try { await noticesApi.read(id); } finally { void load(); }
}
async function readAll() {
  notices.value = [];
  try { await noticesApi.readAll(); } finally { void load(); }
}

let users = 0;
let stop: Array<() => void> = [];
let timer: ReturnType<typeof setTimeout> | undefined;
export function useNotices() {
  onMounted(() => {
    if (++users > 1) return;
    stop = [
      subscribe('drying_changed', (message) => {
        // A notice changed, or a session it names (garment picked, record deleted).
        if (message.entity !== 'notice' && message.entity !== 'session') return;
        clearTimeout(timer);
        timer = setTimeout(() => { void load(); }, 150);
      }),
      onReconnect(() => { void load(); }),
    ];
    void load();
  });
  onUnmounted(() => {
    if (--users) return;
    stop.forEach((off) => off()); stop = [];
    clearTimeout(timer);
  });
  return { notices, loadError, markRead, readAll };
}
