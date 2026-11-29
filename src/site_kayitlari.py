"""Site kayıtları: bağlantı bilgilerini Excel dosyasından okur.

Excel'in ilk sayfasında, ilk satırda başlıklar olmalı. Tanınan başlıklar
(büyük/küçük harf ve Türkçe karakter farkı önemsiz):
  Site Adı | Sunucu | Kullanıcı Adı | Şifre | Port | Bağlantı Türü | Başlangıç Klasörü | Not
Zorunlu olanlar: Sunucu, Kullanıcı Adı, Şifre.
Excel dosyası Excel'in "açılış şifresi" ile kilitliyse, dosya şifresi verilerek okunur.
"""
import io
from dataclasses import dataclass

import openpyxl

TURLER = ("Otomatik", "FTPS", "FTP")


@dataclass
class Site:
    ad: str
    sunucu: str
    kullanici: str
    sifre: str
    port: int = 21
    tur: str = "Otomatik"          # Otomatik = önce şifreli (FTPS) dene, olmazsa düz FTP
    baslangic: str = "/"
    notlar: str = ""

    def __repr__(self):            # şifre asla ekrana / günlüğe düşmesin
        return f"Site({self.ad!r}, {self.sunucu!r}, {self.kullanici!r}, sifre=***)"


class DosyaKilitli(Exception):
    """Excel dosyası açılış şifresiyle kilitli; şifre gerekli."""


class SifreYanlis(Exception):
    """Excel dosya şifresi yanlış."""


def _sade(metin):
    tablo = str.maketrans("çğıöşüÇĞİÖŞÜı", "cgiosucgiosui")
    return "".join(str(metin or "").translate(tablo).lower().split())


BASLIKLAR = {
    "ad": ("siteadi", "site", "ad", "isim"),
    "sunucu": ("sunucu", "ftpsunucusu", "host", "adres", "server"),
    "kullanici": ("kullaniciadi", "kullanici", "ftpkullaniciadi", "user", "username"),
    "sifre": ("sifre", "parola", "password"),
    "port": ("port",),
    "tur": ("baglantituru", "tur", "tip", "protokol"),
    "baslangic": ("baslangicklasoru", "klasor", "baslangic", "yol"),
    "notlar": ("not", "notlar", "aciklama"),
}


def _kitabi_ac(yol, dosya_sifresi=None):
    with open(yol, "rb") as f:
        ham = f.read()
    # Şifreli Office dosyası mı? (OLE kabı ile başlar)
    if ham[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        import msoffcrypto
        if not dosya_sifresi:
            raise DosyaKilitli()
        dosya = msoffcrypto.OfficeFile(io.BytesIO(ham))
        try:
            dosya.load_key(password=dosya_sifresi)
            cikti = io.BytesIO()
            dosya.decrypt(cikti)
        except Exception as e:
            raise SifreYanlis() from e
        cikti.seek(0)
        return openpyxl.load_workbook(cikti, read_only=True, data_only=True)
    return openpyxl.load_workbook(io.BytesIO(ham), read_only=True, data_only=True)


def excelden_oku(yol, dosya_sifresi=None):
    """Excel'den site listesini döndürür. Hatalı satırları atlar, uyarı listesi verir."""
    kitap = _kitabi_ac(yol, dosya_sifresi)
    sayfa = kitap.worksheets[0]
    satirlar = list(sayfa.iter_rows(values_only=True))
    kitap.close()
    if not satirlar:
        raise ValueError("Excel dosyası boş.")

    sutun = {}
    for i, baslik in enumerate(satirlar[0]):
        b = _sade(baslik)
        for alan, adlar in BASLIKLAR.items():
            if b in adlar and alan not in sutun:
                sutun[alan] = i
    eksik = [a for a in ("sunucu", "kullanici", "sifre") if a not in sutun]
    if eksik:
        adlar = {"sunucu": "Sunucu", "kullanici": "Kullanıcı Adı", "sifre": "Şifre"}
        raise ValueError("Excel'in ilk satırında şu başlık(lar) bulunamadı: "
                         + ", ".join(adlar[e] for e in eksik))

    def al(satir, alan):
        i = sutun.get(alan)
        if i is None or i >= len(satir) or satir[i] is None:
            return ""
        return str(satir[i]).strip()

    siteler, uyarilar = [], []
    for no, satir in enumerate(satirlar[1:], start=2):
        if not any(v not in (None, "") for v in satir):
            continue
        sunucu, kullanici, sifre = al(satir, "sunucu"), al(satir, "kullanici"), al(satir, "sifre")
        if not (sunucu and kullanici and sifre):
            uyarilar.append(f"{no}. satır atlandı: sunucu, kullanıcı adı veya şifre boş.")
            continue
        port_metin = al(satir, "port")
        try:
            port = int(float(port_metin)) if port_metin else 21
        except ValueError:
            uyarilar.append(f"{no}. satır: port '{port_metin}' anlaşılmadı, 21 kullanıldı.")
            port = 21
        tur_metin = _sade(al(satir, "tur"))
        tur = {"ftps": "FTPS", "ftp": "FTP"}.get(tur_metin, "Otomatik")
        if tur_metin == "sftp":
            uyarilar.append(f"{no}. satır: SFTP henüz desteklenmiyor, otomatik denenecek.")
        baslangic = al(satir, "baslangic") or "/"
        if not baslangic.startswith("/"):
            baslangic = "/" + baslangic
        ad = al(satir, "ad") or f"{kullanici} @ {sunucu}"
        siteler.append(Site(ad, sunucu, kullanici, sifre, port, tur, baslangic, al(satir, "notlar")))
    return siteler, uyarilar


def sablon_olustur(yol):
    """Boş bir örnek Excel dosyası oluşturur."""
    from openpyxl.styles import Font, PatternFill
    kitap = openpyxl.Workbook()
    s = kitap.active
    s.title = "Siteler"
    basliklar = ["Site Adı", "Sunucu", "Kullanıcı Adı", "Şifre", "Port",
                 "Bağlantı Türü", "Başlangıç Klasörü", "Not"]
    s.append(basliklar)
    s.append(["Örnek - task sitesi", "ftp.ornek.com", "kullanici@ornek.com", "BURAYA-SIFRE",
              21, "Otomatik", "/", "Bağlantı Türü: Otomatik / FTPS / FTP"])
    for h in s[1]:
        h.font = Font(bold=True, color="FFFFFF")
        h.fill = PatternFill("solid", fgColor="2F5597")
    for harf, gen in zip("ABCDEFGH", (24, 26, 30, 18, 8, 16, 20, 40)):
        s.column_dimensions[harf].width = gen
    s.freeze_panes = "A2"
    kitap.save(yol)
