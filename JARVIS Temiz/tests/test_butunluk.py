"""Proje butunlugu: tum kaynak dosyalari derlenir, modullerin cogu iceri alinir, panelde islevsiz (komutsuz) dugme kalmaz,
pasif dugmeler 'Henüz kullanılamıyor' der, Gemini arac tanimlari ile isleyiciler birbirine uyar, Gemini'ye bagli olmayan kodun
yeni bagimlilik getirmedigi (yalniz standart/kurulu paketler) denetlenir."""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import ast
import importlib
import os
import py_compile
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_panel  # noqa: E402  (ortam degiskenleri + PanelTestBase)
from test_panel import PanelTestBase  # noqa: E402

import tkinter as tk  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
# betik gibi davranan dosyalar (iceri alinca calisirlar: ekran_al JARVIS'i tam ekran acip ekran goruntusu alir!)
SKIP_IMPORT = {"reels_test", "baslat", "ekran_al", "ozet_sayfa"}


def py_files():
    for p in sorted(ROOT.rglob("*.py")):
        rel = p.relative_to(ROOT)
        if any(part in ("__pycache__", "tests", ".claude", "calisma") for part in rel.parts):
            continue
        yield p


class Derleme(unittest.TestCase):
    def test_tum_dosyalar_derlenir(self):
        bad = []
        for p in list(py_files()) + sorted((ROOT / "tests").glob("*.py")):
            try:
                py_compile.compile(str(p), cfile=os.path.join(tempfile.gettempdir(), "jarvis_pyc_test.pyc"), doraise=True)
            except py_compile.PyCompileError as exc:
                bad.append(f"{p.name}: {exc.msg[:120]}")
        self.assertEqual(bad, [])

    def test_modulleri_iceri_alinir(self):
        failed = []
        for p in py_files():
            rel = p.relative_to(ROOT).with_suffix("")
            name = ".".join(rel.parts)
            if name.endswith(".__init__"):
                name = name[:-9]
            if name in SKIP_IMPORT or name.split(".")[-1] in SKIP_IMPORT:
                continue
            try:
                importlib.import_module(name)
            except Exception as exc:  # noqa: BLE001
                failed.append(f"{name}: {type(exc).__name__}: {str(exc)[:100]}")
        self.assertEqual(failed, [])

    def test_ucuncu_taraf_bagimliliklar_bilinen_listede(self):
        """Yeni (onaysiz) bagimlilik sessizce eklenmesin: bilinen paketler disinda ust duzey import varsa uyar."""
        local = {p.stem for p in ROOT.glob("*.py")} | {"studio", "panel", "tests", "neural", "dizi", "genesis", "otonom"}
        std = set(sys.stdlib_module_names)
        known = {"google", "numpy", "PIL", "cv2", "pyaudio", "livekit", "psutil", "win32api", "win32con", "win32gui", "win32process",
                 "win32clipboard", "pythoncom", "pywintypes", "edge_tts", "imageio_ffmpeg", "webrtcvad", "faster_whisper", "ctranslate2",
                 "yt_dlp", "av", "requests", "scenedetect", "torch", "onnxruntime", "winsound", "win32ui", "comtypes", "pycaw", "keyboard", "mss",
                 "pyautogui", "pynput", "win32com", "wmi", "yaml", "certifi", "tzdata", "nvidia", "soundfile", "scipy", "pygame",
                 "openai", "httpx", "websockets", "pyperclip", "bs4", "lxml", "duckduckgo_search", "ddgs", "tkinterdnd2", "ollama",
                 "_winapi", "msvcrt", "winreg", "kokoro_onnx",
                 "evren_api"}   # 2026-11-28 bilincli: %LOCALAPPDATA%\EVREN-Claude\ (dis klasor), gorev_yurutucu istege bagli yukler; yoksa EVREN gecisi kapali
        unknown = {}
        for p in py_files():
            tree = ast.parse(p.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                mods = []
                if isinstance(node, ast.Import):
                    mods = [a.name.split(".")[0] for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    mods = [node.module.split(".")[0]]
                for m in mods:
                    if m not in std and m not in local and m not in known:
                        unknown.setdefault(m, p.name)
        self.assertEqual(unknown, {}, "bilinmeyen ust duzey bagimlilik: yeni paket ise kasitli eklendigini dogrula ve listeye al")

    def test_kullanilmayan_ice_aktarim_sayisi_sinirli(self):
        """Ozel kalite olcusu: dosya basina kullanilmayan 'import X' sayisi (yan etki importlari ve __init__ haric) kabul edilebilir olmali."""
        total = []
        for p in py_files():
            if p.name == "__init__.py":
                continue
            src = p.read_text(encoding="utf-8")
            tree = ast.parse(src)
            names = {}
            for node in tree.body:
                if isinstance(node, ast.Import):
                    for a in node.names:
                        names[(a.asname or a.name).split(".")[0]] = node.lineno
                elif isinstance(node, ast.ImportFrom) and node.module != "__future__":
                    for a in node.names:
                        names[a.asname or a.name] = node.lineno
            used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | \
                   {n.value.id for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)}
            lines = src.splitlines()
            for name, ln in names.items():
                if name not in used and "noqa" not in lines[ln - 1] and f'"{name}"' not in src and f"'{name}'" not in src:
                    total.append(f"{p.name}:{ln} {name}")
        self.assertLessEqual(len(total), 25, "cok sayida kullanilmayan import: " + ", ".join(total[:40]))


class VeriYalitimi(unittest.TestCase):
    def test_testler_gercek_appdata_dosyalarina_yazmaz(self):
        r"""Test sirasinda iceri alinmis modullerin dosya yollari GERCEK %APPDATA%\JARVIS Temiz altinda olmamali (kullanici verisi korunur)."""
        import importlib
        real = (Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz").resolve()
        importlib.import_module("ajan")
        importlib.import_module("bellek")
        importlib.import_module("router")
        leaks = []
        for name, mod in sorted(sys.modules.items()):
            f = getattr(mod, "__file__", None) or ""
            if not f or Path(f).resolve().parent not in (ROOT, ROOT / "panel", ROOT / "studio"):
                continue
            for attr, val in vars(mod).items():
                if isinstance(val, Path) and any(k in attr for k in ("FILE", "DB_PATH", "PENDING", "LOG")):
                    try:
                        inside = real in val.resolve().parents or val.resolve() == real
                    except OSError:
                        continue
                    if inside:
                        leaks.append(f"{name}.{attr}")
        # notlar.DATA_FILE ve benzeri sabit yollar: testlerde sahte/gecici olmali ya da hic yazilmamali
        self.assertEqual([x for x in leaks if x not in KNOWN_FIXED_PATHS], [], "gercek veri yoluna bagli sabitler (test izolasyonu eksik)")


# Bilincli olarak sabit kalan, testlerde yazilmadigi dogrulanmis yollar (yeni sabit eklenirse izolasyon dusunulmeli)
KNOWN_FIXED_PATHS = {"notlar.DATA_FILE", "hafiza.FILE", "yedek.LOG_FILE", "jarvis.KEY_FILE", "jarvis.SETTINGS_FILE"}   # yalniz okunur; her tam kosuda dizin farki ile dogrulanir


class AracTanimlari(unittest.TestCase):
    def test_bildirimler_ve_isleyiciler_uyumlu(self):
        import araclar
        decl_names = []
        for group in araclar.DECLARATIONS:
            decl_names.append(group["name"] if isinstance(group, dict) and "name" in group else None)
        decl = [n for n in decl_names if n]
        self.assertGreater(len(decl), 30)
        missing = [n for n in decl if n not in araclar.HANDLERS]
        core_src = (ROOT / "jarvis.py").read_text(encoding="utf-8")
        # HANDLERS'ta olmayanlar (harita, konum, kripto, ekran) Core icinde ozel islenir: gercekten orada islendigini dogrula
        unhandled = [n for n in missing if f'fc.name == "{n}"' not in core_src]
        self.assertEqual(unhandled, [], "bildirimi olup hicbir yerde islenmeyen arac")
        self.assertEqual(len(decl), len(set(decl)), "ayni arac adi iki kez bildirilmis")

    def test_arac_aciklamalari_kisa(self):
        """Her arac tanimi Gemini baglanti baglamini buyutur: toplam boyut sinirli kalmali."""
        import json
        import araclar
        size = len(json.dumps(araclar.DECLARATIONS, ensure_ascii=False))
        self.assertLess(size, 60000, f"arac tanimlari {size} karakter: aciklamalari kisalt")


class DugmeBaglantilari(PanelTestBase):
    def _buttons_in(self, widget):
        for ch in widget.winfo_children():
            if isinstance(ch, tk.Button):
                yield ch
            yield from self._buttons_in(ch)

    def test_hicbir_dugme_komutsuz_degil(self):
        dead = []
        for m in self.panel.modules:
            self.panel.show(m.ID)
            self.root.update()
            if m.frame is None or m.error:
                continue
            for b in self._buttons_in(m.frame):
                if not str(b.cget("command")).strip():
                    dead.append(f"{m.ID}: '{b.cget('text')}'")
        self.assertEqual(dead, [], "komutu olmayan (islevsiz) dugmeler")

    def test_pasif_dugmeler_kullanilamiyor_yazar(self):
        for m in self.panel.modules:
            self.panel.show(m.ID)
            for key, b in m.na_buttons.items():
                self.assertEqual(str(b.cget("state")), "disabled", f"{m.ID}.{key}")
                self.assertIn("Henüz kullanılamıyor", b.cget("text"), f"{m.ID}.{key}")

    def test_kayitli_dugmeler_gercekten_var(self):
        for m in self.panel.modules:
            self.panel.show(m.ID)
            for key, b in m.buttons.items():
                self.assertTrue(b.winfo_exists(), f"{m.ID}.{key}")
                self.assertTrue(str(b.cget("command")).strip(), f"{m.ID}.{key}")

    def test_ayarlar_menusu_satirlari_bagli(self):
        for mid, r in self.panel.rows.items():
            self.assertTrue(r["title"].bind("<Button-1>"), mid)
        for key, r in self.panel.extra_rows.items():
            self.assertTrue(r["title"].bind("<Button-1>"), key)
            self.assertTrue(callable(getattr(self.app, r["attr"], None)) or key in ("memory_win", "dizi_win"), key)

    def test_baslik_denetimleri_var(self):
        self.mod("home")
        self.panel.host.redraw()
        self.assertEqual(set(self.panel.host._ctl), {"min", "restore", "close"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
