"""Araya girme (soz kesme) algilayici: JARVIS konusurken kullanicinin sesini, JARVIS'in hoparlorden geri gelen kendi sesinden ayirir.

Neden (2026-11-27, GERCEK laptop hoparloru + mikrofonuyla olculdu, tests/canli_araya_girme_cihaz.py):
- WebRTC AEC yankiyi cogu zaman 20-40 dB siliyor ama bazen 100-150 ms boyunca KACIRIYOR (ozellikle sessizlikten sonra gelen
  vurgulu hecede, CPU yukunde). Eski BargeDetector (VAD + seviye + 5 ardisik kare) bu kacagi 'kullanici' sanip JARVIS'i kesiyordu
  (log 2026-11-24 13:26: kendi sesini duyup open_website/make_reels cagirdi). Masa vuruntusu da 5 kare 'konusma' sayiliyordu.
- Hoparlore yazilan sesin mikrofona varisi bu cihazda ~430 ms (JARVIS'in PortAudio'dan hesapladigi 200 ms degil).

Yontem:
1. Aday kare: AEC sonrasi ses WebRTC VAD'de konusma, seviyesi gurultu tabaninin ustunde ve AEC onu bastiramamis (temiz/ham orani).
2. Yanki benzerligi: aday karenin son 150 ms'lik bant-enerji deseni, hoparlore giden sesin (far) ayni anki deseniyle karsilastirilir
   (gecikme araliginda en iyi esleşme). Kacan yanki JARVIS'in kendi sesidir: desen benzer (olculen ortanca 0,66); kullanicinin sozu
   farkli (ortanca 0,38-0,42). Benzerlik >= SIM_MAX olan kare kanit sayilmaz.
3. Birikim: son 600 ms'de >= NEED kanit karesi, ilk ve son kanit arasi >= SPAN (heceler arasi bosluk kesmeyi bozmaz; 150 ms'lik
   kacak/vuruntu yetmez). Kesmeden sonra 1 sn yeni kesme yok.
4. Gecikme tahmini: JARVIS konusurken ham mikrofon ile far zarflari karsilastirilarak far->mikrofon gecikmesi kendiliginden bulunur
   (Bluetooth hoparlorde daha uzun); bulunamazsa genis aralik aranir.
Sonuclar (5 canli kayit, 2 kullanici sesi x 5, klavye + masa vuruntusu, CPU yuku): eski kural 8 yanlis kesme, bu kural 0; kacan yok.
"""
from __future__ import annotations

import collections
import contextlib
import json
import os
import threading
import time

import numpy as np

_NOLOCK = contextlib.nullcontext()
RATE = 16000
FRAME = 480                 # 30 ms (jarvis.CHUNK)
SIM_MAX = 0.55              # bu benzerlikte ve ustunde kare 'JARVIS'in kendi yankisi' sayilir
NEED = 5                    # pencere icinde gereken kanit karesi
WINDOW = 20                 # 600 ms
SPAN = 0.20                 # ilk-son kanit arasi en az (sn)
DUCK_NEED = 2               # son DUCK_SPAN icinde bu kadar kanitta hoparlor kisilir (kesme degil)
DUCK_SPAN = 0.095           # (sn) govde darbesi 1-2 karede soner, sesli harf surer: tek kare/tek darbe kismaz (2026-11-28)
DUCK_HOLD = 0.6             # tam kisma bu kadar surer (sn)
DUCK_HOLD_SOFT = 0.35       # tek kanitta hafif kisma suresi
DUCK_SOFT = 0.45            # hafif kisma kazanci (~-7 dB); tam kisma 0.18
COOLDOWN = 1.0
SIM_FRAMES = 5              # benzerlik penceresi (kare)
SIM_LOW = 0.40              # bu benzerligin altinda (hoparlore hic benzemiyor) ... (0,45 gercek Gemini denemesinde 1 yanlis kesme verdi)
EXCESS_LOW = 1.0            # ... fazlalik bu kadar yeter (gercek Gemini sesiyle olculdu; 0 = kapali)
RATIO_MIN = 0.28            # temiz/ham: AEC'nin bastiramadigi pay
EXCESS_MIN = 2.0            # temiz ses, beklenen yanki seviyesinin en az bu kati olmali (kacak: ortanca 0,6; kullanici: 30)
# INSAN SESI SARTI (2026-11-28, kullanici: 'laptopa dokununca JARVIS sesini kisiyor'): gercek cihaz kayitlarina karistirilan
# govde surtunmesi/darbe/klavye/ruzgar seslerinin 17'den 16'si kisma ya da kesme tetikliyordu (VAD bunlari konusma sayabiliyor,
# hoparlore benzemedikleri icin yanki da sayilmiyorlardi). Sesli harfte perde vardir: 80-400 Hz otokorelasyon tepesi kullanici
# karelerinde ort. 0,79 (alt %10: 0,57); darbe/surtunme/tik perdesizdir. Bu esigin altindaki kare kanit sayilmaz.
VOICE_MIN = 0.45
DECAY_MAX = 0.45            # onceki kanit karesinin bu katindan hizla sonen kare (govde darbesi) kanit sayilmaz
DEFAULT_RANGE = (150, 900)  # far yazimi -> mikrofon gecikmesi bilinmiyorken aranan aralik (ms)
_EDGES = np.geomspace(150, 4000, 21)
_FREQS = np.fft.rfftfreq(512, 1 / RATE)
_MASKS = [(_FREQS >= a) & (_FREQS < b) for a, b in zip(_EDGES[:-1], _EDGES[1:])]
_WIN = np.hanning(FRAME)


def bands(x: np.ndarray) -> np.ndarray:
    """30 ms'lik sesin 20 bantlik log enerjisi (150-4000 Hz)."""
    p = np.abs(np.fft.rfft(x.astype(np.float32) * _WIN, 512)) ** 2
    return np.log(np.array([p[m].sum() for m in _MASKS]) + 1e3)


_SILENT = (bands(np.zeros(FRAME, np.float32)), True)


_LAGS = np.arange(RATE // 400, RATE // 80)     # 80-400 Hz perde araligi (ornek)


def voicing(x: np.ndarray) -> float:
    """30 ms karede normalize otokorelasyon tepesi (80-400 Hz): sesli harf ~0,6-0,95; darbe, surtunme, tik, fan < 0,4."""
    x = np.asarray(x, np.float64)
    x = x - x.mean()
    e = float(np.dot(x, x))
    if e <= 1e-6:
        return 0.0
    n = len(x)
    f = np.fft.rfft(x, 2 * n)
    ac = np.fft.irfft(f * np.conj(f))[:n]
    c2 = np.concatenate([[0.0], np.cumsum(x[::-1] ** 2)])[::-1]      # c2[k] = sum(x[k:]**2)
    tail = c2[_LAGS]
    return float(np.max(ac[_LAGS] / (np.sqrt(e * tail) + 1e-9)))


class FarHistory:
    """Hoparlore yazilan sesin (16 kHz) son birkac saniyesi, yazilma zamanina gore. Speaker is parcacigindan beslenir.

    Ornekler mutlak sayacla (total) tutulur; zaman t'ye karsilik gelen ornek: end_abs - (end_t - t) * RATE.
    Kuyruk bosalip JARVIS sustuysa (yazimlar arasi bosluk) araya sifir konur.
    """

    def __init__(self, seconds: float = 4.0):
        self.n = int(RATE * seconds)
        self.buf = np.zeros(self.n, np.float32)
        self.total = 0               # simdiye kadar yazilan ornek (bosluk sifirlari dahil)
        self.end_t = -1e9            # son ornegin zaman damgasi
        self.lock = threading.Lock()
        self._bands: dict[int, np.ndarray] = {}

    def _push(self, x: np.ndarray) -> None:
        x = x[-self.n:]
        k = len(x)
        self.buf = np.concatenate([self.buf[k:], x]) if k < self.n else x.copy()
        self.total += k

    def add(self, x16, t: float | None = None) -> None:
        t = time.monotonic() if t is None else t
        x16 = np.asarray(x16, np.float32)
        with self.lock:
            gap = t - self.end_t
            if gap > 0.06:
                self._push(np.zeros(min(int(gap * RATE), self.n), np.float32))
                self.end_t = t
            self._push(x16)
            self.end_t += len(x16) / RATE
            if len(self._bands) > 4000:
                self._bands.clear()

    def snapshot(self):
        with self.lock:
            return self.buf.copy(), self.total, self.end_t

    @staticmethod
    def abs_at(t: float, total: int, end_t: float) -> int:
        return total - int(round((end_t - t) * RATE))

    def bands_at(self, abs_end: int, buf=None, total=None):
        """abs_end'de biten 30 ms'lik far penceresi: (bant enerjisi, sessiz mi); aralik disindaysa None. 10 ms'ye yuvarlanir, onbellekli."""
        key = abs_end // 160
        hit = self._bands.get(key)
        if hit is not None:
            return hit
        if buf is None:
            buf, total, _ = self.snapshot()
        e = self.n - (total - key * 160)
        if e - FRAME < 0:
            return None                      # gecmisten eski: bilinmiyor
        if e > self.n:
            return _SILENT                   # son yazimdan sonrasi: hoparlor o an sessizdi (onbelleklenmez, sonra yazilabilir)
        w = buf[e - FRAME:e]
        hit = (bands(w), float(np.sqrt(np.mean(w * w))) < 150)
        self._bands[key] = hit
        return hit

    def window(self, t_end: float, length: int = FRAME) -> np.ndarray | None:
        """t_end'de biten pencere; son yazimdan sonrasi sifir (sessiz), gecmisten eskiyse None."""
        buf, total, end_t = self.snapshot()
        e = self.n - (total - self.abs_at(t_end, total, end_t))
        if e - length < 0:
            return None
        if e > self.n:
            k = min(length, e - self.n)
            return np.concatenate([buf[self.n - (length - k):] if length > k else np.zeros(0, np.float32), np.zeros(k, np.float32)])
        return buf[e - length:e].copy()


class EchoAwareBargeDetector:
    """jarvis.BargeDetector ile ayni arayuz: inspect(...) -> (kis, kes). Ek olarak raw/now verilirse yanki benzerligine bakar."""

    def __init__(self, far: FarHistory | None = None):
        try:
            import webrtcvad
            self.vad = webrtcvad.Vad(2)
        except ImportError:
            self.vad = None
        self.far = far
        self.noise = 80.0
        self.idle_floor = 0.0
        self.hist: collections.deque = collections.deque(maxlen=WINDOW)   # (zaman, kanit mi)
        self.cbands: collections.deque = collections.deque(maxlen=16)
        self.features: list | None = None   # cozumleme icin (t, aday, benzerlik, oran, ham, temiz); None = kaydetme
        self._idle: collections.deque = collections.deque(maxlen=170)   # JARVIS susarken temiz seviye (~5 sn): oda gurultu tabani
        self.last_cut = -1e9
        self.delay_ms: float | None = None
        self._env_mic: collections.deque = collections.deque(maxlen=400)   # (zaman, log enerji) 30 ms
        self._last_est = 0.0
        self._n = 0
        self._t0: float | None = None
        self.last_sim: float | None = None
        self.last_voice: float | None = None
        self._prev_ev_level = 0.0
        self.coupling: float | None = None   # ham mikrofon / far seviyesi (yanki yolu kazanci)
        self.last_excess: float | None = None
        self.first_evidence_frames = 0    # kesme anindaki ilk kanit karesinin kac kare once oldugu (on tampon icin)
        self._sims: list = []
        self._duck_until = -1e9
        self.duck_level = DUCK_SOFT     # jarvis.Speaker.set_duck kazanci
        self._trace_path = os.environ.get("JARVIS_SOZ_KESME_IZ")   # tani: her incelenen kare bir satir (icerik yok, yalniz olcumler)
        self._trace: list = []
        self.last_cut_info: dict = {}

    @property
    def consecutive(self) -> int:     # eski arayuz (testler/kayit)
        return sum(1 for _, e in self.hist if e)

    def reset(self) -> None:
        self.hist.clear()

    def lead_frames(self) -> int:
        """Penceredeki ilk kanit karesinden bu yana kac kare (+150 ms pay); kanit yoksa 0 (on tampon gonderilmez)."""
        ts = [a for a, e in self.hist if e]
        if not ts:
            return 0
        return int(round((self.hist[-1][0] - ts[0]) / (FRAME / RATE))) + 1 + 5

    def idle(self, clean_level: float, now: float | None = None, learn: bool = True) -> None:
        """Incelenmeyen her mikrofon karesinde cagrilir: kare saatini ilerletir; learn=True (JARVIS susuyor) ise oda gurultu
        tabanini (alt %20'lik dilim) ogrenir, gurultulu odada esik kendiliginden yukselir."""
        if now is not None:
            self._frame_time(now)
        if not learn:
            return
        self._idle.append(float(clean_level))
        if len(self._idle) >= 30:
            self.idle_floor = float(np.percentile(self._idle, 20))

    # ---- zaman: mikrofon kareleri 30 ms'de bir gelir; olay dongusu gecikse bile yakalanma zamanini tahmin et
    def _frame_time(self, now: float) -> float:
        """Kare yakalanma zamani: olay dongusu gecikmesini (kareler toplu gelir) yumusatir. inspect() yalniz JARVIS konusurken
        cagrildigi icin aradaki sessizlikte sayac durur: 100 ms'den fazla geride kalinca yeniden esitlenir (yoksa saat her
        sessizlikte geride kalip far gecmisiyle eslesme bozuluyordu: gercek JARVIS denemesinde 20-45 sn kayma olculdu).
        Bu yuzden incelenmeyen her kare de idle(..., now) ile sayilir; 0,5 sn'den fazla geride kalmak (mikrofon yeniden acildi) yeniden esitler."""
        self._n += 1
        cand = now - self._n * FRAME / RATE
        if self._t0 is None or cand - self._t0 > 0.5:
            self._t0 = cand
        else:
            self._t0 = min(self._t0 + 1e-4, cand)
        return self._t0 + self._n * FRAME / RATE

    def _estimate_delay(self, t: float) -> None:
        """Ham mikrofon zarfi ile far zarfini karsilastir (2 sn'de bir, JARVIS konusurken; vektorel, ~1 ms)."""
        if self.far is None or t - self._last_est < 2.0 or len(self._env_mic) < 120:
            return
        self._last_est = t
        mt = np.array([a for a, _ in self._env_mic])
        me = np.array([b for _, b in self._env_mic])
        buf, total, end_t = self.far.snapshot()
        cs = np.concatenate([[0.0], np.cumsum(buf.astype(np.float64) ** 2)])
        n = self.far.n
        best = (None, 0.0)
        for lag in range(DEFAULT_RANGE[0], DEFAULT_RANGE[1] + 1, 10):
            e = n - np.round((end_t - (mt - lag / 1000.0)) * RATE).astype(int)
            ok = (e - FRAME >= 0) & (e <= n)
            if ok.sum() < 100:
                continue
            fe = np.log((cs[e[ok]] - cs[e[ok] - FRAME]) / FRAME + 1.0)
            if np.std(fe) < 0.5:
                return                                         # far yeterince degismiyor (sessiz)
            r = float(np.corrcoef(me[ok], fe)[0, 1])
            if r > best[1]:
                best = (lag, r)
        if best[0] is not None and best[1] >= 0.35:
            self.delay_ms = best[0] if self.delay_ms is None else 0.7 * self.delay_ms + 0.3 * best[0]

    def far_level(self, t: float) -> float | None:
        """Tahmini gecikmede (+-60 ms) far seviyesinin en buyugu; gecikme bilinmiyorsa None."""
        if self.far is None or self.delay_ms is None:
            return None
        best = None
        for off in (-60, -30, 0, 30, 60):
            w = self.far.window(t - (self.delay_ms + off) / 1000.0)
            if w is not None:
                v = float(np.sqrt(np.mean(w * w)))
                best = v if best is None else max(best, v)
        return best

    def similarity(self, t: float) -> float | None:
        """Son 5 temiz karenin deseninin far desenine en iyi benzerligi (-1..1); far yoksa None, far o an sessizse 0."""
        k = SIM_FRAMES
        if self.far is None or len(self.cbands) < k:
            return None
        C = np.array(list(self.cbands)[-k:])
        C = C - C.mean(0)
        cn = float(np.sqrt((C ** 2).sum())) + 1e-9
        lo, hi = ((int(self.delay_ms) - 120, int(self.delay_ms) + 120) if self.delay_ms is not None else DEFAULT_RANGE)
        buf, total, end_t = self.far.snapshot()
        best = None
        for lag in range(max(0, lo), hi + 1, 10):
            end_abs = FarHistory.abs_at(t - lag / 1000.0, total, end_t)
            got = [self.far.bands_at(end_abs - (k - 1 - q) * FRAME, buf, total) for q in range(k)]
            if any(g is None for g in got):
                continue
            if all(g[1] for g in got):
                r = 0.0                                   # far bu 150 ms'de sessiz: yanki olamaz
            else:
                F = np.array([g[0] for g in got])
                F = F - F.mean(0)
                r = float((C * F).sum() / (cn * (float(np.sqrt((F ** 2).sum())) + 1e-9)))
            best = r if best is None else max(best, r)
        return best

    def inspect(self, clean: bytes, raw_level: float, clean_level: float, aec_ready: bool,
                raw: bytes | None = None, now: float | None = None) -> tuple[bool, bool]:
        now = time.monotonic() if now is None else now
        t = self._frame_time(now)
        if raw is not None:
            self._env_mic.append((t, float(np.log(raw_level ** 2 + 1.0))))
            self._estimate_delay(t)
        x = np.frombuffer(clean, np.int16) if len(clean) == FRAME * 2 else None
        if x is not None:
            self.cbands.append(bands(x))
        if self.vad is None or not aec_ready or x is None:
            self.hist.clear()
            return False, False
        try:
            voiced = self.vad.is_speech(clean, RATE)
        except Exception:  # noqa: BLE001
            self.hist.clear()
            return False, False
        ratio = clean_level / max(raw_level, 1)
        cand0 = cand = voiced and clean_level > max(500, 3 * max(self.noise, self.idle_floor)) and ratio >= RATIO_MIN
        self.last_voice = None
        if cand and VOICE_MIN:
            self.last_voice = voicing(x)
            cand = self.last_voice >= VOICE_MIN          # perdesiz (darbe/surtunme/klavye) kare kanit degil
        if cand and DECAY_MAX and self._prev_ev_level and clean_level < DECAY_MAX * self._prev_ev_level:
            cand = False                                   # hizla sonen tek vurus (rezonansli darbe perdeli gorunebilir)
        fl = self.far_level(t)
        if fl is not None and fl > 300 and not cand0:     # yanki yolu kazancini ogren (yalniz JARVIS'in sesi varken)
            g = raw_level / fl
            self.coupling = g if self.coupling is None else 0.98 * self.coupling + 0.02 * g
        self.last_excess = (clean_level / max(self.coupling * fl, 50.0)) if (fl is not None and self.coupling) else None
        if not voiced:
            self.noise = 0.95 * self.noise + 0.05 * min(clean_level, 2000)
        ev = False
        if cand:
            sim = self.similarity(t)
            self.last_sim = sim
            self._sims.append(sim)
            del self._sims[:-WINDOW]
            ev = sim is None or sim < SIM_MAX
            if ev and EXCESS_MIN and self.last_excess is not None and self.last_excess < EXCESS_MIN:
                # temiz ses beklenen yankidan guclu degil: kacak olabilir. Ancak desen hoparlore hic benzemiyorsa (kullanici
                # JARVIS kadar yuksek konusuyor, AEC onu kismen bastiriyor) daha dusuk fazlalik yeter.
                ev = bool(EXCESS_LOW and sim is not None and sim < SIM_LOW and self.last_excess >= EXCESS_LOW)
        if self.features is not None:
            self.features.append((t, cand, self.last_sim if cand else None, ratio, raw_level, clean_level, self.last_excess))
        self._prev_ev_level = clean_level if ev else 0.0
        self.hist.append((t, ev))
        ts = [a for a, e in self.hist if e]
        recent = [a for a in ts if t - a <= DUCK_SPAN]
        if len(recent) >= DUCK_NEED and ev:
            # JARVIS'i kisa sure kis: yanki duser, AEC cift konusmada kullanicinin sesini bastirmayi birakir, kanit hizla
            # birikir (gercek Gemini sesiyle olculdu: 0 dB kullanici 3,5 -> 1,5 sn; -8 dB kullanici kaciyordu -> 2-3 sn).
            # Tek kanit: hafif (~-7 dB, kisa); >=2 kanit: tam kisma. Yanlis tek kanit (yanki kacagi) sesi hafifce dalgalandirir.
            strong = len(ts) >= 3
            self._duck_until = max(self._duck_until, t + (DUCK_HOLD if strong else DUCK_HOLD_SOFT))
            self.duck_level = 0.18 if strong or (self.duck_level == 0.18 and t < self._duck_until) else DUCK_SOFT
        duck = t < self._duck_until
        if not duck:
            self.duck_level = DUCK_SOFT
        cut =len(ts) >= NEED and ts[-1] - ts[0] >= SPAN and t - self.last_cut > COOLDOWN
        if self._trace_path:
            self._trace.append([round(t, 3), int(voiced), int(cand), None if not cand or self.last_sim is None else round(self.last_sim, 2),
                                round(ratio, 2), round(raw_level), round(clean_level),
                                None if self.last_excess is None else round(self.last_excess, 1), None if fl is None else round(fl), int(ev), int(cut)])
            if len(self._trace) >= 60 or cut:
                try:
                    with open(self._trace_path, "a", encoding="utf-8") as f:
                        f.writelines(json.dumps(r) + "\n" for r in self._trace)
                except OSError:
                    pass
                self._trace.clear()
        if cut:
            self.last_cut = t
            self.first_evidence_frames = int(round((t - ts[0]) / (FRAME / RATE))) + 1
            with self.far.lock if self.far is not None else _NOLOCK:
                far_age = (t - self.far.end_t) if self.far is not None else None
            self.last_cut_info = {"benzerlikler": [None if v is None else round(v, 2) for v in self._sims[-NEED:]],
                                  "fazlalik": None if self.last_excess is None else round(self.last_excess, 1),
                                  "far_son_yazimdan_sn": None if far_age is None else round(far_age, 2)}
            self.hist.clear()
        return duck, cut
