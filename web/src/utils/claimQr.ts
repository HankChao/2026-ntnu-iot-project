// The QR sticker of a clip: scanning it opens /claim on this site with the clip's id and claim code.
import { renderSVG } from 'uqr';

/** K7Q2M9XD → K7Q2-M9XD, easier to read out and type. */
export const codeText = (code: string) => `${code.slice(0, 4)}-${code.slice(4)}`;
export const claimUrl = (deviceId: string, code: string, origin = window.location.origin) =>
  `${origin}/claim?d=${encodeURIComponent(deviceId)}&c=${encodeURIComponent(code)}`;
export const qrSvg = (text: string) => renderSVG(text, { pixelSize: 8, border: 2 });

/** Opens a printable page with the sticker (QR, id and code) and the print dialog. */
export function printSticker(deviceId: string, code: string) {
  const w = window.open('', '_blank', 'width=420,height=560');
  if (!w) return false;
  const esc = (s: string) => s.replace(/[&<>"]/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[ch]!));
  w.document.write(`<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><title>衣夾 ${esc(deviceId)}</title>
<style>body{margin:0;font-family:system-ui,sans-serif;display:grid;place-items:center;min-height:100vh}
.s{width:52mm;padding:4mm;border:1px dashed #999;border-radius:3mm;text-align:center}
.s svg{width:44mm;height:44mm;display:block;margin:0 auto}.t{font-size:11pt;font-weight:700;margin-top:2mm}
.m{font:9pt ui-monospace,monospace;margin-top:1mm}@media print{.s{border:0}}</style></head>
<body><div class="s">${qrSvg(claimUrl(deviceId, code))}<div class="t">智慧衣夾・掃描新增</div>
<div class="m">${esc(deviceId)}</div><div class="m">認領碼 ${esc(codeText(code))}</div></div>
<script>window.onload=()=>{window.print()}<\/script></body></html>`);
  w.document.close();
  return true;
}
