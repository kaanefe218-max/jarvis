"""Genesis sesli araçları (kısa tutuldu: her tanım bağlam önekine eklenir)."""
from __future__ import annotations

DECLARATIONS = [
    {"name": "uyku_modu",
     "description": "Kullanıcı 'uyku moduna geç', 'uyu', 'dinlen' derse çağır. Uykuda yalnız 'JARVIS' denince uyanırsın.",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "ekran_gecis",
     "description": "'ana sayfaya/ana ekrana dön', 'büyüt', 'tam ekran ol' → hedef=ana; 'mini moda geç', 'küçül' → hedef=mini.",
     "parameters": {"type": "OBJECT", "properties": {"hedef": {"type": "STRING", "enum": ["ana", "mini"]}},
                    "required": ["hedef"]}},
    {"name": "jarvis_kapat",
     "description": "Kullanıcı AÇIKÇA 'JARVIS kapan', 'kendini kapat', 'programı kapat' derse çağır (mini ekranda da). Sohbette/selamda/belirsizde ASLA.",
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


def ekran_gecis(hedef: str = "ana", **_) -> str:
    from . import kopru
    c = kopru.ACTIVE
    if c is None or not c.active:
        return "Bu geçiş yalnız yeni ana ekranda var; şu an kullanılamıyor."
    if hedef == "mini":
        c.app.events.put(("genesis", {"action": "mini"}))
        return "Mini çekirdeğe geçtim. Kullanıcıya kısaca söyle."
    c.app.events.put(("genesis", {"action": "ana_ekran"}))
    return "Ana ekrana döndüm. Kullanıcıya kısaca söyle."


def jarvis_kapat(**_) -> str:
    """Programı kapatır (mini ekranda da). Veda cümlesi çalsın diye kapanış ~3 sn gecikmeli; ana iş parçacığı kuyruğundan geçer."""
    import threading
    from . import kopru
    c = kopru.ACTIVE
    if c is None or not c.active:
        return "Kapatma komutu yalnız yeni ana ekranda var; şu an kullanılamıyor."
    threading.Timer(3.0, lambda: c.app.events.put(("genesis", {"action": "kapat"}))).start()
    return "Kapanıyorum. Kullanıcıya çok kısa veda et (tek cümle), sonra sus."


HANDLERS = {"uyku_modu": uyku_modu, "ekran_gecis": ekran_gecis, "jarvis_kapat": jarvis_kapat}
