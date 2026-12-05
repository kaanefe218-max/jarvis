"""Yerel "Hey JARVIS" algılayıcı (uyandırıcı için): openWakeWord'ün hazır `hey_jarvis` modeli, yalnız onnxruntime ile.

* Ses bilgisayardan çıkmaz, kaydedilmez; bu bir konuşma tanıyıcı/yapay zekâ beyni DEĞİL, tek bir ifadeyi tanıyan küçük sınıflandırıcıdır
  (beyin yine yalnız Gemini).
* openWakeWord paketi scipy/scikit-learn istediği için kullanılmadı; aynı akış (mel → Google speech_embedding → sınıflandırıcı)
  burada ≈60 satır. Modeller (Apache-2.0, github.com/dscripka/openWakeWord sürüm v0.5.1): `%APPDATA%\\JARVIS Temiz\\models\\oww\\`
  (melspectrogram.onnx, embedding_model.onnx, hey_jarvis_v0.1.onnx, silero_vad.onnx). Yoksa algılayıcı kapalıdır (çırpma sürer).
* Yanlış açılmaya karşı: puan ≥ ESIK (0,7) art arda 4 karede (80 ms'lik) + Silero VAD son ~0,5 sn'de gerçekten konuşma görmüş olmalı
  (klavye/fare/kapı gibi konuşma olmayan sesler burada elenir).
"""
from __future__ import annotations

import os
from collections import deque
from pathlib import Path

import numpy as np

CHUNK = 1280                 # 80 ms @16 kHz (modelin adımı)
ESIK = 0.7                   # sentetik denemede 0,5'te "hey Jason" açtı; 0,7 + 4 karede (320 ms) yanlış yok, gerçek ifade yakalanıyor
ART_ARDA = 4
VAD_ESIK = 0.5
K = 6                        # kişisel söz şablonu: 6 gömme karesi (≈0,5 sn ilerleme; her kare ≈0,78 sn sesi kapsar)
SON_PAY = 2                  # şablon bloğu sözün bittiği kareden 2 kare sonra biter (algılamada da aynı hizalama)


def hey_yolu() -> Path:
    env = os.environ.get("JARVIS_UYANDIRICI_HEY")
    return Path(env) if env else Path(os.environ.get("APPDATA", ".")) / "JARVIS Temiz" / "uyandirici_hey.json"


def hey_esik_ogren(pozitif: list[float], negatif_max: float) -> tuple[float | None, str]:
    """Kullanıcının kendi "Hey JARVIS" tepe puanlarından kişisel eşik. Gerçek sesle ölçüm (2026-12-05): 0,57 / 0,35 / 0,68
    (hazır eşik 0,7 hiç tutmadı; bilgisayar sesleri 0,98). Eşik konuşma/klavye/çırpmanın en yüksek puanının belirgin üstünde olmalı."""
    poz = sorted(p for p in pozitif if p is not None)
    taban = max(0.15, negatif_max + 0.1)
    if len(poz) >= 4 and poz[0] < taban:
        poz = poz[1:]                                                    # bir kötü deneme affedilir
    if len(poz) < 3:
        return None, f"yeterli 'Hey JARVIS' duyulmadi ({len(poz)})"
    alt = poz[0]
    if alt < taban:
        return None, (f"'Hey JARVIS' puanlarin ({', '.join('%.2f' % p for p in sorted(pozitif))}) konusma/klavye seslerinden "
                      f"(en cok {negatif_max:.2f}) yeterince ayrilmadi")
    esik = min(ESIK, negatif_max + (alt - negatif_max) * 0.5, alt * 0.85)
    esik = max(esik, taban)
    return round(esik, 3), (f"esik {esik:.2f} (senin puanlarin {', '.join('%.2f' % p for p in poz)}; "
                            f"konusma/klavye en cok {negatif_max:.2f})")


def hey_kaydet(esik: float, bilgi: str, yol: Path | None = None) -> None:
    import json
    yol = yol or hey_yolu()
    yol.parent.mkdir(parents=True, exist_ok=True)
    tmp = yol.with_suffix(".tmp")
    tmp.write_text(json.dumps({"esik": esik, "art_arda": 1, "bilgi": bilgi}, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, yol)


def hey_yukle(yol: Path | None = None) -> tuple[float, int] | None:
    import json
    try:
        d = json.loads((yol or hey_yolu()).read_text(encoding="utf-8"))
        e, n = float(d["esik"]), int(d.get("art_arda", 1))
        return (e, n) if 0.1 <= e <= 0.99 and 1 <= n <= 6 else None
    except Exception:  # noqa: BLE001
        return None


def ses_yolu() -> Path:
    env = os.environ.get("JARVIS_UYANDIRICI_SES")
    return Path(env) if env else Path(os.environ.get("APPDATA", ".")) / "JARVIS Temiz" / "uyandirici_ses.json"


def _norm(b: np.ndarray) -> np.ndarray:
    b = np.asarray(b, dtype=np.float32)
    b = b / (np.linalg.norm(b, axis=-1, keepdims=True) + 1e-6)          # kare başına
    v = b.reshape(-1)
    return v / (np.linalg.norm(v) + 1e-6)


def blok_cikar(kayit: list[tuple[np.ndarray, float]]) -> np.ndarray | None:
    """Bir "Jarvis" söyleyişi penceresindeki (gömme, enerji) karelerinden sözün sonuna hizalı K karelik blok."""
    if len(kayit) < K + SON_PAY + 1:
        return None
    en = np.array([e for _, e in kayit])
    tab = float(np.percentile(en, 20))
    esik = max(tab * 3.0, float(en.max()) * 0.3)
    konus = np.nonzero(en >= esik)[0]
    if not konus.size or en.max() < tab * 4.0:
        return None
    son = int(konus[-1]) + SON_PAY
    if son >= len(kayit) or son - K + 1 < 0:
        return None
    return np.stack([kayit[i][0] for i in range(son - K + 1, son + 1)])


class Sablon:
    """Kullanıcının kendi "Jarvis" söyleyişlerinden gömme şablonları (ses değil; modelin 96 sayılık özetleri). puan = en yakın kosinüs."""

    def __init__(self, bloklar, esik: float) -> None:
        self.T = np.stack([_norm(b) for b in bloklar])
        self.esik = float(esik)

    def puan(self, blok: np.ndarray) -> float:
        return float(np.max(self.T @ _norm(blok)))

    @staticmethod
    def ogren(pozitif: list, negatif: list) -> tuple["Sablon | None", str]:
        """Biri-dışarıda denemesi: her söyleyiş diğerlerine benzemeli, hiçbir negatif blok (klavye/konuşma/çırpma) eşiğe ulaşmamalı."""
        poz = [b for b in pozitif if b is not None]
        if len(poz) < 5:
            return None, f"yeterli 'Jarvis' duyulmadi ({len(poz)}; en az 5)"
        T = np.stack([_norm(b) for b in poz])
        S = T @ T.T
        np.fill_diagonal(S, -1.0)
        loo = S.max(axis=1)
        neg = np.array([float(np.max(T @ _norm(b))) for b in negatif]) if negatif else np.array([0.0])
        ust = float(neg.max())
        tut = [i for i in range(len(poz)) if loo[i] > ust + 0.03]
        if len(tut) < 5:
            return None, (f"'Jarvis' soyleyisleri diger seslerden yeterince ayrilmadi (en kotu konusma/klavye benzerligi {ust:.2f}, "
                          f"soyleyisler arasi {np.sort(loo)[::-1][:5].round(2).tolist()})")
        alt = float(np.min(loo[tut]))
        esik = ust + (alt - ust) * 0.4                                    # negatife değil söyleyişe yakın taraf: yanlış açılma daha kötü
        return Sablon([poz[i] for i in tut], esik), f"{len(tut)} soyleyis ogrenildi, esik {esik:.2f} (konusma/klavye en cok {ust:.2f})"

    def kaydet(self, yol: Path, bilgi: str) -> None:
        import json
        yol.parent.mkdir(parents=True, exist_ok=True)
        tmp = yol.with_suffix(".tmp")
        tmp.write_text(json.dumps({"K": K, "esik": self.esik, "sablon": self.T.round(5).tolist(), "bilgi": bilgi}), encoding="utf-8")
        os.replace(tmp, yol)

    @staticmethod
    def yukle(yol: Path | None = None) -> "Sablon | None":
        import json
        try:
            d = json.loads((yol or ses_yolu()).read_text(encoding="utf-8"))
            if int(d["K"]) != K:
                return None
            s = Sablon.__new__(Sablon)
            s.T = np.asarray(d["sablon"], dtype=np.float32)
            s.esik = float(d["esik"])
            return s if s.T.ndim == 2 and s.T.shape[1] == K * 96 else None
        except Exception:  # noqa: BLE001
            return None


def model_dir() -> Path:
    env = os.environ.get("JARVIS_OWW_DIR")
    if env:
        return Path(env)
    return Path(os.environ.get("APPDATA", ".")) / "JARVIS Temiz" / "models" / "oww"


def hazir(d: Path | None = None) -> bool:
    d = d or model_dir()
    return all((d / f).is_file() for f in ("melspectrogram.onnx", "embedding_model.onnx", "hey_jarvis_v0.1.onnx", "silero_vad.onnx"))


def _sess(path: Path):
    import onnxruntime as ort
    o = ort.SessionOptions()
    o.inter_op_num_threads = 1
    o.intra_op_num_threads = 1
    return ort.InferenceSession(str(path), sess_options=o, providers=["CPUExecutionProvider"])


class HeyJarvis:
    """feed(int16 dizisi) → o parçada "Hey JARVIS" algılandıysa True. Parça boyu serbest; içeride 80 ms'lik dilimlere bölünür."""

    def __init__(self, d: Path | None = None, esik: float = ESIK, sablon: "Sablon | None" = None, on_step=None,
                 art_arda: int = ART_ARDA) -> None:
        d = d or model_dir()
        self.esik = esik
        self.art_arda = art_arda
        self.sablon = sablon
        self.on_step = on_step                  # kalibrasyon: (gömme, enerji) her 80 ms
        self.mel = _sess(d / "melspectrogram.onnx")
        self.emb = _sess(d / "embedding_model.onnx")
        self.ww = _sess(d / "hey_jarvis_v0.1.onnx")
        self.vad = _sess(d / "silero_vad.onnx")
        self.ww_in = self.ww.get_inputs()[0].name
        self.n_feat = int(self.ww.get_inputs()[0].shape[1])          # 16 gömme (≈1,3 sn)
        self.reset()

    def reset(self) -> None:
        self.raw = np.zeros(0, dtype=np.int16)
        self.tail = np.zeros(480, dtype=np.int16)                        # mel penceresi için önceki 3×160 örnek
        self.melbuf = np.ones((76, 32), dtype=np.float32)
        rnd = np.random.default_rng(0).integers(-1000, 1000, 16000 * 4).astype(np.int16)
        spec = self._mel(rnd)
        self.feat = np.vstack([self._emb(spec[i:i + 76]) for i in range(0, spec.shape[0] - 75, 8)])
        self.scores: deque[float] = deque(maxlen=8)
        self.n = 0
        self.vad_h = np.zeros((2, 1, 64), dtype=np.float32)
        self.vad_c = np.zeros((2, 1, 64), dtype=np.float32)
        self.son_parca: deque = deque(maxlen=10)              # son 0,8 sn (VAD yalnız aday anda çalışır: işlemci)
        self.son_puan = 0.0
        self.son_sablon = 0.0
        self.neden = ""

    def _mel(self, x: np.ndarray) -> np.ndarray:
        out = self.mel.run(None, {"input": x.astype(np.float32)[None, :]})[0]
        return (np.squeeze(out) / 10.0 + 2.0).astype(np.float32)

    def _emb(self, window: np.ndarray) -> np.ndarray:
        return self.emb.run(None, {"input_1": window[None, :, :, None].astype(np.float32)})[0].reshape(1, -1)

    def _konusma_var(self) -> bool:
        self.vad_h = np.zeros((2, 1, 64), dtype=np.float32)
        self.vad_c = np.zeros((2, 1, 64), dtype=np.float32)
        return self._vad(np.concatenate(list(self.son_parca))) >= VAD_ESIK

    def _vad(self, x: np.ndarray) -> float:
        best = 0.0
        for i in range(0, len(x) - 511, 512):                            # Silero v4: 512 örneklik (32 ms) parçalar
            seg = (x[i:i + 512].astype(np.float32) / 32767.0)[None, :]
            out, self.vad_h, self.vad_c = self.vad.run(None, {"input": seg, "h": self.vad_h, "c": self.vad_c,
                                                              "sr": np.array(16000, dtype=np.int64)})
            best = max(best, float(np.squeeze(out)))
        return best

    def _step(self, chunk: np.ndarray) -> bool:
        x = np.concatenate([self.tail, chunk])
        self.tail = chunk[-480:]
        self.melbuf = np.vstack([self.melbuf, self._mel(x)])[-80:]
        e = self._emb(self.melbuf[-76:])
        self.feat = np.vstack([self.feat, e])[-max(self.n_feat, K):]
        if self.on_step is not None:
            self.on_step(e.reshape(-1), float(np.sqrt(np.mean(chunk.astype(np.float32) ** 2))))
        self.son_parca.append(chunk)
        self.n += 1
        if self.n <= 5:                                                  # ilk kareler güvenilmez (openWakeWord de sıfırlar)
            self.scores.append(0.0)
            return False
        p = float(np.squeeze(self.ww.run(None, {self.ww_in: self.feat[-self.n_feat:][None, :, :]})[0]))
        self.scores.append(p)
        self.son_puan = p
        son = list(self.scores)[-self.art_arda:]
        if all(s >= self.esik for s in son) and self._konusma_var():
            self.scores.clear()
            self.neden = "'Hey JARVIS' (puan %.2f)" % p
            return True
        if self.sablon is not None:
            q = self.sablon.puan(self.feat[-K:])
            self.son_sablon = q
            if q >= self.sablon.esik and self._konusma_var():
                self.neden = "'Jarvis' (sesin, benzerlik %.2f / esik %.2f)" % (q, self.sablon.esik)
                self.feat = self.feat.copy()
                self.n = 0                                              # aynı söz iki kez tetiklemesin
                return True
        return False

    def feed(self, pcm: np.ndarray) -> bool:
        self.raw = np.concatenate([self.raw, pcm.astype(np.int16)])
        hit = False
        while len(self.raw) >= CHUNK:
            c, self.raw = self.raw[:CHUNK], self.raw[CHUNK:]
            hit = self._step(c) or hit
        return hit
