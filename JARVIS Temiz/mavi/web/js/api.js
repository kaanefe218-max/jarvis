// Python köprüsüyle konuşur: jetonlu fetch + kendiliğinden yeniden bağlanan SSE.
const q = new URLSearchParams(location.search);
export const TOKEN = q.get('t') || '';
export const QUERY = q;

export async function api(path, opt = {}) {
  const sep = path.includes('?') ? '&' : '?';
  const r = await fetch(`${path}${sep}t=${encodeURIComponent(TOKEN)}`, {
    ...opt, headers: { 'Content-Type': 'application/json', ...(opt.headers || {}) },
  });
  return r.json();
}
export const cmd = (action, extra = {}) => api('/api/cmd', { method: 'POST', body: JSON.stringify({ action, ...extra }) }).catch(() => ({ ok: false, mesaj: 'bağlantı yok' }));

// Basit olay yayıcısı
const subs = new Map();
export function on(type, fn) { (subs.get(type) || subs.set(type, []).get(type)).push(fn); }
function emit(type, data) { (subs.get(type) || []).forEach(f => { try { f(data); } catch (e) { console.error(e); } }); }

export const store = { s: {}, connected: false };

export function connect() {
  const es = new EventSource(`/api/events?t=${encodeURIComponent(TOKEN)}`);
  es.onopen = () => { store.connected = true; emit('conn', true); };
  es.onerror = () => { store.connected = false; emit('conn', false); };
  es.onmessage = (m) => {
    let ev; try { ev = JSON.parse(m.data); } catch { return; }
    switch (ev.t) {
      case 'snap': store.s = ev.d; emit('snap', ev.d); break;
      case 'durum': Object.assign(store.s, ev.d); emit('durum', ev.d); break;
      case 'halka': store.s.halka = ev.d; emit('halka', ev.d); break;
      case 'seviye': store.s.seviye = { mic: ev.mic, voice: ev.voice }; emit('seviye', ev); break;
      default: emit(ev.t, ev);
    }
  };
  return es;
}
