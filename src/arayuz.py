"""Arayüz: Klasör Listeleyici v2 ana penceresi (Tkinter)."""
import os
import posixpath
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import islem_gunlugu as gunluk
from baglanti import Baglanti, BaglantiHatasi, Oge
from site_kayitlari import DosyaKilitli, SifreYanlis, excelden_oku, sablon_olustur

SURUM = "2.0"
BOS = "__bos__"


def boyut_metni(b):
    for birim in ("B", "KB", "MB", "GB"):
        if b < 1024 or birim == "GB":
            return f"{b:.0f} {birim}" if birim == "B" else f"{b:.1f} {birim}"
        b /= 1024
    return ""


class Uygulama(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"Klasör Listeleyici v{SURUM} — Site Dosya Yöneticisi")
        self.geometry("1000x680")
        self.minsize(820, 520)
        self.ayar = gunluk.ayar_oku()
        self.siteler = []
        self.excel_sifresi = None
        self.bag = None
        self.mesgul = False
        self.kuyruk = queue.Queue()
        self.ogeler = {}            # ağaç kimliği -> Oge
        self._arayuzu_kur()
        self.after(100, self._kuyrugu_isle)
        if self.ayar.get("excel_yolu") and os.path.exists(self.ayar["excel_yolu"]):
            self.after(200, lambda: self.excel_yukle(self.ayar["excel_yolu"]))
        self.protocol("WM_DELETE_WINDOW", self._kapat)

    # ================= arayüz =================
    def _arayuzu_kur(self):
        menu = tk.Menu(self)
        ayar_m = tk.Menu(menu, tearoff=0)
        self.silme_modu = tk.StringVar(value=self.ayar.get("silme_modu", "tek"))
        alt = tk.Menu(ayar_m, tearoff=0)
        for kod, ad in gunluk.SILME_MODLARI.items():
            alt.add_radiobutton(label=ad, value=kod, variable=self.silme_modu, command=self._ayar_kaydet)
        ayar_m.add_cascade(label="Silme onayı", menu=alt)
        ayar_m.add_separator()
        ayar_m.add_command(label="Günlük klasörünü aç", command=self._gunluk_klasoru_ac)
        menu.add_cascade(label="Ayarlar", menu=ayar_m)
        self.config(menu=menu)

        ust = ttk.Frame(self, padding=8)
        ust.pack(fill="x")
        ttk.Label(ust, text="Şifre dosyası (Excel):").grid(row=0, column=0, sticky="w")
        self.excel_etiket = ttk.Label(ust, text="(seçilmedi)", foreground="#666")
        self.excel_etiket.grid(row=0, column=1, sticky="w", padx=6)
        ttk.Button(ust, text="Excel seç…", command=self.excel_sec).grid(row=0, column=2, padx=2)
        ttk.Button(ust, text="Boş şablon oluştur…", command=self.sablon).grid(row=0, column=3, padx=2)

        ttk.Label(ust, text="Site:").grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.site_kutu = ttk.Combobox(ust, state="readonly", width=48)
        self.site_kutu.grid(row=1, column=1, sticky="w", padx=6, pady=(8, 0))
        self.btn_baglan = ttk.Button(ust, text="Bağlan", command=self.baglan)
        self.btn_baglan.grid(row=1, column=2, padx=2, pady=(8, 0))
        ttk.Button(ust, text="Bağlantıyı test et", command=self.test_et).grid(row=1, column=3, padx=2, pady=(8, 0))
        self.durum = ttk.Label(ust, text="Bağlı değil", foreground="#a00")
        self.durum.grid(row=2, column=0, columnspan=4, sticky="w", pady=(6, 0))
        ust.columnconfigure(1, weight=1)

        araclar = ttk.Frame(self, padding=(8, 0))
        araclar.pack(fill="x")
        self.dugmeler = []
        for metin, islev in (("📁 Yeni alt klasör", self.yeni_klasor),
                             ("⬆ Dosya yükle", self.dosya_yukle),
                             ("⬆ Klasör yükle", self.klasor_yukle),
                             ("🗑 Sil", self.sil),
                             ("↻ Yenile", self.yenile),
                             ("↶ Geri al…", self.geri_al)):
            b = ttk.Button(araclar, text=metin, command=islev, state="disabled")
            b.pack(side="left", padx=2, pady=6)
            self.dugmeler.append(b)
        self.hedef_etiket = ttk.Label(araclar, text="", foreground="#245")
        self.hedef_etiket.pack(side="left", padx=12)

        orta = ttk.PanedWindow(self, orient="vertical")
        orta.pack(fill="both", expand=True, padx=8, pady=4)
        agac_cerceve = ttk.Frame(orta)
        self.agac = ttk.Treeview(agac_cerceve, columns=("boyut", "tarih"), selectmode="extended")
        self.agac.heading("#0", text="Ad")
        self.agac.heading("boyut", text="Boyut")
        self.agac.heading("tarih", text="Değiştirilme")
        self.agac.column("#0", width=520)
        self.agac.column("boyut", width=100, anchor="e")
        self.agac.column("tarih", width=150)
        kay = ttk.Scrollbar(agac_cerceve, orient="vertical", command=self.agac.yview)
        self.agac.configure(yscrollcommand=kay.set)
        self.agac.pack(side="left", fill="both", expand=True)
        kay.pack(side="right", fill="y")
        self.agac.bind("<<TreeviewOpen>>", self._klasor_acildi)
        self.agac.bind("<<TreeviewSelect>>", lambda e: self._hedefi_goster())
        orta.add(agac_cerceve, weight=4)

        kayit_cerceve = ttk.Frame(orta)
        self.kayit = tk.Text(kayit_cerceve, height=8, state="disabled", wrap="word", font=("Segoe UI", 9))
        self.kayit.pack(fill="both", expand=True)
        orta.add(kayit_cerceve, weight=1)

        alt_c = ttk.Frame(self, padding=(8, 0, 8, 8))
        alt_c.pack(fill="x")
        self.ilerleme = ttk.Progressbar(alt_c, mode="determinate")
        self.ilerleme.pack(fill="x")

    def _ayar_kaydet(self):
        self.ayar["silme_modu"] = self.silme_modu.get()
        gunluk.ayar_yaz(self.ayar)
        self.yaz(f"Silme onayı ayarı: {gunluk.SILME_MODLARI[self.silme_modu.get()]}")

    def _gunluk_klasoru_ac(self):
        yol = gunluk.veri_klasoru()
        if sys.platform.startswith("win"):
            os.startfile(yol)  # noqa: S606
        elif sys.platform == "darwin":
            subprocess.Popen(["open", yol])
        else:
            subprocess.Popen(["xdg-open", yol])

    def yaz(self, metin):
        self.kayit.configure(state="normal")
        self.kayit.insert("end", metin + "\n")
        self.kayit.see("end")
        self.kayit.configure(state="disabled")

    # ================= arka plan işleri =================
    def arka(self, is_, bitince=None, mesaj="Çalışıyor…"):
        """Siteyle konuşan işleri arka planda yapar ki pencere donmasın."""
        if self.mesgul:
            messagebox.showinfo("Bekleyin", "Önceki işlem sürüyor.")
            return
        self.mesgul = True
        self.config(cursor="watch")
        self.durum_eski = self.durum.cget("text")
        self.durum.configure(text=mesaj)

        def calis():
            try:
                self.kuyruk.put(("tamam", bitince, is_()))
            except BaglantiHatasi as e:
                self.kuyruk.put(("hata", None, str(e)))
            except Exception as e:  # noqa: BLE001
                self.kuyruk.put(("hata", None, f"Beklenmeyen hata: {e}"))
        threading.Thread(target=calis, daemon=True).start()

    def _kuyrugu_isle(self):
        try:
            while True:
                tur, bitince, veri = self.kuyruk.get_nowait()
                if tur == "ilerleme":
                    self.ilerleme["value"] = veri
                    continue
                self.mesgul = False
                self.config(cursor="")
                self.durum.configure(text=self.durum_eski)
                if tur == "hata":
                    self.yaz("❌ " + veri)
                    messagebox.showerror("Hata", veri)
                elif bitince:
                    bitince(veri)
        except queue.Empty:
            pass
        self.after(100, self._kuyrugu_isle)

    # ================= Excel =================
    def sablon(self):
        yol = filedialog.asksaveasfilename(title="Boş şablonu kaydet", defaultextension=".xlsx",
                                           initialfile="siteler.xlsx", filetypes=[("Excel", "*.xlsx")])
        if yol:
            sablon_olustur(yol)
            self.yaz(f"Şablon oluşturuldu: {yol}")
            messagebox.showinfo("Şablon", "Şablon oluşturuldu. Doldurup kaydedin, sonra 'Excel seç' ile gösterin.\n\n"
                                "Öneri: Excel'de Dosya > Bilgi > Çalışma Kitabını Koru > Parolayla Şifrele "
                                "ile dosyaya şifre koyun.")

    def excel_sec(self):
        yol = filedialog.askopenfilename(title="Şifre dosyasını seçin", filetypes=[("Excel", "*.xlsx")])
        if yol:
            self.excel_sifresi = None
            self.excel_yukle(yol)

    def excel_yukle(self, yol):
        while True:
            try:
                self.siteler, uyarilar = excelden_oku(yol, self.excel_sifresi)
                break
            except DosyaKilitli:
                s = simpledialog.askstring("Excel şifresi", "Excel dosyası kilitli. Dosyanın açılış şifresini girin:",
                                           show="*", parent=self)
                if not s:
                    return
                self.excel_sifresi = s
            except SifreYanlis:
                messagebox.showerror("Excel şifresi", "Excel dosya şifresi yanlış.")
                self.excel_sifresi = None
            except PermissionError:
                messagebox.showerror("Excel", "Dosya okunamadı. Excel'de açıksa kapatıp tekrar deneyin.")
                return
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("Excel", f"Excel okunamadı: {e}")
                return
        self.ayar["excel_yolu"] = yol
        gunluk.ayar_yaz(self.ayar)
        self.excel_etiket.configure(text=yol, foreground="#000")
        self.site_kutu["values"] = [s.ad for s in self.siteler]
        adlar = [s.ad for s in self.siteler]
        if self.ayar.get("son_site") in adlar:
            self.site_kutu.current(adlar.index(self.ayar["son_site"]))
        elif adlar:
            self.site_kutu.current(0)
        self.yaz(f"Excel okundu: {len(self.siteler)} site." + (" (şifreli dosya)" if self.excel_sifresi else ""))
        for u in uyarilar:
            self.yaz("⚠ " + u)

    def _secili_site(self):
        i = self.site_kutu.current()
        if i < 0:
            messagebox.showinfo("Site", "Önce Excel dosyasını seçip listeden bir site seçin.")
            return None
        return self.siteler[i]

    # ================= bağlantı =================
    def test_et(self):
        site = self._secili_site()
        if not site:
            return

        def is_():
            b = Baglanti(site)
            tur = b.baglan()
            adet = len(b.listele(site.baslangic))
            b.kapat()
            return tur, adet

        def bitti(s):
            tur, adet = s
            m = f"✅ {site.ad}: bağlantı başarılı ({self._tur_metni(tur)}). Başlangıç klasöründe {adet} öğe var."
            self.yaz(m)
            messagebox.showinfo("Test", m)
        self.arka(is_, bitti, "Test ediliyor…")

    @staticmethod
    def _tur_metni(tur):
        return "FTPS — şifreli" if tur == "FTPS" else "FTP — şifresiz"

    def baglan(self):
        site = self._secili_site()
        if not site:
            return
        if self.bag:
            self.bag.kapat()
        bag = Baglanti(site)

        def is_():
            tur = bag.baglan()
            return tur, bag.listele(site.baslangic)

        def bitti(s):
            tur, ogeler = s
            self.bag = bag
            self.ayar["son_site"] = site.ad
            gunluk.ayar_yaz(self.ayar)
            self.durum_eski = f"Bağlı: {site.ad}  ({self._tur_metni(tur)})"
            self.durum.configure(text=self.durum_eski, foreground="#070" if tur == "FTPS" else "#a60")
            if tur == "FTP":
                self.yaz("⚠ Bu site şifreli bağlantıyı desteklemedi; bilgiler şifresiz gidiyor.")
            for b in self.dugmeler:
                b.configure(state="normal")
            self.agac.delete(*self.agac.get_children())
            self.ogeler.clear()
            kok = self.agac.insert("", "end", text="🌐 " + site.baslangic, open=True)
            self.ogeler[kok] = Oge(site.baslangic, site.baslangic, True)
            self._doldur(kok, ogeler)
            self.agac.selection_set(kok)
            self.yaz(f"Bağlandı: {site.ad}")
        self.arka(is_, bitti, "Bağlanıyor…")

    # ================= ağaç =================
    def _doldur(self, ebeveyn, ogeler):
        for c in self.agac.get_children(ebeveyn):
            self.agac.delete(c)
            self.ogeler.pop(c, None)
        for o in ogeler:
            k = self.agac.insert(ebeveyn, "end", text=("📁 " if o.klasor else "📄 ") + o.ad,
                                 values=("" if o.klasor else boyut_metni(o.boyut), o.tarih))
            self.ogeler[k] = o
            if o.klasor:
                self.agac.insert(k, "end", iid=f"{k}{BOS}", text="…")

    def _klasor_acildi(self, _):
        k = self.agac.focus()
        cocuklar = self.agac.get_children(k)
        if len(cocuklar) == 1 and cocuklar[0].endswith(BOS):
            self._klasoru_yenile(k)

    def _klasoru_yenile(self, k, sonra=None):
        oge = self.ogeler.get(k)
        if not oge or not self.bag:
            return

        def bitti(ogeler):
            if self.agac.exists(k):
                self._doldur(k, ogeler)
                self.agac.item(k, open=True)
            if sonra:
                sonra()
        self.arka(lambda: self.bag.listele(oge.yol), bitti, "Klasör okunuyor…")

    def _hedef(self):
        """İşlemin yapılacağı klasör: seçili klasör; dosya seçiliyse onun klasörü."""
        sec = self.agac.selection()
        if not sec:
            kokler = self.agac.get_children("")
            return kokler[0] if kokler else None
        k = sec[0]
        if not self.ogeler.get(k, Oge("", "", False)).klasor:
            k = self.agac.parent(k)
        return k

    def _hedefi_goster(self):
        k = self._hedef()
        if k and k in self.ogeler:
            self.hedef_etiket.configure(text=f"Hedef klasör: {self.ogeler[k].yol}")

    def yenile(self):
        k = self._hedef()
        if k:
            self._klasoru_yenile(k)

    # ================= işlemler =================
    def yeni_klasor(self):
        k = self._hedef()
        if not k:
            return
        ust = self.ogeler[k].yol
        ad = simpledialog.askstring("Yeni alt klasör", f"'{ust}' içine açılacak klasörün adı:", parent=self)
        if not ad:
            return
        ad = ad.strip().replace("/", "-").replace("\\", "-")
        site = self.bag.site.ad

        def is_():
            yol = self.bag.klasor_ac(ust, ad)
            gunluk.yaz(site, "klasor_ac", yol, True)
            return yol

        def bitti(yol):
            self.yaz(f"📁 Klasör açıldı: {yol}")
            self._klasoru_yenile(k)
        self.arka(is_, bitti, "Klasör açılıyor…")

    def _yukle(self, yollar, klasor_mu):
        k = self._hedef()
        if not k:
            return
        hedef = self.ogeler[k].yol
        site = self.bag.site.ad
        toplam = 0
        for y in yollar:
            if klasor_mu:
                for d, _, fs in os.walk(y):
                    toplam += sum(os.path.getsize(os.path.join(d, f)) for f in fs)
            else:
                toplam += os.path.getsize(y)
        toplam = max(toplam, 1)
        gonderilen = [0]

        def ilerle(n):
            gonderilen[0] += n
            self.kuyruk.put(("ilerleme", None, 100 * gonderilen[0] / toplam))

        mevcut = {o.ad for o in self.bag.listele(hedef)} if not self.mesgul else set()
        cakisan = [os.path.basename(os.path.normpath(y)) for y in yollar
                   if os.path.basename(os.path.normpath(y)) in mevcut]
        if cakisan:
            if klasor_mu:
                messagebox.showwarning("Aynı isim", "Hedefte aynı isimde klasör var:\n" + "\n".join(cakisan)
                                       + "\n\nÖnce adını değiştirin ya da başka klasöre yükleyin.")
                return
            if not messagebox.askyesno("Üzerine yaz?", "Hedefte aynı isimde dosya var:\n" + "\n".join(cakisan)
                                       + "\n\nÜzerine yazılsın mı?"):
                return

        def is_():
            sonuc = []
            for y in yollar:
                if klasor_mu:
                    uz = self.bag.klasor_yukle(y, hedef, ilerle)
                else:
                    uz = self.bag.dosya_yukle(y, hedef, ilerle)
                gunluk.yaz(site, "yukle", uz, klasor_mu)
                sonuc.append(uz)
            return sonuc

        def bitti(sonuc):
            self.ilerleme["value"] = 0
            for s in sonuc:
                self.yaz(f"⬆ Yüklendi: {s}")
            self._klasoru_yenile(k)
        self.ilerleme["value"] = 0
        self.arka(is_, bitti, "Yükleniyor…")

    def dosya_yukle(self):
        yollar = filedialog.askopenfilenames(title="Yüklenecek dosyaları seçin")
        if yollar:
            self._yukle(list(yollar), False)

    def klasor_yukle(self):
        yol = filedialog.askdirectory(title="Yüklenecek klasörü seçin (içindekilerle birlikte)")
        if yol:
            self._yukle([yol], True)

    # ---------- silme ----------
    def _toplu_onay(self, ogeler):
        """'Birden fazla dosya veya klasör silme işlemine onay verin' penceresi.
        Döner: True / False."""
        p = tk.Toplevel(self)
        p.title("Silme onayı")
        p.transient(self)
        p.grab_set()
        ttk.Label(p, text="⚠ Birden fazla dosya veya klasör silme işlemine onay verin",
                  font=("Segoe UI", 10, "bold"), foreground="#a00", padding=10).pack(anchor="w")
        klasor_sayisi = sum(o.klasor for o in ogeler)
        ttk.Label(p, padding=(10, 0), text=f"{len(ogeler)} öğe silinecek ({klasor_sayisi} klasör, "
                  f"{len(ogeler) - klasor_sayisi} dosya). Klasörler içindekilerle birlikte silinir.").pack(anchor="w")
        liste = tk.Listbox(p, height=min(12, len(ogeler)), width=80)
        for o in ogeler:
            liste.insert("end", ("📁 " if o.klasor else "📄 ") + o.yol)
        liste.pack(fill="both", expand=True, padx=10, pady=8)
        bir_daha = tk.BooleanVar(value=False)
        ttk.Checkbutton(p, text="Bundan sonra sorma (Ayarlar > Silme onayı'ndan geri açılır)",
                        variable=bir_daha).pack(anchor="w", padx=10)
        cevap = {"evet": False}

        def evet():
            cevap["evet"] = True
            if bir_daha.get():
                self.silme_modu.set("sorma")
                self._ayar_kaydet()
            p.destroy()
        d = ttk.Frame(p, padding=10)
        d.pack(fill="x")
        ttk.Button(d, text="Vazgeç", command=p.destroy).pack(side="right", padx=4)
        ttk.Button(d, text="Evet, sil", command=evet).pack(side="right")
        p.wait_window()
        return cevap["evet"]

    def _onayla(self, ogeler):
        mod = self.silme_modu.get()
        if mod == "sorma":
            return ogeler
        if mod == "her":
            return [o for o in ogeler if messagebox.askyesno(
                "Silme onayı", f"Silinsin mi?\n\n{o.yol}" + ("\n\n(Klasör içindekilerle birlikte silinir.)" if o.klasor else ""))]
        # tek uyarı
        if len(ogeler) == 1 and not ogeler[0].klasor:
            return ogeler if messagebox.askyesno("Silme onayı", f"Bu dosya silinsin mi?\n\n{ogeler[0].yol}") else []
        return ogeler if self._toplu_onay(ogeler) else []

    def _sil_calistir(self, ogeler, sonra):
        site = self.bag.site.ad

        def is_():
            silinen, hatalar = [], []
            for o in ogeler:
                try:
                    self.bag.sil(o)
                    gunluk.yaz(site, "sil", o.yol, o.klasor)
                    silinen.append(o.yol)
                except BaglantiHatasi as e:
                    hatalar.append(str(e))
            return silinen, hatalar

        def bitti(s):
            silinen, hatalar = s
            for y in silinen:
                self.yaz(f"🗑 Silindi: {y}")
            for h in hatalar:
                self.yaz("❌ " + h)
            if hatalar:
                messagebox.showwarning("Silme", "Bazı öğeler silinemedi:\n" + "\n".join(hatalar))
            sonra()
        self.arka(is_, bitti, "Siliniyor…")

    def sil(self):
        sec = [k for k in self.agac.selection() if k in self.ogeler and self.agac.parent(k)]
        if not sec:
            messagebox.showinfo("Sil", "Silmek için ağaçtan dosya/klasör seçin (ana klasör silinemez).")
            return
        ogeler = [self.ogeler[k] for k in sec]
        # içi de seçilmiş klasörlerin alt öğelerini tekrar silmeye çalışma
        ogeler = [o for o in ogeler if not any(o.yol.startswith(u.yol.rstrip("/") + "/")
                                               for u in ogeler if u.klasor and u is not o)]
        onayli = self._onayla(ogeler)
        if not onayli:
            return
        ebeveynler = {self.agac.parent(k) for k in sec}
        ebeveyn = next(iter(ebeveynler))
        self._sil_calistir(onayli, lambda: self.agac.exists(ebeveyn) and self._klasoru_yenile(ebeveyn))

    # ---------- geri al ----------
    def geri_al(self):
        site = self.bag.site.ad
        kayitlar = gunluk.geri_alinabilirler(site)
        if not kayitlar:
            messagebox.showinfo("Geri al", "Bu sitede programın yaptığı ve hâlâ duran bir değişiklik yok.")
            return
        p = tk.Toplevel(self)
        p.title("Geri al — programın bu sitede yaptıkları")
        p.transient(self)
        p.grab_set()
        ttk.Label(p, padding=10, text="Silinerek geri alınacakları seçin (Ctrl ile birden fazla). "
                  "Klasörler içindekilerle birlikte silinir.").pack(anchor="w")
        liste = tk.Listbox(p, selectmode="extended", height=min(15, len(kayitlar)), width=90)
        for k in kayitlar:
            liste.insert("end", f"{k['zaman']}   {'📁' if k.get('klasor') else '📄'} {k['yol']}")
        liste.pack(fill="both", expand=True, padx=10)

        def sil_secilen():
            secim = [kayitlar[i] for i in liste.curselection()]
            if not secim:
                return
            p.destroy()
            ogeler = [Oge(posixpath.basename(k["yol"]), k["yol"], bool(k.get("klasor"))) for k in secim]
            onayli = self._onayla(ogeler)
            if onayli:
                kokler = self.agac.get_children("")
                self._sil_calistir(onayli, lambda: kokler and self._klasoru_yenile(kokler[0]))
        d = ttk.Frame(p, padding=10)
        d.pack(fill="x")
        ttk.Button(d, text="Kapat", command=p.destroy).pack(side="right", padx=4)
        ttk.Button(d, text="Seçilenleri sil (geri al)", command=sil_secilen).pack(side="right")

    def _kapat(self):
        if self.bag:
            self.bag.kapat()
        self.destroy()


if __name__ == "__main__":
    Uygulama().mainloop()
