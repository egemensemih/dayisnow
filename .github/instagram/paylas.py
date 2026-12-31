"""@dayisnowapp günlük paylaşımı: 4 karelik gönderi + 2 hikâye.

Görseller sitede hazır durur (ig/YYYY-AA/GG/), metinler ig/YYYY-AA/icerik.json içindedir.
Paylaşım Zernio üzerinden yapılır; anahtar GitHub'da ZERNIO_KEY gizli anahtarı olarak durur.
Aynı gün ikinci kez çalışırsa yalnızca eksik kalanı paylaşır. Kullanıcı adı dayisnowapp değilse hiçbir şey göndermez.
"""
import datetime, json, os, pathlib, sys, time, urllib.error, urllib.parse, urllib.request, uuid

HESAP = "dayisnowapp"
APP_ID = "6854127151"
API = "https://zernio.com/api/v1"
SITELER = ["https://dayisnow.denedik.co", "https://raw.githubusercontent.com/egemensemih/dayisnow/main"]
KOK = pathlib.Path(__file__).resolve().parents[2]
DURUM = pathlib.Path(__file__).with_name("durum.json")
KEY = os.environ.get("ZERNIO_KEY", "").strip()
DENEME = os.environ.get("DENEME", "").lower() == "true"


class Hata(Exception):
    pass


def temiz(s):
    return str(s).replace(KEY, "***") if KEY else str(s)


def istek(yontem, yol, govde=None, tekil=""):
    """Zernio isteği → (http kodu, json). Anahtar hiçbir çıktıya yazılmaz."""
    h = {"Authorization": f"Bearer {KEY}", "Content-Type": "application/json", "User-Agent": "dayisnow-bot/1"}
    if tekil:
        h["Idempotency-Key"] = tekil
    r = urllib.request.Request(f"{API}/{yol}", method=yontem, headers=h, data=json.dumps(govde).encode() if govde is not None else None)
    try:
        with urllib.request.urlopen(r, timeout=120) as c:
            kod, ham = c.status, c.read()
    except urllib.error.HTTPError as e:
        kod, ham = e.code, e.read()
    except OSError as e:
        raise Hata(f"Zernio'ya bağlanılamadı: {type(e).__name__}")
    try:
        j = json.loads(ham or b"{}")
    except ValueError:
        j = {}
    return kod, j if isinstance(j, dict) else {"data": j}


def mesaj(j):
    e = j.get("error")
    return temiz((e.get("message") if isinstance(e, dict) else e) or j.get("message") or j)[:300]


def hesap():
    kod, j = istek("GET", "accounts")
    if kod >= 400:
        raise Hata(f"Zernio anahtarı çalışmadı ({kod}): {mesaj(j)}")
    liste = next((j[k] for k in ("accounts", "data", "items", "results") if isinstance(j.get(k), list)), [])
    ig = [a for a in liste if str(a.get("platform", "")).lower() == "instagram"]
    for a in ig:
        ad = str(a.get("username") or a.get("handle") or "").lstrip("@").lower()
        if ad == HESAP:
            return str(a.get("_id") or a.get("id"))
    raise Hata(f"Zernio'da @{HESAP} bağlı değil. Başka hesaba paylaşım yapılmaz.")


def adresler(yollar):
    """Görseller herkese açık adreste gerçekten duruyor mu?"""
    for s in SITELER:
        tamam = True
        for y in yollar:
            try:
                with urllib.request.urlopen(urllib.request.Request(f"{s}/{y}", method="HEAD", headers={"User-Agent": "dayisnow-bot/1"}), timeout=30) as c:
                    tamam = c.status == 200 and "image" in c.headers.get("content-type", "")
            except OSError:
                tamam = False
            if not tamam:
                break
        if tamam:
            return [f"{s}/{y}" for y in yollar]
    raise Hata("Görseller sitede bulunamadı: " + yollar[0])


def kapanis():
    """Uygulama App Store'da açıldıysa bağlantı satırı; açılmadıysa yakında; öğrenilemezse adı yeter."""
    try:
        with urllib.request.urlopen(f"https://itunes.apple.com/lookup?id={APP_ID}&country=us&t={int(time.time())}", timeout=30) as c:
            n = json.loads(c.read()).get("resultCount", 0)
        return "dayisnow is free on the App Store. Link in bio." if n else "dayisnow, a tear-off calendar for your phone. Coming soon to the App Store."
    except (OSError, ValueError):
        return "dayisnow, a tear-off calendar for your phone."


def paylas(gun, parca, hid, govde):
    """Bir gönderi ya da hikâye paylaşır, Instagram'a çıkana kadar bekler."""
    kod, j = istek("POST", "posts", govde, str(uuid.uuid5(uuid.NAMESPACE_URL, f"dayisnow:{gun}:{parca}")))
    if kod == 409:  # aynı içerik zaten gönderilmiş
        e = j.get("error") if isinstance(j.get("error"), dict) else j
        return {"id": str((e.get("details") or {}).get("existingPostId") or ""), "url": "", "not": "zaten gönderilmiş"}
    if kod >= 400:
        raise Hata(f"{parca}: Zernio {kod}: {mesaj(j)}")
    p = j.get("post") if isinstance(j.get("post"), dict) else j
    pid = str(p.get("_id") or p.get("id") or "")
    for i in range(40):
        pl = [x for x in p.get("platforms") or [] if isinstance(x, dict)] or [{}]
        st = str(pl[0].get("status") or p.get("status") or "").lower()
        if st == "published":
            return {"id": pid, "url": str(pl[0].get("platformPostUrl") or "")}
        if st in ("failed", "cancelled"):
            raise Hata(f"{parca}: Instagram kabul etmedi: {temiz(pl[0].get('platformError') or pl[0].get('error') or p.get('error') or st)[:300]}")
        if not pid:
            break
        time.sleep(8)
        kod, j = istek("GET", f"posts/{urllib.parse.quote(pid)}")
        if kod < 400:
            p = j.get("post") if isinstance(j.get("post"), dict) else j
    return {"id": pid, "url": "", "not": "gönderildi, sonucu beklenirken süre doldu"}


def main():
    gun = os.environ.get("GUN", "").strip() or datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    if DENEME and gun < "2027-01-01":  # deneme, yayın başlamadan da ilk günü sınar
        gun = "2027-01-01"
    ay, g = gun[:7], gun[8:]
    dosya = KOK / "ig" / ay / "icerik.json"
    if not dosya.exists():
        if gun < "2027-01-01":
            print("Paylaşımlar 1 Ocak 2027'de başlıyor."); return 0
        raise Hata(f"{ay} ayının içeriği hazır değil.")
    x = json.loads(dosya.read_text("utf-8"))[gun]
    durum = json.loads(DURUM.read_text("utf-8")) if DURUM.exists() else {}
    d = durum.setdefault(gun, {})
    if not KEY:
        print("ZERNIO_KEY henüz eklenmemiş; Instagram bağlanınca paylaşım başlar."); return 0
    if not DENEME and all(k in d for k in ("gonderi", "hikaye1", "hikaye2")):
        print(f"{gun} zaten paylaşıldı."); return 0
    hid = hesap()
    f = adresler([f"ig/{ay}/{g}/{q}.jpg" for q in ("p1", "p2", "p3", "p4", "s1", "s2")])
    metin = f"{x['caption']}\n\n{kapanis()}\n\n{x['tags']}"
    ig = lambda **k: [{"platform": "instagram", "accountId": hid, **k}]
    isler = [("gonderi", {"content": metin, "mediaItems": [{"type": "image", "url": u, "altText": a} for u, a in zip(f[:4], x["alt"])], "platforms": ig(), "publishNow": True})]
    isler += [(f"hikaye{i}", {"mediaItems": [{"type": "image", "url": u}], "platforms": ig(platformSpecificData={"contentType": "story"}), "publishNow": True}) for i, u in ((1, f[4]), (2, f[5]))]
    if DENEME:
        print(f"DENEME · {gun} · {x['calendar']} · @{HESAP} bağlı, 6 görsel yerinde. Paylaşılacak metin:\n\n{metin}"); return 0
    hata = []
    for ad, govde in isler:
        if ad in d:
            continue
        try:
            d[ad] = {**paylas(gun, ad, hid, govde), "saat": datetime.datetime.now(datetime.timezone.utc).strftime("%H:%M")}
            print(f"{ad}: tamam {d[ad]['url']}")
        except Hata as e:
            hata.append(str(e)); print(f"::warning::{e}")
        DURUM.write_text(json.dumps(durum, ensure_ascii=False, indent=1) + "\n", "utf-8")
    if hata:
        raise Hata(" | ".join(hata))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Hata as e:
        print(f"::error::{temiz(e)}"); sys.exit(1)
