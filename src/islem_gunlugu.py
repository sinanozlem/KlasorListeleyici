"""İşlem günlüğü ve ayarlar.

- Her işlem (klasör açma, yükleme, silme) bir satır olarak günlüğe yazılır.
- "Geri al" için programın açtığı klasörler ve yüklediği dosyalar buradan bulunur.
- Şifreler günlüğe ASLA yazılmaz.
Dosyalar: %APPDATA%\\KlasorListeleyici\\ (gunluk.jsonl, ayarlar.json)
"""
import json
import os
import threading
from datetime import datetime


def veri_klasoru():
    kok = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    yol = os.path.join(kok, "KlasorListeleyici")
    os.makedirs(yol, exist_ok=True)
    return yol


# ---------------- ayarlar ----------------
SILME_MODLARI = {
    "tek": "Toplu silmede tek uyarı (önerilen)",
    "her": "Her dosya/klasör için ayrı sor",
    "sorma": "Hiç sorma",
}
VARSAYILAN = {"excel_yolu": "", "silme_modu": "tek", "son_site": ""}


def ayar_oku():
    try:
        with open(os.path.join(veri_klasoru(), "ayarlar.json"), encoding="utf-8") as f:
            return {**VARSAYILAN, **json.load(f)}
    except (OSError, ValueError):
        return dict(VARSAYILAN)


def ayar_yaz(ayarlar):
    with open(os.path.join(veri_klasoru(), "ayarlar.json"), "w", encoding="utf-8") as f:
        json.dump(ayarlar, f, ensure_ascii=False, indent=2)


# ---------------- günlük ----------------
def _gunluk_yolu():
    return os.path.join(veri_klasoru(), "gunluk.jsonl")


_kilit = threading.Lock()


def yeni_parti():
    """Toplu yükleme için kimlik (geri alırken o yüklemenin tamamı bulunur)."""
    return datetime.now().strftime("P%Y%m%d-%H%M%S-%f")


def yaz(site_adi, islem, yol, klasor=False, aciklama="", parti=""):
    """islem: klasor_ac / yukle / yukle_ustune (eski dosyanın üstüne yazıldı, geri alınamaz) / sil"""
    kayit = {"zaman": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "site": site_adi,
             "islem": islem, "yol": yol, "klasor": klasor, "aciklama": aciklama, "parti": parti}
    with _kilit, open(_gunluk_yolu(), "a", encoding="utf-8") as f:
        f.write(json.dumps(kayit, ensure_ascii=False) + "\n")


def oku():
    kayitlar = []
    try:
        with open(_gunluk_yolu(), encoding="utf-8") as f:
            for satir in f:
                try:
                    kayitlar.append(json.loads(satir))
                except ValueError:
                    pass
    except OSError:
        pass
    return kayitlar


def geri_alinabilirler(site_adi=None, parti=None):
    """Programın oluşturduğu ve hâlâ silinmemiş öğeler (en yeni en üstte).
    site_adi verilirse o site, parti verilirse o toplu yükleme.
    Bir klasörün içindekiler ayrıca listelenmez: klasörü silmek yeterli."""
    sonuc = []
    kayitlar = oku()
    siteler = [site_adi] if site_adi else sorted({k.get("site") for k in kayitlar})
    for s in siteler:
        canli = [k for k in _site_canli(kayitlar, s) if not parti or k.get("parti") == parti]
        klasorler = [k["yol"] for k in canli if k.get("klasor")]
        sonuc += [k for k in canli
                  if not any(k["yol"].startswith(kl.rstrip("/") + "/") for kl in klasorler if kl != k["yol"])]
    return sorted(sonuc, key=lambda k: k["zaman"], reverse=True)


def son_parti():
    for k in reversed(oku()):
        if k.get("parti") and k["islem"] in ("yukle", "klasor_ac"):
            return k["parti"]
    return None


def _site_canli(kayitlar, site_adi):
    olusan, silinen = {}, set()
    for k in kayitlar:
        if k.get("site") != site_adi:
            continue
        if k["islem"] in ("klasor_ac", "yukle"):
            olusan[k["yol"]] = k
            silinen.discard(k["yol"])
        elif k["islem"] == "sil":
            silinen.add(k["yol"])
    canli = {y: k for y, k in olusan.items()
             if y not in silinen and not any(y.startswith(s.rstrip("/") + "/") for s in silinen)}
    return list(canli.values())
