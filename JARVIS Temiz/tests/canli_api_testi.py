"""ELLE ÇALIŞTIRILIR (unittest değildir; gerçek internet kullanır, Gemini kotası HARCAMAZ).

Evrensel API Ağı'ndaki her API'ye tek küçük gerçek istek atar, yönlendiricinin yedeğe geçişini gerçek servislerle dener ve
sonucu Markdown tablo olarak yazdırır (isteğe bağlı dosyaya).

    python tests/canli_api_testi.py [cikti.md]
"""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import api_ag  # noqa: E402


def main() -> int:
    t0 = time.time()
    rows = api_ag.health()
    lines = [f"Canlı API bağlantı testi — {time.strftime('%Y-%m-%d %H:%M')} (toplam {time.time() - t0:.1f} sn)", "",
             "| API | Yetenek | Sonuç | Süre (ms) | Kayıt | Not |", "|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['ad']} | {r['yetenek']} | {'✔' if r['ok'] else '✘'} | {r['ms']} | {r['kayit']} | {r['mesaj'][:60]} |")
    ok = sum(1 for r in rows if r["ok"])
    lines += ["", f"Başarılı: {ok}/{len(rows)}"]
    # yedeğe geçiş: Türkçe sorgu arXiv'de sonuçsuz → Crossref/OpenAlex
    r = api_ag.call("bilim_makale", q="sesli asistan gecikme", use_cache=False)
    lines.append(f"Yedek deneme (bilim_makale, Türkçe): kullanılan={r.get('api')} denenen={[d['api'] + ':' + d['sonuc'] for d in r['denenen']]}")
    r2 = api_ag.call("ansiklopedi", q="Gemini (sohbet robotu)")
    lines.append(f"Önbellek deneme: ilk={r2.get('onbellek')} ikinci={api_ag.call('ansiklopedi', q='Gemini (sohbet robotu)').get('onbellek')}")
    text = "\n".join(lines)
    print(text)
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(text + "\n", encoding="utf-8")
    return 0 if ok == len(rows) else 1


if __name__ == "__main__":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    sys.exit(main())
