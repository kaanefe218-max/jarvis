"""CANLI hibrit saglayici gecis testi (elle; GERCEK EVREN API'si, ucretsiz kota harcar, ~3-8 dk).

Claude tarafi SIMULE edilir (bu bilgisayarda CLI girisi yok ve kota bilerek bitirilemez):
  tur 1  "Claude" word_count'u duzeltir, commit eder, DURUM: DEVAM
  tur 2  "Claude" kota sinirina takilir (yenilenme ~15 sn sonra)       -> yurutucu EVREN'e gecer
  EVREN  GERCEK Claude Code + EVREN modeli kaldigi yerden slugify'i duzeltir (izole worktree, gercek testler)
  sonra  yenilenme zamani gecince yurutucu Claude'a doner: "Claude" devir notunu alir, README adimini yapar, TAMAM
Dogrulama: `python -m unittest` worktree'de GERCEKTEN kosulur; ana kopya degismemeli; birlestirme yapilmaz.
Kullanim: python tests/canli_hibrit_gecis.py     Sonuc: %TEMP%\\hibrit_gecis\\<zaman>\\sonuc.json
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = Path(os.environ.get("TEMP", ".")) / "hibrit_gecis" / time.strftime("%Y%m%d-%H%M%S")   # her kosu yeni klasor (git nesneleri salt okunur)

METIN_BOZUK = '''def word_count(s):
    return len(s.split(" "))


def slugify(s):
    return s.lower().replace(" ", "-")
'''
METIN_WC_FIXED = '''def word_count(s):
    return len(s.split())


def slugify(s):
    return s.lower().replace(" ", "-")
'''
TESTS = '''import unittest
from metin import word_count, slugify


class T(unittest.TestCase):
    def test_wc(self):
        self.assertEqual(word_count("  iki   kelime "), 2)
        self.assertEqual(word_count(""), 0)

    def test_slug_turkce(self):
        self.assertEqual(slugify("Çağrı Işık Gönül Şükrü"), "cagri-isik-gonul-sukru")

    def test_slug_noktalama(self):
        self.assertEqual(slugify("  Merhaba, Dünya!!  2026 "), "merhaba-dunya-2026")

    def test_slug_bos(self):
        self.assertEqual(slugify("---"), "")


if __name__ == "__main__":
    unittest.main()
'''

SIM = r'''
import json, os, sys, pathlib, subprocess, time
work = pathlib.Path(sys.argv[1]); real = sys.argv[2]; args = sys.argv[3:]
if os.environ.get("ANTHROPIC_BASE_URL", "").startswith("https://evren-llmapi"):
    sys.exit(subprocess.run([real] + args).returncode)          # EVREN: GERCEK Claude Code
st = work / "sim_claude.json"; s = json.loads(st.read_text()) if st.exists() else {"n": 0, "prompts": []}
prompt = args[args.index("-p") + 1]; s["prompts"].append(prompt); n = s["n"]; s["n"] += 1; st.write_text(json.dumps(s))
sid = args[args.index("--session-id") + 1] if "--session-id" in args else args[args.index("--resume") + 1]
def out(text, err=False):
    print(json.dumps({"type": "result", "is_error": err, "result": text, "session_id": sid, "usage": {"input_tokens": 0, "output_tokens": 0}}))
    sys.exit(1 if err else 0)
if n == 0:
    pathlib.Path("metin.py").write_text(json.loads(os.environ["SIM_WC"]), encoding="utf-8")
    subprocess.run(["git", "add", "-A"]); subprocess.run(["git", "commit", "-qm", "word_count duzeltildi (Claude, tur 1)"])
    out("word_count duzeltildi.\nDURUM: DEVAM\nSON_ADIM: word_count split() ile duzeltildi, commit\nTEST: test_wc gecti, slugify testleri kirmizi\n"
        "SIRADAKI: slugify'i Turkce karakter ve noktalama destekleyecek sekilde duzelt\nKARAR: word_count icin split() (bosluk turu fark etmez)")
if n == 1:
    out("Claude AI usage limit reached|%d" % int(float(os.environ["SIM_RESET"])), err=True)
ok = "GOREV DEVRI" in prompt and "EVREN" in prompt
pathlib.Path("README.md").write_text("# metin\nword_count ve slugify (Turkce destekli).\n", encoding="utf-8")
subprocess.run(["git", "add", "-A"]); subprocess.run(["git", "commit", "-qm", "README (Claude, geri donus)"])
out(("Devir notunu aldim, EVREN'in isini git ile dogruladim. README eklendi.\nDURUM: TAMAM\n" if ok else "Devir notu YOK\nDURUM: BEKLEMEDE devir notu gelmedi\n")
    + "SON_ADIM: README eklendi\nTEST: python -m unittest\nSIRADAKI: -")
'''


def main() -> int:
    py = sys.executable
    repo = WORK / "depo"
    repo.mkdir(parents=True)
    for args in (["init", "-q", "-b", "ana"], ["config", "user.email", "t@t"], ["config", "user.name", "t"]):
        subprocess.run(["git", *args], cwd=repo, check=True)
    (repo / "metin.py").write_text(METIN_BOZUK, encoding="utf-8")
    (repo / "test_metin.py").write_text(TESTS, encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-qm", "bozuk surum"], cwd=repo, check=True)
    (WORK / "sim.py").write_text(SIM, encoding="utf-8")
    real = None
    for p in sorted(Path(os.environ["APPDATA"]).glob("Claude/claude-code/*/*/claude.exe"), key=lambda p: p.stat().st_mtime, reverse=True):
        real = str(p)
        break
    os.environ.update({"JARVIS_GOREV_DIR": str(WORK / "durum"), "JARVIS_CLAUDE_CMD": "|".join([py, str(WORK / "sim.py"), str(WORK), real]),
                       "SIM_WC": json.dumps(METIN_WC_FIXED), "SIM_RESET": str(time.time() - 45)})
    sys.path.insert(0, str(ROOT))
    import gorev_yurutucu as g
    ok, why = g.evren_ready()
    if not ok:
        print("EVREN kullanilamiyor, test yapilmadi:", why)
        return 2
    g.add("metin modulunu duzelt",
          "metin.py'deki word_count ve slugify fonksiyonlarini test_metin.py testlerini gecirecek sekilde duzelt. slugify: Turkce "
          "harfleri (c g i o s u) ASCII'ye cevir, kucuk harf, harf/rakam disindakileri tek '-' yap, bastaki/sondaki '-' sil. "
          "Is uc asamali: (1) word_count, (2) slugify, (3) README.md. Her turda YALNIZ BIR asama yap ve commit et; (3) bitmeden TAMAM deme.",
          str(repo), dogrulama=f'"{py}" -m unittest -q test_metin')
    t0 = time.time()
    res = g.loop(max_runs=8, timeout=1200)
    q = g.load()
    t = q["gorevler"][0]
    sim = json.loads((WORK / "sim_claude.json").read_text())
    wt = Path(t.get("calisma") or repo)
    v = subprocess.run([py, "-m", "unittest", "-q", "test_metin"], cwd=wt, capture_output=True, text=True)
    out = {"sonuc": res, "sure_sn": round(time.time() - t0), "durum": t["durum"],
           "saglayici_sirasi": [h["saglayici"] + ":" + h["tur"] for h in t["gecmis"]],
           "evren_tokenlari": [h.get("token") for h in t["gecmis"] if h["saglayici"] == "evren"],
           "kararlar": t.get("kararlar"), "dal": t.get("dal"),
           "worktree_testleri": "GECTI" if v.returncode == 0 else "BASARISIZ: " + (v.stderr[-400:]),
           "ana_kopya_degismedi": (repo / "metin.py").read_text(encoding="utf-8") == METIN_BOZUK,
           "claude_donuste_devir_notu": any("GOREV DEVRI" in p and "EVREN" in p for p in sim["prompts"][2:]),
           "git_log": subprocess.run(["git", "log", "--oneline", "-8"], cwd=wt, capture_output=True, text=True).stdout.strip().splitlines(),
           "ilerleme": g.progress_tail(30).splitlines()}
    (WORK / "sonuc.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1))
    good = (t["durum"] == "dogrulandi" and v.returncode == 0 and out["ana_kopya_degismedi"]
            and "evren" in " ".join(out["saglayici_sirasi"]))
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
