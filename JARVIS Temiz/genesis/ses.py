"""Genesis sesli araçları (kısa tutuldu: her tanım bağlam önekine eklenir)."""
from __future__ import annotations

DECLARATIONS = [
    {"name": "uyku_modu",
     "description": "Kullanıcı 'uyku moduna geç', 'uyu', 'dinlen' derse çağır. Uykuda yalnız 'JARVIS' denince uyanırsın.",
     "parameters": {"type": "OBJECT", "properties": {}}},
]


def uyku_modu(**_) -> str:
    from . import kopru
    c = kopru.ACTIVE
    if c is None or not c.active:
        return "Uyku modu yalnız yeni ana ekranda var; şu an kullanılamıyor."
    c.app.events.put(("genesis", {"action": "uyku_ses"}))
    if c.app.core.muted:
        return "Uyku moduna geçiyorum. Mikrofon kapalı olduğu için ekrana dokunarak uyandırılabilirim."
    return "Uyku moduna geçiyorum. 'JARVIS' deyince uyanırım. Kullanıcıya kısaca bunu söyle."


HANDLERS = {"uyku_modu": uyku_modu}
