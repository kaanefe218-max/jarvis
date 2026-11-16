"""Riskli islemler icin sesli onay mekanizmasi.

Silme gibi geri alinamayan bir islem istendiginde arac HEMEN calismaz; bekleyen islemi kaydeder ve
kullaniciya sormasi icin metin doner. Kullanici 'evet' derse Gemini confirm_action(yes=true) cagirir ve
islem ancak o zaman calisir. 'hayir' ya da yeni bir istek bekleyen islemi iptal eder.
"""
from __future__ import annotations

import threading

_lock = threading.Lock()
_pending: dict | None = None


def request(tool: str, args: dict, question: str) -> str:
    global _pending
    with _lock:
        _pending = {"tool": tool, "args": dict(args or {})}
    return (f"ONAY GEREKİYOR. Kullanıcıya şunu sor: {question} "
            "Kullanıcı 'evet' derse confirm_action(yes=true), 'hayır' derse confirm_action(yes=false) çağır. "
            "Onay gelmeden işlemi tekrar çağırma.")


def confirm(yes: bool = False, **_) -> str:
    global _pending
    with _lock:
        pending, _pending = _pending, None
    if not pending:
        return "Bekleyen bir işlem yok."
    if not yes:
        return "Tamam, işlemi iptal ettim."
    import araclar
    args = dict(pending["args"])
    args["confirmed"] = True
    fn = araclar.HANDLERS.get(pending["tool"])
    if fn is None:
        return "Bu işlem artık kullanılamıyor."
    try:
        return fn(**args)
    except Exception as exc:  # noqa: BLE001
        return f"İşlem sırasında hata oldu: {exc}"


DECLARATIONS = [
    {"name": "confirm_action",
     "description": ("Bekleyen riskli bir işlemi onaylar ya da iptal eder. Kullanıcı açıkça 'evet' ya da "
                     "'hayır' dediğinde kullan."),
     "parameters": {"type": "OBJECT", "properties": {
         "yes": {"type": "BOOLEAN", "description": "true = onay, false = iptal"}},
         "required": ["yes"]}},
]
