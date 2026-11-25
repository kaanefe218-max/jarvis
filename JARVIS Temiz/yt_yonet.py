"""YouTube kanal yonetimi (yazma): video duzenle/gizle/planla/kapak/sil, oynatma listesi, yorum denetimi.

Her islem once kullanicinin DUYULAN onayini ister (onay.STRICT); kalici silme ayrica 'sil' kelimesini ister (onay.PHRASE).
Onaydan sonra guncel durum yeniden okunur, yalniz istenen alan degistirilir (videos.update verilmeyen alanlari siler) ve sonuc geri okunur.
"""
from __future__ import annotations

import io
import json
import re
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

import yt_kanal as yk

API = "https://www.googleapis.com/youtube/v3/"
ID = re.compile(r"[A-Za-z0-9_-]{11}")
SNIP = ("title", "description", "tags", "categoryId", "defaultLanguage", "defaultAudioLanguage")
STAT = ("embeddable", "license", "publicStatsViewable", "selfDeclaredMadeForKids", "containsSyntheticMedia")


def _send(method: str, res: str, params: dict, body=None, raw: bytes = b"", ctype: str = "", base: str = API):
    """(yanit, hata). Ag hatasinda sonuc BELIRSIZDIR: otomatik tekrar yok."""
    tok = yk._access_token()
    if not tok:
        return {}, "Google oturumu yenilenemedi; yt_baglan ile yeniden bağlan."
    data = raw or (json.dumps(body).encode() if body is not None else None)
    h = {"Content-Type": ctype or "application/json"} if data else {}
    if raw:
        h["Content-Length"] = str(len(raw))
    try:
        st, _h, b = yk._http(method, base + res + "?" + urllib.parse.urlencode(params), yk._auth(tok, h), data, timeout=60)
    except Exception as exc:  # noqa: BLE001
        return {}, f"Sonuç belirsiz ({type(exc).__name__}); tekrar denemeden YouTube Studio'dan kontrol et."
    return (yk._json(b), "") if st in (200, 201, 204) else ({}, "Olmadı: " + yk._api_error(st, b))


def resolve(video_id: str = "", number: int = 0):
    """(video, hata). number: en yeni=1. Yalniz KENDI kanalindaki video kabul edilir."""
    if not video_id:
        r = yk.videos(50 if int(number or 1) > 12 else 12)
        if r.get("error"):
            return None, r["error"]
        n = int(number or 1)
        if not 1 <= n <= len(r["videos"]):
            return None, f"Kanalda {n}. video yok."
        video_id = r["videos"][n - 1]["id"]
    if not ID.fullmatch(video_id):
        return None, "Video kimliği geçersiz."
    r = yk._get("videos", {"part": "snippet,status", "id": video_id})
    if r.get("error"):
        return None, r["error"]
    it = (r.get("items") or [None])[0]
    ch = yk.channel()
    if not it or ch.get("error") or (it.get("snippet") or {}).get("channelId") != ch.get("id"):
        return None, "Bu video bağlı kanalında bulunamadı."
    return it, ""


def _when(s: str):
    """'YYYY-MM-DD HH:MM' (bilgisayar saati) -> (UTC ISO, gosterim) ya da None."""
    try:
        t = datetime.strptime((s or "").strip().replace("T", " ")[:16], "%Y-%m-%d %H:%M").astimezone()
    except ValueError:
        return None
    if t <= datetime.now().astimezone():
        return None
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), t.strftime("%d.%m.%Y %H:%M")


def _image(path: str):
    from PIL import Image
    p = Path(str(path or "").strip().strip('"'))
    if not p.is_file() or p.suffix.lower() not in (".jpg", ".jpeg", ".png") or p.stat().st_size > 20_000_000:
        return None
    try:
        with Image.open(p) as im:
            im = im.convert("RGB")
    except Exception:  # noqa: BLE001
        return None
    im.thumbnail((1920, 1920))
    for q in (92, 80, 65, 50):
        b = io.BytesIO()
        im.save(b, "JPEG", quality=q)
        if b.tell() <= 2_000_000:
            return b.getvalue()
    return None


def video_tool(action: str = "", video_id: str = "", number: int = 0, title: str = "", description: str = "", tags: str = "", visibility: str = "",
               when: str = "", image: str = "", short_no: int = 0, confirmed: bool = False, **_) -> str:
    err = yk._need("tam")
    if err:
        return err
    it, err = resolve(video_id, number)
    if err:
        return err
    vid, sn, stt = it["id"], it.get("snippet") or {}, it.get("status") or {}
    old = sn.get("title", "")
    args = {"action": action, "video_id": vid}
    if action == "edit":
        new = {k: v for k, v in (("title", yk._clean(title, 100) if title else ""), ("description", (description or "").replace("<", "").replace(">", "").strip()[:4800]),
                                 ("tags", [t.strip()[:30] for t in (tags or "").split(",") if t.strip()][:20])) if v}
        if not new:
            return "Ne değişsin: başlık, açıklama ya da etiket?"
        tr = {"title": "başlık", "description": "açıklama", "tags": "etiketler"}
        q = f"'{old}' videosunda " + "; ".join(f"{tr[k]} şu olsun: \"{(', '.join(v) if isinstance(v, list) else v)[:200]}\"" for k, v in new.items()) + ". Uygulayayım mı?"
        args.update({k: (",".join(v) if isinstance(v, list) else v) for k, v in new.items()})
    elif action == "visibility":
        if visibility == "public":
            return "Herkese açık yayın için yt_yayinla kullan (ayrı onay)."
        if visibility not in ("private", "unlisted"):
            return "Görünürlük private ya da unlisted olmalı."
        q = f"'{old}' videosu {yk._priv(visibility)} yapılsın mı? Şu an: {yk._priv(stt.get('privacyStatus'))}."
        args["visibility"] = visibility
    elif action == "schedule":
        w = _when(when)
        if not w:
            return "Yayın zamanını ileri bir tarih olarak YYYY-AA-GG SS:DD biçiminde ver."
        if stt.get("privacyStatus") != "private":
            return "YouTube yalnız özel ve hiç yayınlanmamış videoyu planlıyor; bu video şu an " + yk._priv(stt.get("privacyStatus")) + "."
        q = f"'{old}' videosu {w[1]} tarihinde HERKESE AÇIK yayınlansın mı?"
        args["when"] = when
    elif action == "cover":
        if short_no and not image:
            s = next((x for x in ((yk.active_group() or {}).get("shorts") or []) if int(x.get("n", 0)) == int(short_no)), None)
            image = (s or {}).get("cover", "")
        img = _image(image)
        if not img:
            return "Kapak görseli bulunamadı (jpg/png dosya yolu ver)."
        q = f"'{old}' videosunun kapağı {Path(str(image).strip().strip(chr(34))).name} olsun mu?"
        args["image"] = image
    else:
        return "İşlem: edit, visibility, schedule ya da cover olmalı."
    if not confirmed:
        import onay
        return onay.request("yt_video_yonet", args, q)
    if action == "edit":
        _r, err = _send("PUT", "videos", {"part": "snippet"}, {"id": vid, "snippet": {**{k: sn[k] for k in SNIP if k in sn}, **new}})
        if err:
            return err
        back, err = resolve(vid)
        ok = not err and all((back["snippet"].get(k) or "") == v for k, v in new.items())
        return "Video güncellendi, YouTube'dan doğrulandı." if ok else "İstek kabul edildi ama yeni değerleri geri okuyamadım; Studio'dan kontrol et."
    if action == "cover":
        _r, err = _send("POST", "thumbnails/set", {"videoId": vid, "uploadType": "media"}, raw=img, ctype="image/jpeg",
                        base="https://www.googleapis.com/upload/youtube/v3/")
        return err or "Kapak yüklendi. Shorts'ta YouTube kendi karesini gösterebilir."
    st2 = {k: stt[k] for k in STAT if k in stt}
    st2["privacyStatus"] = visibility if action == "visibility" else "private"
    if action == "schedule":
        st2["publishAt"] = w[0]
    _r, err = _send("PUT", "videos", {"part": "status"}, {"id": vid, "status": st2})
    if err:
        return err
    back, err = resolve(vid)
    if err:
        return "İstek kabul edildi ama geri okuyamadım; Studio'dan kontrol et."
    if action == "schedule":
        return f"Planlandı: {w[1]}." if back["status"].get("publishAt") else "YouTube planı kaydetmedi; Studio'dan kontrol et."
    return f"Gerçek görünürlük: {yk._priv(back['status'].get('privacyStatus'))}."


def delete_tool(video_id: str = "", number: int = 0, confirmed: bool = False, **_) -> str:
    err = yk._need("tam")
    if err:
        return err
    if not video_id and not number:
        return "Hangi video silinsin? Numarasını söyle (en yeni 1)."
    it, err = resolve(video_id, number)
    if err:
        return err
    title = (it.get("snippet") or {}).get("title", "")
    if not confirmed:
        import onay
        return onay.request("yt_video_sil", {"video_id": it["id"]}, f"'{title}' videosu izlenmeleri ve yorumlarıyla KALICI silinecek, geri alınamaz. "
                            "Gizlemek istersen özel yapabilirim. Silmek için 'evet, sil' demesi gerekir.")
    _r, err = _send("DELETE", "videos", {"id": it["id"]})
    return err or f"'{title}' silindi."


def _playlists() -> dict:
    out, tok = [], ""
    for _i in range(4):
        r = yk._get("playlists", {"part": "snippet,contentDetails,status", "mine": "true", "maxResults": 50, **({"pageToken": tok} if tok else {})})
        if r.get("error"):
            return r
        out += r.get("items") or []
        tok = r.get("nextPageToken") or ""
        if not tok:
            break
    return {"items": out}


def playlist_tool(action: str = "list", name: str = "", video_id: str = "", number: int = 0, visibility: str = "private", confirmed: bool = False, **_) -> str:
    err = yk._need("okuma" if action == "list" else "tam")
    if err:
        return err
    r = _playlists()
    if r.get("error"):
        return r["error"]
    its = r["items"]
    if action == "list":
        return "Oynatma listeleri: " + "; ".join(f"{i['snippet']['title']} ({(i.get('contentDetails') or {}).get('itemCount', '?')} video)" for i in its) if its else "Oynatma listesi yok."
    name = yk._clean(name, 120)
    if not name:
        return "Liste adını söyle."
    hit = [i for i in its if i["snippet"]["title"].casefold() == name.casefold()]
    import onay
    if action == "create":
        if hit:
            return f"'{name}' listesi zaten var."
        if visibility not in ("private", "unlisted", "public"):
            return "Görünürlük private, unlisted ya da public olmalı."
        if not confirmed:
            return onay.request("yt_liste", {"action": "create", "name": name, "visibility": visibility}, f"{yk._priv(visibility)} '{name}' oynatma listesi oluşturulsun mu?")
        _r, err = _send("POST", "playlists", {"part": "snippet,status"}, {"snippet": {"title": name}, "status": {"privacyStatus": visibility}})
        return err or f"'{name}' listesi oluşturuldu."
    if action != "add":
        return "İşlem: list, create ya da add olmalı."
    if len(hit) != 1:
        return f"'{name}' adlı tek bir liste bulamadım."
    it, err = resolve(video_id, number)
    if err:
        return err
    if not confirmed:
        return onay.request("yt_liste", {"action": "add", "name": name, "video_id": it["id"]}, f"'{it['snippet']['title']}' videosu '{name}' listesine eklensin mi?")
    r = yk._get("playlistItems", {"part": "id", "playlistId": hit[0]["id"], "videoId": it["id"]})
    if r.get("items"):
        return "Video zaten bu listede."
    _r, err = _send("POST", "playlistItems", {"part": "snippet"},
                    {"snippet": {"playlistId": hit[0]["id"], "resourceId": {"kind": "youtube#video", "videoId": it["id"]}}})
    return err or "Video listeye eklendi."


def moderate_tool(number: int = 0, action: str = "hide", comment_id: str = "", author: str = "", confirmed: bool = False, **_) -> str:
    err = yk._need("tam")
    if err:
        return err
    if action not in ("hide", "approve"):
        return "İşlem: hide (incelemeye al) ya da approve (yayınla) olmalı."
    if not comment_id:
        if not 1 <= int(number or 0) <= len(yk._last_comments):
            return "Hangi yorum? Önce yorumları okuyup numarasını söyle."
        c = yk._last_comments[int(number) - 1]
        comment_id, author = c["id"], c["author"]
    if not confirmed:
        import onay
        return onay.request("yt_yorum_yonet", {"action": action, "comment_id": comment_id, "author": author, "number": number},
                            f"{number}. yorum ({yk._clean(author, 40)}) {'incelemeye alınıp gizlensin' if action == 'hide' else 'yayınlansın'} mi?")
    _r, err = _send("POST", "comments/setModerationStatus", {"id": comment_id, "moderationStatus": "heldForReview" if action == "hide" else "published"})
    return err or ("Yorum incelemeye alındı (Studio'dan geri alabilirsin)." if action == "hide" else "Yorum yayınlandı.")


_S, _I = {"type": "STRING"}, {"type": "INTEGER"}
_N = {"type": "INTEGER", "description": "kanaldaki sıra (en yeni=1)"}


def _enum(*v):
    return {"type": "STRING", "enum": list(v)}


DECLARATIONS = [
    {"name": "yt_video_yonet", "description": "YouTube'daki KENDİ videosunu değiştirir (önce onay ister): edit=başlık/açıklama/etiket, visibility=özel/liste dışı, "
     "schedule=ileri tarihte yayın, cover=kapak görseli. Numara yoksa son video. Bilgisayardaki dosya için DEĞİL; hemen herkese açmak için yt_yayinla.",
     "parameters": {"type": "OBJECT", "properties": {"action": _enum("edit", "visibility", "schedule", "cover"), "number": _N, "video_id": _S, "title": _S,
                    "description": _S, "tags": {"type": "STRING", "description": "virgülle"}, "visibility": _enum("private", "unlisted"),
                    "when": {"type": "STRING", "description": "YYYY-MM-DD HH:MM"}, "image": {"type": "STRING", "description": "görsel yolu"}, "short_no": _I},
                    "required": ["action"]}},
    {"name": "yt_video_sil", "description": "YouTube'daki kendi videosunu KALICI siler (özel onay ister). Yalnız kullanıcı açıkça 'YouTube'dan sil' deyince; 'gizle/kaldır' için yt_video_yonet visibility.",
     "parameters": {"type": "OBJECT", "properties": {"number": _N, "video_id": _S}}},
    {"name": "yt_liste", "description": "YouTube oynatma listeleri: list, create, add (videoyu listeye ekle; son eklenen=1). Yazmalar onay ister.",
     "parameters": {"type": "OBJECT", "properties": {"action": _enum("list", "create", "add"), "name": _S, "number": _N, "video_id": _S,
                    "visibility": _enum("private", "unlisted", "public")}, "required": ["action"]}},
    {"name": "yt_yorum_yonet", "description": "Son okunan yorumlardan birini gizler (incelemeye alır) ya da yayınlar; onay ister.",
     "parameters": {"type": "OBJECT", "properties": {"number": _I, "action": _enum("hide", "approve")}, "required": ["number", "action"]}},
]
HANDLERS = {"yt_video_yonet": video_tool, "yt_video_sil": delete_tool, "yt_liste": playlist_tool, "yt_yorum_yonet": moderate_tool}
