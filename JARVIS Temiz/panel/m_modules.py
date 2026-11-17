"""Modul Yoneticisi: yuklu moduller, ac/kapat, durum, modul ayarlari, test sonuclari."""
from __future__ import annotations

import importlib
import os
import subprocess
import sys
import time
from pathlib import Path

from . import kit
from .base import Module
from .m_home import tk_row
from .tasks import Cancelled
from .theme import DIM, PANEL2

APP_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz"
ROOT = Path(__file__).resolve().parent.parent
RESULT_FILE = Path(os.environ.get("JARVIS_TEST_RESULT") or (APP_DIR / "test_sonucu.txt"))

# (python modulu, baslik, tur, kapatilabilir)
BACKEND = [
    ("bellek", "Kalıcı hafıza", "Arka uç", True),
    ("pc", "Bilgisayar kontrolü", "Arka uç", True),
    ("studio.voice", "Shorts Stüdyosu (sesli komutlar)", "Arka uç", True),
    ("router", "Araç yönlendirici", "Çekirdek", False),
    ("hava", "Hava durumu", "Arka uç", False),
    ("notlar", "Notlar / zamanlayıcı / takvim", "Arka uç", False),
    ("kripto", "Kripto verisi", "Arka uç", False),
    ("ekran", "Ekran analizi", "Arka uç", False),
    ("arastirma", "İnternet araştırması", "Arka uç", False),
    ("reels", "Reels üretimi", "Arka uç", False),
    ("shorts", "Basit Shorts", "Arka uç", False),
]
STATE_TR = {"ok": "Hazır", "busy": "Çalışıyor", "off": "Kapalı", "na": "Kullanılamıyor", "err": "Hata", "warn": "Dikkat"}


class ModuleManager(Module):
    ID, TITLE, ICON = "modules", "Modül Yöneticisi", "🧩"
    DESC = "Yüklü modüller ve durumları, açma/kapama, modül ayarları ve otomatik test sonuçları."

    def status(self):
        bad = [m for m in self.panel.modules if self.panel.statuses.get(m.ID, ("ok", ""))[0] == "err"]
        return ("err", f"{len(bad)} modülde hata") if bad else ("ok", f"{len(self.panel.modules)} panel modülü")

    # ---- yardimcilar
    @staticmethod
    def disabled_list() -> list:
        try:
            import router
            return list(router.setting_get("disabled_modules", []) or [])
        except Exception:  # noqa: BLE001
            return []

    def build(self, f):
        self.rows: dict[str, dict] = {}
        sc = kit.Scrolled(f)
        sc.pack(fill="both", expand=True)
        body = sc.inner
        c = kit.card(body, "Modüller")
        c.pack(fill="x", padx=12, pady=(10, 6))
        fr, self.tv = kit.tree(c, [("ad", "Modül", 170), ("tur", "Tür", 60), ("yuklu", "Yüklü", 44), ("acik", "Durum", 70),
                                   ("arac", "Araç", 40)], height=11)
        fr.pack(fill="x", padx=10)
        r = tk_row(c)
        self.button(r, "toggle", "Aç / Kapat", self.toggle, "primary")
        self.button(r, "settings", "Modül ayarları", self.open_settings)
        self.button(r, "refresh", "Durumu yenile", self.refresh)
        kit.lbl(c, "Arka uç modüllerinin kapatılması yeniden açılışta geçerlidir; panel modülleri hemen kapanır.", 8, DIM,
                bg=PANEL2, wraplength=380, justify="left").pack(anchor="w", padx=12, pady=(0, 8))

        c = kit.card(body, "Test sonuçları")
        c.pack(fill="x", padx=12, pady=(6, 12))
        r = tk_row(c)
        self.button(r, "run_tests", "Testleri çalıştır", self.run_tests, "primary")
        self.button(r, "stop_tests", "Durdur", lambda: self.say("Test durduruldu." if self.cancel("run_tests") else
                                                                  "Çalışan test yok.", "warn"))
        self.bar = kit.progress(c)
        self.bar.pack(fill="x", padx=10, pady=(2, 2))
        box, self.t_tests = kit.text_box(c, 9, mono=True)
        box.pack(fill="x", padx=10, pady=(4, 8))
        self.load_last_result()
        self.refresh()

    def refresh(self):
        self.tv.delete(*self.tv.get_children())
        self.rows.clear()
        dis = self.disabled_list()
        try:
            import araclar
            names = {d["name"] for d in araclar.DECLARATIONS}
        except Exception:  # noqa: BLE001
            names = set()
        for modname, title, kind, can in BACKEND:
            try:
                mod = sys.modules.get(modname) or importlib.import_module(modname)
                loaded = True
                tools = len([d for d in getattr(mod, "DECLARATIONS", []) if d["name"] in names])
            except Exception:  # noqa: BLE001
                loaded, tools = False, 0
            off = modname in dis
            iid = self.tv.insert("", "end", values=(title, kind, "✔" if loaded else "✘",
                                                    "Kapalı" if off else ("Açık" if loaded else "Yok"), tools or "-"))
            self.rows[iid] = {"key": modname, "can": can, "kind": "backend"}
        for m in self.panel.modules:
            st, text = self.panel.statuses.get(m.ID, ("off", ""))
            off = ("panel." + m.ID) in dis
            iid = self.tv.insert("", "end", values=(f"{m.ICON} {m.TITLE}", "Panel", "✔" if st != "err" else "✘",
                                                    "Kapalı" if off else STATE_TR.get(st, st), len(m.TOOLS) or "-"))
            self.rows[iid] = {"key": "panel." + m.ID, "can": m.ID not in ("modules", "settings", "home"), "kind": "panel",
                              "id": m.ID}
        self.say("Durum güncellendi.", "info")

    def _sel(self):
        s = self.tv.selection()
        return self.rows.get(s[0]) if s else None

    # ---- eylemler
    def toggle(self):
        r = self._sel()
        if not r:
            self.say("Önce bir modül seç.", "warn")
            return
        if not r["can"]:
            self.say("Bu modül kapatılamaz (çekirdek ya da diğer modüllerin dayanağı).", "warn")
            return
        import router
        dis = self.disabled_list()
        if r["key"] in dis:
            dis.remove(r["key"])
            msg = "Modül açıldı."
        else:
            if not self.ask("Modülü kapat", f"{r['key']} kapatılacak. İlgili sesli komutlar ve paneller çalışmayacak "
                                            "(istediğin an yeniden açabilirsin).", danger=False):
                return
            dis.append(r["key"])
            msg = "Modül kapatıldı."
        router.setting_set("disabled_modules", dis)
        self.panel.invalidate_disabled()
        self.say(msg + (" (Arka uç için yeniden açılış gerekir.)" if r["kind"] == "backend" else ""), "ok")
        self.panel.refresh_status()
        self.refresh()

    def open_settings(self):
        self.panel.show("settings")

    # ---- testler
    def load_last_result(self):
        try:
            kit.set_text(self.t_tests, RESULT_FILE.read_text(encoding="utf-8")[-3000:])
        except OSError:
            kit.set_text(self.t_tests, "Henüz test çalıştırılmadı. 'Testleri çalıştır'a bas (~1 dk).")

    def run_tests(self):
        py = Path(sys.executable)
        if py.name.lower().startswith("pythonw"):
            py = py.with_name("python.exe")

        def work(task):
            env = {**os.environ, "JARVIS_TEST_GUI": "0", "PYTHONIOENCODING": "utf-8"}
            task.update(5, "testler çalışıyor")
            proc = subprocess.Popen([str(py), "-m", "unittest", "discover", "-s", "tests"], cwd=str(ROOT), env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                    errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            out = []
            t0 = time.time()
            try:
                for line in proc.stdout:  # type: ignore[union-attr]
                    out.append(line)
                    task.update(min(95, 5 + (time.time() - t0) / 90 * 90), "testler çalışıyor")
                proc.wait()
                task.check()                   # durdurulduysa sonucu gosterme
            except Cancelled:
                proc.kill()
                raise
            text = "".join(out)
            try:
                RESULT_FILE.parent.mkdir(parents=True, exist_ok=True)
                RESULT_FILE.write_text(text, encoding="utf-8")
            except OSError:
                pass
            return text

        self.run("run_tests", "Testler çalışıyor", work, cancelable=True, on_ok=self._tests_done)

    def _tests_done(self, text):
        import re
        m = re.search(r"Ran (\d+) tests? in ([\d.]+)s", text)
        ok = bool(re.search(r"^OK", text, re.M))
        self.bar["value"] = 100
        kit.set_text(self.t_tests, text[-3000:])
        if m:
            self.say(f"{m.group(1)} test, {m.group(2)} sn: " + ("HEPSİ GEÇTİ ✔" if ok else "BAŞARISIZ TEST VAR ✘"),
                     "ok" if ok else "err")
        else:
            self.say("Test çıktısı okunamadı; ayrıntı aşağıda.", "err")

    def tick(self):
        if not self.built:
            return
        t = self.tasks.get("run_tests")
        if t is not None and t.state == "running":
            self.bar["value"] = t.progress
