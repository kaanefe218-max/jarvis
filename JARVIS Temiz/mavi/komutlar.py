"""Arayüz komutları → MEVCUT işlevler (adaptör). Arayüz hiçbir iş mantığı içermez; her düğme/komut buradan geçer.

`Hub`, `jarvis.App`'in verdiği geri çağrılarla (`host`) çalışır; geri çağrı yoksa komut "yapılamadı" döner (çökmez).
Dış dünyayı etkileyen işlemler (yayın, hesap, silme) buradan DOĞRUDAN yapılmaz: mevcut onay/güvenlik akışlarına (neural
onay kuyruğu, `onay.STRICT`) gider. Anahtar değerleri yanıtlara ve kayıtlara yazılmaz.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable, Optional

from . import ayarlar_api, durum, tanilama

log = logging.getLogger("jarvis.mavi.komutlar")

NEURAL_ACTIONS = {"pause", "resume", "cancel", "retry", "pause_all", "estop", "release", "approve", "deny", "submit"}


class Hub:
    def __init__(self, state: Optional[durum.State] = None, host: Optional[dict] = None) -> None:
        self.state = state or durum.get()
        self.host: dict = host or {}
        self.rapor: Optional[tanilama.Rapor] = None
        self._rapor_ev = threading.Event()
        self._spoken = False
        self.engine_fn: Optional[Callable] = None      # neural motoru (gecikmeli)
        self.media: dict = {}                          # önizleme izin listesi: kimlik → gerçek dosya yolu (yalnız host'un bildirdikleri)

    # ------------------------------------------------------------------ yardımcılar
    def _call(self, name: str, *a, **kw):
        fn = self.host.get(name)
        if fn is None:
            return None
        return fn(*a, **kw)

    def _engine(self):
        try:
            return self.engine_fn() if self.engine_fn else None
        except Exception:  # noqa: BLE001
            return None

    # ------------------------------------------------------------------ tanılama (açılışta arka planda)
    def tanilama_baslat(self, ctx: dict) -> None:
        def run():
            try:
                self.rapor = tanilama.calistir(tanilama.varsayilan(ctx))
            except Exception as exc:  # noqa: BLE001
                log.exception("tanılama")
                r = tanilama.Rapor()
                r.kontroller.append({"id": "tanilama", "ad": "Açılış tanılaması", "durum": tanilama.FAIL,
                                     "detay": type(exc).__name__, "zorunlu": True, "ms": 0, "onarildi": False})
                self.rapor = r
            self.state.set(tanilama=self.rapor.dict())
            self._rapor_ev.set()
        threading.Thread(target=run, daemon=True, name="mavi-tanilama").start()

    def genesis_bitti(self) -> str:
        """Sayfa çember çingini çaldıktan sonra çağırır: tanılama sonucuna göre (yalan söylemeden) sesli selam."""
        self.state.set(acilis="tamam")
        if self._spoken:
            return "zaten söylendi"
        self._spoken = True

        def speak():
            self._rapor_ev.wait(10.0)
            r = self.rapor
            text = r.konusma() if r is not None else "Tanılama tamamlanamadı, efendim."
            self._call("say", text)
        threading.Thread(target=speak, daemon=True, name="mavi-selam").start()
        return "tamam"

    # ------------------------------------------------------------------ komut dağıtıcı
    def dispatch(self, body: dict) -> dict:
        a = str(body.get("action") or "")
        try:
            fn = getattr(self, "c_" + a, None)
            if fn is not None:
                r = fn(body)
                return r if isinstance(r, dict) else {"ok": True, "mesaj": str(r or "tamam")}
            if a in NEURAL_ACTIONS:
                return self._neural(a, body)
        except Exception as exc:  # noqa: BLE001
            log.exception("komut %s", a)
            return {"ok": False, "mesaj": f"{type(exc).__name__}"}
        return {"ok": False, "mesaj": "Bilinmeyen komut."}

    # ---- sohbet ve cihazlar
    def c_mesaj(self, b: dict) -> dict:
        text = str(b.get("text") or "").strip()[:2000]
        if not text:
            return {"ok": False, "mesaj": "boş mesaj"}
        if self.state.data["uyku"]:
            self.c_uyan({})
        self.state.add_line("user", text)
        ok = self._call("send_text", text)
        return {"ok": bool(ok), "mesaj": "gönderildi" if ok else "JARVIS şu an bağlı değil"}

    def c_mik(self, b: dict) -> dict:
        on = b.get("on")
        muted = self._call("set_mic", None if on is None else (not bool(on)))
        if muted is None:
            return {"ok": False, "mesaj": "mikrofon denetimi yok"}
        self.state.set(mik_sessiz=bool(muted))
        return {"ok": True, "mik_sessiz": bool(muted)}

    def c_kamera(self, b: dict) -> dict:
        on = self._call("set_camera", None if b.get("on") is None else bool(b.get("on")))
        if on is None:
            return {"ok": False, "mesaj": "kamera denetimi yok"}
        self.state.set(kamera=bool(on))
        return {"ok": True, "kamera": bool(on)}

    # ---- yaşam döngüsü
    def c_uyku(self, b: dict) -> dict:
        self.state.sleep()
        self._call("sleep", True)
        return {"ok": True}

    def c_uyan(self, b: dict) -> dict:
        self.state.wake()
        self._call("sleep", False)
        self._call("say", "Dinliyorum, efendim.")
        return {"ok": True}

    def c_kapat(self, b: dict) -> dict:
        """Kapanış: 'İyi geceler, efendim.' → arayüz kararır → uygulama kapanır (App.quit)."""
        self.state.shutdown()
        self._call("say", "İyi geceler, efendim.")
        self._call("quit_later", 4.2)
        return {"ok": True}

    def c_mini(self, b: dict) -> dict:
        r = self._call("mini", bool(b.get("on", True)))
        return {"ok": r is not None, "mesaj": "mini çekirdek" if r else "mini pencere yok"}

    def c_odak(self, b: dict) -> dict:
        on = bool(b.get("on"))
        self.state.set(odak=on)
        ayarlar_api.set_value("mavi_odak", on)
        return {"ok": True}

    def c_tam_ekran(self, b: dict) -> dict:
        on = bool(b.get("on"))
        ayarlar_api.set_value("mavi_tam_ekran", on)
        self._call("fullscreen", on)
        return {"ok": True}

    def c_cerceve(self, b: dict) -> dict:
        try:
            self._call("frame", int(b.get("ust") or 0), int(b.get("yan") or 0))
        except (TypeError, ValueError):
            return {"ok": False}
        return {"ok": True}

    def c_genesis_bitti(self, b: dict) -> dict:
        return {"ok": True, "mesaj": self.genesis_bitti()}

    def c_gl_hata(self, b: dict) -> dict:
        """Sayfa WebGL başlatamadı: kayda yazılır, App eski arayüze dönebilir (geri dönüş)."""
        log.warning("mavi arayüz WebGL başlatamadı: %s", str(b.get("hata"))[:120])
        self._call("gl_hata", str(b.get("hata"))[:120])
        return {"ok": True}

    def c_kalite_bildir(self, b: dict) -> dict:
        log.info("mavi çekirdek kalitesi otomatik düşürüldü: %s (kare %s ms)", b.get("kalite"), b.get("ms"))
        return {"ok": True}

    # ---- ayarlar
    def c_ayar_yaz(self, b: dict) -> dict:
        ok, v = ayarlar_api.set_value(str(b.get("anahtar") or ""), b.get("deger"))
        if ok:
            self.state.set(ayar=ayarlar_api.get_all())
            self._call("ayar_degisti", b.get("anahtar"), v)
        return {"ok": ok, "mesaj": "kaydedildi" if ok else str(v), "deger": v if ok else None}

    def c_anahtar_yaz(self, b: dict) -> dict:
        sid = str(b.get("id") or "")
        if sid == "gemini":
            r = self._call("change_key")
            return {"ok": r is not None, "mesaj": "Gemini anahtarı penceresi açıldı" if r is not None else "yapılamadı"}
        ok, m = ayarlar_api.set_key(sid, str(b.get("deger") or ""))
        return {"ok": ok, "maske": m if ok else "", "mesaj": "kaydedildi" if ok else m}

    def c_anahtar_sil(self, b: dict) -> dict:
        ok, m = ayarlar_api.delete_key(str(b.get("id") or ""))
        return {"ok": ok, "mesaj": m}

    def c_modul(self, b: dict) -> dict:
        ok, m = ayarlar_api.set_module(str(b.get("id") or ""), bool(b.get("acik")))
        return {"ok": ok, "mesaj": m}

    def c_yedek(self, b: dict) -> dict:
        return {"ok": True, "mesaj": ayarlar_api.backup_now()}

    def c_yedek_klasoru(self, b: dict) -> dict:
        return {"ok": bool(self._call("open_backup_dir")), "mesaj": "açıldı"}

    # ---- video stüdyosu: üretim MEVCUT sistemlere (Gemini araç seçimi + onay kuralları) devredilir
    PRODUCE = {
        "shorts": "YouTube Shorts (dikey kısa video) hazırla",
        "reels": "Instagram Reels videosu hazırla",
        "tiktok": "TikTok için dikey kısa video hazırla",
        "animasyon": "Özgün bir animasyon dizisi bölümü oluştur",
        "film": "Özgün bir film/dizi bölümü oluştur",
    }

    def c_uret(self, b: dict) -> dict:
        tip = str(b.get("tip") or "")
        if tip == "uzun_video":
            return {"ok": False, "mesaj": "8 dakikalık uzun video hattı henüz yok; Film / dizi bölümü uzun biçim üretir."}
        base = self.PRODUCE.get(tip)
        if base is None:
            return {"ok": False, "mesaj": "Bilinmeyen üretim türü."}
        konu = str(b.get("konu") or "").strip()[:200]
        dil = str(b.get("dil") or "İngilizce")[:20]
        bicim = str(b.get("bicim") or "")[:30]
        coz = str(b.get("coz") or "")[:10]
        text = f"{base}. " + (f"Konu: {konu}. " if konu else "Konuyu sen seç. ") + f"İçerik dili {dil}, biçim {bicim}, çözünürlük {coz}."
        ok = self._call("send_text", text)
        return {"ok": bool(ok), "mesaj": "İstek JARVIS'e iletildi; üretim başlayınca aşamalar burada görünür." if ok else "JARVIS şu an bağlı değil."}

    def c_yayin_sor(self, b: dict) -> dict:
        """Yayın doğrudan yapılmaz: mevcut 'paylaşayım mı?' onay akışı JARVIS üzerinden başlar."""
        ok = self._call("send_text", "Hazır videoyu kanalımda paylaşmak için yayın paketini göster ve paylaşayım mı diye sor.")
        return {"ok": bool(ok), "mesaj": "JARVIS'e iletildi; onayı sen vereceksin." if ok else "JARVIS şu an bağlı değil."}

    def media_id(self, path: str) -> str:
        """Gerçek bir üretim dosyasını önizleme için kaydeder (yalnız bilinen medya uzantıları)."""
        import hashlib
        from pathlib import Path
        p = Path(path)
        if p.suffix.lower() not in (".mp4", ".webm", ".mp3", ".wav", ".m4a") or not p.is_file():
            return ""
        mid = hashlib.sha1(str(p).encode("utf-8")).hexdigest()[:16]
        self.media[mid] = str(p)
        return mid

    # ---- paneller
    def c_panel_kapat(self, b: dict) -> dict:
        self.state.close_panel(str(b.get("id") or ""))
        return {"ok": True}

    def c_studyo_ac(self, b: dict) -> dict:
        r = self._call("open_studio_native")
        return {"ok": bool(r)}

    # ---- ajan/görev (Neural motoru): mevcut güvenlik ve onay kuralları geçerli
    def _neural(self, a: str, b: dict) -> dict:
        eng = self._engine()
        if eng is None:
            return {"ok": False, "mesaj": "Merkezi zekâ hazır değil."}
        tid = b.get("task_id") or None
        if a == "pause":
            m = eng.pause(tid)
        elif a == "resume":
            m = eng.resume(tid)
        elif a == "cancel":
            m = eng.cancel(tid)
        elif a == "retry":
            m = eng.retry_failed(tid)
        elif a == "pause_all":
            m = eng.pause_all()
        elif a == "estop":
            m = eng.emergency_stop()
        elif a == "release":
            m = eng.release()
        elif a in ("approve", "deny"):
            m = eng.decide(str(b.get("id") or ""), a == "approve", "arayuz")
        else:  # submit
            r = eng.submit(str(b.get("goal") or "")[:500], origin="arayuz")
            m = r.get("mesaj") or f"Görev oluşturuldu: {r.get('baslik')} ({r.get('mod')})"
        return {"ok": True, "mesaj": str(m)}


_HUB: Optional[Hub] = None
_L = threading.Lock()


def get() -> Hub:
    global _HUB
    with _L:
        if _HUB is None:
            _HUB = Hub()
        return _HUB
