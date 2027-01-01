"""@dayisnowapp günlük paylaşımı: 4 karelik gönderi + 2 hikâye.

Görseller sitede hazır durur (ig/YYYY-AA/GG/), metinler ig/YYYY-AA/icerik.json içindedir.
GitHub zamanlayıcısı saatlerce gecikebildiği için bot yarının paylaşımını bir gün önceden Zernio'ya saatiyle bırakır;
tam saatinde Zernio yayınlar. Bugünün eksiği varsa hemen paylaşır. Metin ya da görsel değişirse planı yeniler.
Kullanıcı adı dayisnowapp değilse hiçbir şey göndermez. Anahtar GitHub'da ZERNIO_KEY gizli anahtarıdır.
"""
import datetime, hashlib, json, os, pathlib, sys, time, urllib.error, urllib.parse, urllib.request, uuid

HESAP = "dayisnowapp"
API = "https://zernio.com/api/v1"
SAATLER = {"gonderi": "08:07", "hikaye1": "08:10", "hikaye2": "08:13"}  # UTC; 11:07 İstanbul, 03:07 New York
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


KAPANIS = "dayisnow is a daily tear-off calendar app, free on the App Store. Link in bio."


def simdi():
    return datetime.datetime.now(datetime.timezone.utc)


def durumu(p):
    """Zernio gönderi kaydı → (durum, instagram adresi, hata)."""
    pl = [x for x in p.get("platforms") or [] if isinstance(x, dict)] or [{}]
    st = str(p.get("status") or "").lower()
    if st not in ("published", "failed", "cancelled", "scheduled"):
        st = str(pl[0].get("status") or st).lower()
    return st, str(pl[0].get("platformPostUrl") or ""), temiz(pl[0].get("errorMessage") or pl[0].get("platformError") or pl[0].get("error") or p.get("error") or "")[:300]


def govde_icinden(j):
    return j.get("post") if isinstance(j.get("post"), dict) else j


def gonder(ad, govde, zaman, tekil):
    """Hemen paylaşır (zaman yoksa) ya da verilen saate planlar → durum kaydı."""
    govde = {**govde, "publishNow": True} if zaman is None else {**govde, "scheduledFor": zaman.strftime("%Y-%m-%dT%H:%M:%SZ"), "timezone": "UTC"}
    kod, j = istek("POST", "posts", govde, tekil)
    if kod == 409:  # aynı içerik zaten gönderilmiş
        e = j.get("error") if isinstance(j.get("error"), dict) else j
        det = e.get("details") or j.get("details") or {}
        eski = str(det.get("existingPostId") or "")
        return {"id": eski, "not": "zaten gönderilmiş", **({"plan": simdi().strftime("%Y-%m-%d %H:%M")} if eski else {})}
    if kod >= 400:
        raise Hata(f"{ad}: Zernio {kod}: {mesaj(j)}")
    p = govde_icinden(j)
    pid = str(p.get("_id") or p.get("id") or "")
    if zaman is not None:
        if not pid:
            raise Hata(f"{ad}: Zernio planı kaydetmedi.")
        return {"id": pid, "plan": zaman.strftime("%Y-%m-%d %H:%M")}
    for _ in range(40):
        st, url, hata = durumu(p)
        if st == "published":
            return {"id": pid, "url": url, "saat": simdi().strftime("%H:%M")}
        if st in ("failed", "cancelled"):
            return {"id": pid, "plan": simdi().strftime("%Y-%m-%d %H:%M"), "hata": hata or st}  # sonraki turda yeniden denenir
        if not pid:
            break
        time.sleep(8)
        kod, j = istek("GET", f"posts/{urllib.parse.quote(pid)}")
        if kod < 400:
            p = govde_icinden(j)
    return {"id": pid, "plan": simdi().strftime("%Y-%m-%d %H:%M"), "not": "gönderildi, sonucu sonraki turda okunacak"}


def icerik(gun):
    dosya = KOK / "ig" / gun[:7] / "icerik.json"
    return json.loads(dosya.read_text("utf-8")).get(gun) if dosya.exists() else None


def isler(gun, x, hid):
    """Günün üç paylaşımı: ad → (Zernio gövdesi, içerik özeti)."""
    f = adresler([f"ig/{gun[:7]}/{gun[8:]}/{q}.jpg" for q in ("p1", "p2", "p3", "p4", "s1", "s2")])
    metin = f"{x['caption']}\n\n{KAPANIS}\n\n{x['tags']}"
    ig = lambda **k: [{"platform": "instagram", "accountId": hid, **k}]
    r = {"gonderi": {"content": metin, "mediaItems": [{"type": "image", "url": u, "altText": a} for u, a in zip(f[:4], x["alt"])], "platforms": ig()}}
    for n, u in ((1, f[4]), (2, f[5])):
        r[f"hikaye{n}"] = {"mediaItems": [{"type": "image", "url": u}], "platforms": ig(platformSpecificData={"contentType": "story"})}
    ozet = lambda g: hashlib.sha1(json.dumps([g.get("content"), [(m["url"].split("/ig/")[-1], m.get("altText")) for m in g["mediaItems"]]], ensure_ascii=False).encode()).hexdigest()[:12]
    return {ad: (g, ozet(g)) for ad, g in r.items()}


def gunu_isle(gun, d, hid, gecmis=False):
    """Bir günün eksiklerini tamamlar; d yerinde güncellenir. Hata listesi döner. Geçmiş günde yalnızca sonuç okunur."""
    hata, plan = [], None
    for ad, saat in SAATLER.items():
        k = d.get(ad)
        if gecmis and not k:
            continue
        if k and (k.get("url") or k.get("iptal") or "plan" not in k):
            continue  # yayında, elle iptal edilmiş ya da sonucu bekleniyor
        try:
            hedef = datetime.datetime.fromisoformat(f"{gun}T{saat}:00+00:00")
            plan = plan or isler(gun, icerik(gun), hid)
            g, oz = plan[ad]
            if k:
                kod, j = istek("GET", f"posts/{urllib.parse.quote(k['id'])}")
                if kod == 404:
                    d[ad] = {**k, "iptal": True}; print(f"{gun} {ad}: Zernio'dan silinmiş, atlanıyor"); continue
                if kod >= 400:
                    raise Hata(f"{ad}: durum okunamadı ({kod})")
                st, url, neden = durumu(govde_icinden(j))
                if st == "published":
                    d[ad] = {"id": k["id"], "url": url or "yayında", "saat": k["plan"][-5:]}; print(f"{gun} {ad}: yayında {url}"); continue
                if st == "cancelled":
                    d[ad] = {**k, "iptal": True}; continue
                if gecmis:
                    if st == "failed":
                        d[ad] = {**k, "iptal": True, "hata": neden or st}
                    continue
                if st != "failed" and (k.get("oz") == oz or st != "scheduled" or simdi() > hedef - datetime.timedelta(minutes=15)):
                    continue  # planı yerinde
                if st == "failed":
                    if k.get("tur", 1) >= 3:
                        raise Hata(f"{ad}: üç kez denendi, olmadı: {neden}")
                    print(f"::warning::{gun} {ad} yayınlanamadı, yeniden deneniyor: {neden}")
                kod, j = istek("DELETE", f"posts/{urllib.parse.quote(k['id'])}")
                if kod >= 400 and kod != 404:
                    raise Hata(f"{ad}: eski plan silinemedi ({kod})")
            tur = (k or {}).get("tur", 0) + 1
            zaman = hedef if simdi() < hedef - datetime.timedelta(minutes=3) else None
            d[ad] = {**gonder(ad, g, zaman, str(uuid.uuid5(uuid.NAMESPACE_URL, f"dayisnow:{gun}:{ad}:{oz}:{tur}"))), "oz": oz, "tur": tur}
            if d[ad].get("hata"):
                raise Hata(f"{ad}: Instagram kabul etmedi: {d[ad]['hata']}")
            print(f"{gun} {ad}: " + (f"planlandı {d[ad]['plan']} UTC" if zaman else f"tamam {d[ad].get('url', d[ad].get('not', ''))}"))
        except Hata as e:
            hata.append(f"{gun} {e}"); print(f"::warning::{gun} {e}")
    return hata


def main():
    bugun = simdi().date()
    yarin = (bugun + datetime.timedelta(1)).isoformat()
    dun, bugun = (bugun - datetime.timedelta(1)).isoformat(), bugun.isoformat()
    if not KEY:
        print("ZERNIO_KEY eklenmemiş."); return 0
    hid = hesap()
    durum = json.loads(DURUM.read_text("utf-8")) if DURUM.exists() else {}
    if DENEME:
        x = icerik(yarin)
        if not x:
            raise Hata(f"{yarin} içeriği hazır değil.")
        g = isler(yarin, x, hid)["gonderi"][0]
        print(f"DENEME · {yarin} · {x['calendar']} · @{HESAP} bağlı, 6 görsel yerinde. Metin:\n\n{g['content']}\n\nKayıt: {json.dumps(durum.get(yarin, {}), ensure_ascii=False)}"); return 0
    hata = []
    for gun in (dun, bugun, yarin):
        if gun == dun and not any("plan" in k for k in durum.get(dun, {}).values()):
            continue  # dünden yalnızca sonucu alınmamış plan varsa bakılır
        if not icerik(gun):
            hata.append(f"{gun} içeriği hazır değil"); continue
        hata += gunu_isle(gun, durum.setdefault(gun, {}), hid, gun == dun)
        DURUM.write_text(json.dumps(durum, ensure_ascii=False, indent=1) + "\n", "utf-8")
    if hata:
        raise Hata(" | ".join(hata))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Hata as e:
        print(f"::error::{temiz(e)}"); sys.exit(1)
