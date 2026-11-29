"""Çoklu site: Excel'deki tüm sitelere bağlanma, hepsinde klasör arama,
aynı dosya/klasörü birçok sitedeki birçok klasöre tek seferde yükleme, rapor ve toplu geri alma.

Her site kendi iş parçacığında (aynı anda en fazla ESZAMANLI site) çalışır;
bir sitenin içindeki işler sırayla yapılır (FTP bağlantısı aynı anda tek iş kaldırır).
"""
import os
import posixpath
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import islem_gunlugu as gunluk
from baglanti import Baglanti, BaglantiHatasi, Oge

ESZAMANLI = 8
VARSAYILAN_ATLA = "wp-admin, wp-includes, node_modules, vendor, cache, .git, tmp, logs, mail, .well-known"


@dataclass(eq=False)
class SiteDurumu:
    site: object
    bag: Baglanti = None
    durum: str = "bekliyor"          # bekliyor / baglaniyor / bagli / hata
    tur: str = ""
    hata: str = ""
    kilit: threading.Lock = field(default_factory=threading.Lock)

    @property
    def ad(self):
        return self.site.ad


@dataclass
class RaporSatiri:
    site: str
    klasor: str
    oge: str
    sonuc: str          # "Yüklendi" / "Üstüne yazıldı" / "Atlandı" / "Silindi" / "Hata"
    aciklama: str = ""
    sure: float = 0.0

    @property
    def basarili(self):
        return self.sonuc in ("Yüklendi", "Üstüne yazıldı", "Silindi")


# ---------------- bağlanma ----------------
def tumune_baglan(durumlar, bitti=None):
    """Tüm sitelere aynı anda bağlanmayı dener. bitti(sd) her site bitince çağrılır."""
    def bir(sd):
        sd.durum, sd.hata = "baglaniyor", ""
        if sd.bag:
            sd.bag.kapat()
        bag = Baglanti(sd.site)
        try:
            with sd.kilit:
                sd.tur = bag.baglan()
                bag.listele(sd.site.baslangic)      # başlangıç klasörü gerçekten okunabiliyor mu?
            sd.bag, sd.durum = bag, "bagli"
        except BaglantiHatasi as e:
            bag.kapat()
            sd.bag, sd.durum, sd.hata = None, "hata", str(e)
        except Exception as e:  # noqa: BLE001
            bag.kapat()
            sd.bag, sd.durum, sd.hata = None, "hata", f"Beklenmeyen hata: {e}"
        if bitti:
            bitti(sd)

    with ThreadPoolExecutor(max_workers=ESZAMANLI) as havuz:
        list(havuz.map(bir, durumlar))
    return durumlar


def hepsini_kapat(durumlar):
    for sd in durumlar:
        if sd.bag:
            sd.bag.kapat()
            sd.bag = None


# ---------------- arama ----------------
def tumunde_ara(durumlar, isim, derinlik=4, tam_eslesme=True, atla=(), durdur=None,
                bulundu=None, site_bitti=None):
    """Bağlı tüm sitelerde 'isim' adlı klasörleri arar.
    bulundu(sd, yol): her bulunan klasörde; site_bitti(sd, bulunan_sayisi, bakilan_klasor, hata)."""
    bagli = [sd for sd in durumlar if sd.durum == "bagli"]

    def bir(sd):
        hata = ""
        bulunan, bakilan = [], 0
        try:
            with sd.kilit:
                bulunan, bakilan = sd.bag.ara(sd.site.baslangic, isim, derinlik, tam_eslesme, atla,
                                              durdur, (lambda y: bulundu(sd, y)) if bulundu else None)
        except Exception as e:  # noqa: BLE001
            hata = str(e)
        if site_bitti:
            site_bitti(sd, len(bulunan), bakilan, hata)
        return sd, bulunan

    with ThreadPoolExecutor(max_workers=ESZAMANLI) as havuz:
        return list(havuz.map(bir, bagli))


# ---------------- toplu yükleme ----------------
def _ad(yerel):
    return os.path.basename(os.path.normpath(yerel))


def toplam_boyut(yereller):
    t = 0
    for y in yereller:
        if os.path.isdir(y):
            for d, _, fs in os.walk(y):
                t += sum(os.path.getsize(os.path.join(d, f)) for f in fs)
        else:
            t += os.path.getsize(y)
    return t


def cakismalari_bul(hedefler, yereller):
    """hedefler: [(SiteDurumu, klasor_yolu)]. Döner: {(site_adi, klasor): {aynı isimli öğe adları}}"""
    adlar = {_ad(y) for y in yereller}
    sonuc = {}
    site_basina = defaultdict(list)
    for sd, k in hedefler:
        site_basina[sd].append(k)

    def bir(sd):
        with sd.kilit:
            for k in site_basina[sd]:
                try:
                    var = {o.ad for o in sd.bag.listele(k)} & adlar
                except BaglantiHatasi:
                    var = set()
                if var:
                    sonuc[(sd.ad, k)] = var

    with ThreadPoolExecutor(max_workers=ESZAMANLI) as havuz:
        list(havuz.map(bir, list(site_basina)))
    return sonuc


def toplu_yukle(hedefler, yereller, cakismalar, cakisma_modu, parti, ilerleme=None, satir=None, durdur=None):
    """Her yerel dosya/klasörü her hedef klasöre yükler.
    cakisma_modu: 'ustune' (üstüne yaz) / 'atla'. Döner: [RaporSatiri]"""
    rapor = []
    rapor_kilidi = threading.Lock()
    site_basina = defaultdict(list)
    for sd, k in hedefler:
        site_basina[sd].append(k)

    def ekle(r):
        with rapor_kilidi:
            rapor.append(r)
        if satir:
            satir(r)

    def bir(sd):
        with sd.kilit:
            for klasor in site_basina[sd]:
                var = cakismalar.get((sd.ad, klasor), set())
                for yerel in yereller:
                    if durdur and durdur():
                        ekle(RaporSatiri(sd.ad, klasor, _ad(yerel), "Atlandı", "Kullanıcı durdurdu"))
                        continue
                    ad, klasor_mu = _ad(yerel), os.path.isdir(yerel)
                    ustune = ad in var
                    if ustune and cakisma_modu == "atla":
                        ekle(RaporSatiri(sd.ad, klasor, ad, "Atlandı", "Hedefte aynı isim vardı"))
                        if ilerleme:
                            ilerleme(toplam_boyut([yerel]))
                        continue
                    t0 = time.time()
                    try:
                        if klasor_mu:
                            uz = sd.bag.klasor_yukle(yerel, klasor, ilerleme, birlestir=ustune)
                        else:
                            uz = sd.bag.dosya_yukle(yerel, klasor, ilerleme)
                        gunluk.yaz(sd.ad, "yukle_ustune" if ustune else "yukle", uz, klasor_mu, parti=parti)
                        ekle(RaporSatiri(sd.ad, klasor, ad, "Üstüne yazıldı" if ustune else "Yüklendi",
                                         "Geri alınamaz (eskisinin üstüne yazıldı)" if ustune else "",
                                         round(time.time() - t0, 1)))
                    except Exception as e:  # noqa: BLE001
                        ekle(RaporSatiri(sd.ad, klasor, ad, "Hata", str(e), round(time.time() - t0, 1)))

    with ThreadPoolExecutor(max_workers=ESZAMANLI) as havuz:
        list(havuz.map(bir, list(site_basina)))
    return rapor


# ---------------- toplu geri alma ----------------
def toplu_geri_al(durumlar, kayitlar, satir=None):
    """kayitlar: islem_gunlugu.geri_alinabilirler(...) sonucu. Bağlı olmayan sitelerinkiler hata yazılır."""
    adla = {sd.ad: sd for sd in durumlar}
    site_basina = defaultdict(list)
    for k in kayitlar:
        site_basina[k["site"]].append(k)
    rapor = []
    kilit = threading.Lock()

    def ekle(r):
        with kilit:
            rapor.append(r)
        if satir:
            satir(r)

    def bir(site_adi):
        sd = adla.get(site_adi)
        for k in site_basina[site_adi]:
            ust, ad = posixpath.split(k["yol"])
            if not sd or sd.durum != "bagli":
                ekle(RaporSatiri(site_adi, ust, ad, "Hata", "Siteye bağlı değil"))
                continue
            try:
                with sd.kilit:
                    sd.bag.sil(Oge(ad, k["yol"], bool(k.get("klasor"))))
                gunluk.yaz(site_adi, "sil", k["yol"], bool(k.get("klasor")), "geri al", k.get("parti", ""))
                ekle(RaporSatiri(site_adi, ust, ad, "Silindi", "Geri alındı"))
            except Exception as e:  # noqa: BLE001
                ekle(RaporSatiri(site_adi, ust, ad, "Hata", str(e)))

    with ThreadPoolExecutor(max_workers=ESZAMANLI) as havuz:
        list(havuz.map(bir, list(site_basina)))
    return rapor


# ---------------- rapor ----------------
def rapor_kaydet(rapor, yol, baslik="Toplu yükleme raporu"):
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    kitap = openpyxl.Workbook()
    s = kitap.active
    s.title = "Rapor"
    s.append([baslik, time.strftime("%d.%m.%Y %H:%M")])
    s["A1"].font = Font(bold=True, size=13)
    basarili = sum(r.basarili for r in rapor)
    s.append([f"Toplam {len(rapor)} işlem: {basarili} başarılı, {len(rapor) - basarili} başarısız/atlandı"])
    s.append([])
    s.append(["Site", "Klasör", "Dosya / Klasör", "Sonuç", "Açıklama", "Süre (sn)"])
    for h in s[4]:
        h.font = Font(bold=True, color="FFFFFF")
        h.fill = PatternFill("solid", fgColor="2F5597")
    yesil, kirmizi, sari = (PatternFill("solid", fgColor=c) for c in ("E2EFDA", "F8CBAD", "FFF2CC"))
    for r in rapor:
        s.append([r.site, r.klasor, r.oge, r.sonuc, r.aciklama, r.sure])
        renk = yesil if r.basarili else (sari if r.sonuc == "Atlandı" else kirmizi)
        s.cell(s.max_row, 4).fill = renk
    for harf, gen in zip("ABCDEF", (26, 40, 30, 16, 45, 10)):
        s.column_dimensions[harf].width = gen
    s.freeze_panes = "A5"
    kitap.save(yol)
