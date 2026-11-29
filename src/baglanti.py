"""Bağlantı: siteye FTP / FTPS ile bağlanır; listeleme, klasör açma, yükleme, silme."""
import ftplib
import os
import posixpath
import socket
import ssl
from dataclasses import dataclass
from datetime import datetime, timezone

ZAMAN_ASIMI = 20  # saniye


@dataclass
class Oge:
    ad: str
    yol: str
    klasor: bool
    boyut: int = 0
    tarih: str = ""


class BaglantiHatasi(Exception):
    pass


class _FTPS(ftplib.FTP_TLS):
    """Bazı sunucular dosya aktarımında aynı şifreli oturumun tekrar kullanılmasını ister."""

    def ntransfercmd(self, cmd, rest=None):
        conn, boyut = ftplib.FTP.ntransfercmd(self, cmd, rest)
        if self._prot_p:
            conn = self.context.wrap_socket(conn, server_hostname=self.host,
                                            session=self.sock.session)
        return conn, boyut


def _hata_metni(e):
    if isinstance(e, socket.gaierror):
        return "Sunucu adresi bulunamadı. Adresi kontrol edin."
    if isinstance(e, (socket.timeout, TimeoutError)):
        return "Sunucu cevap vermedi (zaman aşımı)."
    if isinstance(e, ConnectionRefusedError):
        return "Sunucu bağlantıyı reddetti. Port numarasını kontrol edin."
    if isinstance(e, ftplib.error_perm):
        m = str(e)
        if m.startswith("530"):
            return "Kullanıcı adı veya şifre yanlış."
        if m.startswith("550"):
            return "Bu işlem için izin yok ya da dosya/klasör bulunamadı."
        return f"Sunucu işlemi reddetti: {m}"
    if isinstance(e, ssl.SSLError):
        return "Şifreli (FTPS) bağlantı kurulamadı."
    return f"Beklenmeyen hata: {e}"


class Baglanti:
    def __init__(self, site):
        self.site = site
        self.ftp = None
        self.kullanilan_tur = None
        self.mlsd_var = True

    # ---------- bağlan / kapat ----------
    def _dene(self, sifreli):
        if sifreli:
            ftp = _FTPS(timeout=ZAMAN_ASIMI)
            ftp.encoding = "utf-8"
            ftp.connect(self.site.sunucu, self.site.port)
            ftp.auth()
            ftp.login(self.site.kullanici, self.site.sifre)
            ftp.prot_p()  # dosya aktarımı da şifreli
        else:
            ftp = ftplib.FTP(timeout=ZAMAN_ASIMI)
            ftp.encoding = "utf-8"
            ftp.connect(self.site.sunucu, self.site.port)
            ftp.login(self.site.kullanici, self.site.sifre)
        ftp.set_pasv(True)
        return ftp

    def baglan(self):
        """Bağlanır. Döner: 'FTPS' veya 'FTP'."""
        self.kapat()
        tur = self.site.tur
        denenecek = {"FTPS": [True], "FTP": [False]}.get(tur, [True, False])
        son_hata = None
        for sifreli in denenecek:
            try:
                self.ftp = self._dene(sifreli)
                if sifreli and len(denenecek) > 1:
                    # şifreli girişte dosya listesi de alınabiliyor mu? alınamıyorsa düz FTP'ye geç
                    try:
                        self.ftp.nlst(self.site.baslangic)
                    except ftplib.error_perm:
                        pass
                    except Exception as e:  # noqa: BLE001
                        son_hata = e
                        self.kapat()
                        continue
                self.kullanilan_tur = "FTPS" if sifreli else "FTP"
                try:
                    self.ftp.sendcmd("OPTS UTF8 ON")
                except ftplib.all_errors:
                    pass
                return self.kullanilan_tur
            except ftplib.error_perm as e:
                son_hata = e
                if str(e).startswith("530"):   # şifre yanlışsa diğer türü denemeye gerek yok
                    break
            except Exception as e:  # noqa: BLE001
                son_hata = e
        raise BaglantiHatasi(_hata_metni(son_hata))

    def kapat(self):
        if self.ftp:
            try:
                self.ftp.quit()
            except Exception:  # noqa: BLE001
                try:
                    self.ftp.close()
                except Exception:  # noqa: BLE001
                    pass
        self.ftp = None

    def _cagir(self, islev, *a):
        """Bağlantı kopmuşsa bir kez yeniden bağlanıp tekrar dener."""
        try:
            return islev(*a)
        except (ftplib.error_temp, EOFError, ConnectionError, OSError) as e:
            if isinstance(e, ftplib.error_perm):
                raise
            self.baglan()
            return islev(*a)

    # ---------- listeleme ----------
    def listele(self, yol):
        return self._cagir(self._listele, yol)

    def _listele(self, yol):
        try:
            ogeler = []
            if self.mlsd_var:
                try:
                    for ad, bilgi in self.ftp.mlsd(yol, facts=["type", "size", "modify"]):
                        t = bilgi.get("type", "")
                        if ad in (".", "..") or t in ("cdir", "pdir"):
                            continue
                        tarih = bilgi.get("modify", "")
                        if len(tarih) >= 14:  # sunucu UTC verir, yerel saate çevir
                            try:
                                zt = datetime.strptime(tarih[:14], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
                                tarih = zt.astimezone().strftime("%d.%m.%Y %H:%M")
                            except ValueError:
                                pass
                        ogeler.append(Oge(ad, posixpath.join(yol, ad), t == "dir",
                                          int(bilgi.get("size", 0) or 0), tarih))
                    return sorted(ogeler, key=lambda o: (not o.klasor, o.ad.lower()))
                except ftplib.error_perm as e:
                    if not str(e).startswith("500") and not str(e).startswith("502"):
                        raise
                    self.mlsd_var = False
            # MLSD desteklenmiyorsa: isimleri al, klasör mü diye içine girmeyi dene
            onceki = self.ftp.pwd()
            for tam in self.ftp.nlst(yol):
                ad = posixpath.basename(tam.rstrip("/"))
                if ad in (".", "..", ""):
                    continue
                oyol = posixpath.join(yol, ad)
                try:
                    self.ftp.cwd(oyol)
                    klasor = True
                except ftplib.error_perm:
                    klasor = False
                boyut = 0
                if not klasor:
                    try:
                        boyut = self.ftp.size(oyol) or 0
                    except ftplib.all_errors:
                        pass
                ogeler.append(Oge(ad, oyol, klasor, boyut))
            self.ftp.cwd(onceki)
            return sorted(ogeler, key=lambda o: (not o.klasor, o.ad.lower()))
        except ftplib.error_perm as e:
            raise BaglantiHatasi(_hata_metni(e)) from e

    # ---------- klasör açma / yükleme ----------
    def klasor_ac(self, ust, ad, varsa_kullan=False):
        yol = posixpath.join(ust, ad)
        try:
            self._cagir(self.ftp.mkd, yol)
        except ftplib.error_perm as e:
            if varsa_kullan and self._klasor_var(yol):
                return yol
            raise BaglantiHatasi(_hata_metni(e)) from e
        return yol

    def _klasor_var(self, yol):
        try:
            onceki = self.ftp.pwd()
            self.ftp.cwd(yol)
            self.ftp.cwd(onceki)
            return True
        except ftplib.all_errors:
            return False

    def dosya_yukle(self, yerel, hedef_klasor, ilerleme=None):
        hedef = posixpath.join(hedef_klasor, os.path.basename(yerel))

        def yap():
            with open(yerel, "rb") as f:
                self.ftp.storbinary(f"STOR {hedef}", f, blocksize=64 * 1024,
                                    callback=(lambda b: ilerleme(len(b))) if ilerleme else None)
        try:
            self._cagir(yap)
        except ftplib.error_perm as e:
            raise BaglantiHatasi(_hata_metni(e)) from e
        return hedef

    def klasor_yukle(self, yerel_klasor, hedef_klasor, ilerleme=None, birlestir=False):
        """Yerel klasörü içindekilerle birlikte yükler. Döner: oluşan üst klasörün yolu.
        birlestir=True: hedefte aynı isimli klasör varsa içine yazar (aynı dosyaların üstüne yazar)."""
        kok = self.klasor_ac(hedef_klasor, os.path.basename(os.path.normpath(yerel_klasor)), birlestir)
        for dizin, alt_klasorler, dosyalar in os.walk(yerel_klasor):
            goreli = os.path.relpath(dizin, yerel_klasor)
            uzak = kok if goreli == "." else posixpath.join(kok, *goreli.split(os.sep))
            for k in alt_klasorler:
                self.klasor_ac(uzak, k, birlestir)
            for d in dosyalar:
                self.dosya_yukle(os.path.join(dizin, d), uzak, ilerleme)
        return kok

    def ara(self, kok, isim, derinlik=4, tam_eslesme=True, atla=(), durdur=None, bulundu=None):
        """kok altında adı 'isim' olan klasörleri arar (en fazla 'derinlik' kat aşağı).
        atla: içine girilmeyecek klasör adları. Döner: bulunan klasör yolları."""
        hedef = isim.strip().lower()
        atla = {a.strip().lower() for a in atla if a.strip()}
        sonuc, kuyruk, bakilan = [], [(kok, 0)], 0
        while kuyruk:
            if durdur and durdur():
                break
            yol, kat = kuyruk.pop(0)
            try:
                ogeler = self.listele(yol)
            except BaglantiHatasi:
                continue           # izni olmayan klasörü sessizce geç
            bakilan += 1
            for o in ogeler:
                if not o.klasor:
                    continue
                ad = o.ad.lower()
                if (ad == hedef) if tam_eslesme else (hedef in ad):
                    sonuc.append(o.yol)
                    if bulundu:
                        bulundu(o.yol)
                if kat + 1 < derinlik and ad not in atla:
                    kuyruk.append((o.yol, kat + 1))
        return sonuc, bakilan

    def var_mi(self, klasor, ad):
        return any(o.ad == ad for o in self.listele(klasor))

    # ---------- silme ----------
    def sil(self, oge):
        """Dosyayı ya da klasörü (içindekilerle birlikte) siler."""
        if not oge.yol or oge.yol.rstrip("/") in ("", "/") or oge.yol.rstrip("/") == self.site.baslangic.rstrip("/"):
            raise BaglantiHatasi("Güvenlik: sitenin ana klasörü silinemez.")
        try:
            if oge.klasor:
                for alt in self.listele(oge.yol):
                    self.sil(alt)
                self._cagir(self.ftp.rmd, oge.yol)
            else:
                self._cagir(self.ftp.delete, oge.yol)
        except ftplib.error_perm as e:
            raise BaglantiHatasi(f"{oge.ad}: {_hata_metni(e)}") from e
