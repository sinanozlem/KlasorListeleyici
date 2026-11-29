"""Arayüz: Klasör Listeleyici v3 ana penceresi (Tkinter).

Sekmeler: 1. Siteler (bağlantı durumu) · 2. Klasörler (tüm sitelerin ağacı)
          3. Ara ve Toplu Yükle · 4. Rapor
"""
import os
import posixpath
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import coklu
import islem_gunlugu as gunluk
from baglanti import BaglantiHatasi, Oge
from site_kayitlari import DosyaKilitli, SifreYanlis, excelden_oku, sablon_olustur

SURUM = "3.0"
BOS = "__bos__"
DURUM_METNI = {"bekliyor": "⏳ Bekliyor", "baglaniyor": "🔄 Bağlanıyor…", "bagli": "✅ Bağlandı",
               "hata": "❌ Bağlanamadı"}


def boyut_metni(b):
    for birim in ("B", "KB", "MB", "GB"):
        if b < 1024 or birim == "GB":
            return f"{b:.0f} {birim}" if birim == "B" else f"{b:.1f} {birim}"
        b /= 1024
    return ""


class Uygulama(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"Klasör Listeleyici v{SURUM} — Çoklu Site Dosya Yöneticisi")
        self.geometry("1150x760")
        self.minsize(950, 600)
        self.ayar = gunluk.ayar_oku()
        self.siteler, self.durumlar = [], []
        self.excel_sifresi = None
        self.mesgul = False
        self.durdur = threading.Event()
        self.kuyruk = queue.Queue()
        self.ogeler = {}            # klasör ağacı kimliği -> (SiteDurumu, Oge)
        self.hedefler = {}          # hedef listesi kimliği -> (SiteDurumu, klasör yolu)
        self.isaretli = set()       # işaretli hedef kimlikleri
        self.yereller = []          # yüklenecek dosya/klasörler
        self.rapor = []
        self._arayuzu_kur()
        self.after(100, self._kuyrugu_isle)
        if self.ayar.get("excel_yolu") and os.path.exists(self.ayar["excel_yolu"]):
            self.after(200, lambda: self.excel_yukle(self.ayar["excel_yolu"]))
        self.protocol("WM_DELETE_WINDOW", self._kapat)

    # ======================================================= arayüz kurulumu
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
        self.btn_baglan = ttk.Button(ust, text="🔌 Tüm sitelere bağlan", command=self.tumune_baglan)
        self.btn_baglan.grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.genel_durum = ttk.Label(ust, text="Bağlı değil", foreground="#a00")
        self.genel_durum.grid(row=1, column=1, columnspan=3, sticky="w", padx=6, pady=(8, 0))
        ust.columnconfigure(1, weight=1)

        govde = ttk.PanedWindow(self, orient="vertical")
        govde.pack(fill="both", expand=True, padx=8, pady=4)
        self.sekmeler = ttk.Notebook(govde)
        govde.add(self.sekmeler, weight=5)
        self._sekme_siteler()
        self._sekme_klasorler()
        self._sekme_ara()
        self._sekme_rapor()

        kayit_c = ttk.Frame(govde)
        self.kayit = tk.Text(kayit_c, height=6, state="disabled", wrap="word", font=("Segoe UI", 9))
        self.kayit.pack(fill="both", expand=True)
        govde.add(kayit_c, weight=1)

        alt_c = ttk.Frame(self, padding=(8, 0, 8, 8))
        alt_c.pack(fill="x")
        self.ilerleme = ttk.Progressbar(alt_c, mode="determinate")
        self.ilerleme.pack(side="left", fill="x", expand=True)
        self.btn_durdur = ttk.Button(alt_c, text="⏹ Durdur", command=self.durdur.set, state="disabled")
        self.btn_durdur.pack(side="left", padx=(6, 0))

    def _tablo(self, ebeveyn, sutunlar, yukseklik=10, secim="browse"):
        c = ttk.Frame(ebeveyn)
        t = ttk.Treeview(c, columns=[s[0] for s in sutunlar], show="headings", height=yukseklik, selectmode=secim)
        for ad, baslik, gen in sutunlar:
            t.heading(ad, text=baslik)
            t.column(ad, width=gen, anchor="w")
        k = ttk.Scrollbar(c, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=k.set)
        t.pack(side="left", fill="both", expand=True)
        k.pack(side="right", fill="y")
        t.tag_configure("iyi", foreground="#0a6b0a")
        t.tag_configure("kotu", foreground="#b00000")
        t.tag_configure("sari", foreground="#9a6a00")
        return c, t

    # ---------- 1. Siteler ----------
    def _sekme_siteler(self):
        f = ttk.Frame(self.sekmeler, padding=6)
        self.sekmeler.add(f, text="1. Siteler")
        c, self.site_tablo = self._tablo(f, [("site", "Site", 220), ("sunucu", "Sunucu", 220),
                                             ("durum", "Durum", 130), ("aciklama", "Açıklama", 420)], 14)
        c.pack(fill="both", expand=True)
        ttk.Label(f, foreground="#555", text="İpucu: Bir site bağlanamazsa sebebi sağdaki sütunda yazar. "
                  "'Adres bulunamadı' derse Excel'de sitenin kendi adresini ya da sunucu IP'sini deneyin.").pack(anchor="w", pady=(6, 0))

    # ---------- 2. Klasörler ----------
    def _sekme_klasorler(self):
        f = ttk.Frame(self.sekmeler, padding=6)
        self.sekmeler.add(f, text="2. Klasörler")
        ar = ttk.Frame(f)
        ar.pack(fill="x")
        self.agac_dugmeleri = []
        for metin, islev in (("📁 Yeni alt klasör", self.yeni_klasor), ("⬆ Dosya yükle", self.dosya_yukle),
                             ("⬆ Klasör yükle", self.klasor_yukle), ("🗑 Sil", self.sil),
                             ("↻ Yenile", self.yenile), ("↶ Geri al…", self.geri_al),
                             ("➕ Toplu yükleme hedeflerine ekle", self.hedeflere_ekle)):
            b = ttk.Button(ar, text=metin, command=islev)
            b.pack(side="left", padx=2, pady=4)
            self.agac_dugmeleri.append(b)
        self.hedef_etiket = ttk.Label(f, text="", foreground="#245")
        self.hedef_etiket.pack(anchor="w")
        c = ttk.Frame(f)
        c.pack(fill="both", expand=True)
        self.agac = ttk.Treeview(c, columns=("boyut", "tarih"), selectmode="extended")
        self.agac.heading("#0", text="Ad")
        self.agac.heading("boyut", text="Boyut")
        self.agac.heading("tarih", text="Değiştirilme")
        self.agac.column("#0", width=600)
        self.agac.column("boyut", width=100, anchor="e")
        self.agac.column("tarih", width=150)
        k = ttk.Scrollbar(c, orient="vertical", command=self.agac.yview)
        self.agac.configure(yscrollcommand=k.set)
        self.agac.pack(side="left", fill="both", expand=True)
        k.pack(side="right", fill="y")
        self.agac.bind("<<TreeviewOpen>>", self._klasor_acildi)
        self.agac.bind("<<TreeviewSelect>>", lambda e: self._hedefi_goster())

    # ---------- 3. Ara ve Toplu Yükle ----------
    def _sekme_ara(self):
        f = ttk.Frame(self.sekmeler, padding=6)
        self.sekmeler.add(f, text="3. Ara ve Toplu Yükle")

        ara = ttk.LabelFrame(f, text=" ① Tüm sitelerde klasör ara ", padding=6)
        ara.pack(fill="x")
        ttk.Label(ara, text="Klasör adı:").grid(row=0, column=0, sticky="w")
        self.ara_ad = ttk.Entry(ara, width=24)
        self.ara_ad.grid(row=0, column=1, sticky="w", padx=4)
        self.ara_ad.bind("<Return>", lambda e: self.tumunde_ara())
        ttk.Label(ara, text="Derinlik (kat):").grid(row=0, column=2, sticky="e", padx=(12, 0))
        self.ara_derinlik = tk.Spinbox(ara, from_=1, to=10, width=4)
        self.ara_derinlik.delete(0, "end")
        self.ara_derinlik.insert(0, str(self.ayar.get("ara_derinlik", 4)))
        self.ara_derinlik.grid(row=0, column=3, sticky="w", padx=4)
        self.ara_icinde = tk.BooleanVar(value=False)
        ttk.Checkbutton(ara, text="Adında geçenler de (ör. sinan-eski)", variable=self.ara_icinde).grid(row=0, column=4, padx=12)
        ttk.Button(ara, text="🔍 Tüm sitelerde ara", command=self.tumunde_ara).grid(row=0, column=5, padx=4)
        ttk.Label(ara, text="İçine bakılmayacak klasörler:").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.ara_atla = ttk.Entry(ara)
        self.ara_atla.insert(0, self.ayar.get("ara_atla", coklu.VARSAYILAN_ATLA))
        self.ara_atla.grid(row=1, column=1, columnspan=5, sticky="we", padx=4, pady=(6, 0))
        ara.columnconfigure(5, weight=1)

        orta = ttk.PanedWindow(f, orient="horizontal")
        orta.pack(fill="both", expand=True, pady=6)

        sol = ttk.LabelFrame(orta, text=" ② Hedef klasörler (tıklayarak işaretleyin) ", padding=6)
        orta.add(sol, weight=3)
        c, self.hedef_tablo = self._tablo(sol, [("isaret", "✓", 40), ("site", "Site", 180),
                                                ("klasor", "Klasör", 380)], 12)
        self.hedef_tablo.column("isaret", anchor="center")
        c.pack(fill="both", expand=True)
        self.hedef_tablo.bind("<Button-1>", self._hedef_tikla)
        hb = ttk.Frame(sol)
        hb.pack(fill="x", pady=(4, 0))
        ttk.Button(hb, text="Tümünü işaretle", command=lambda: self._hepsini_isaretle(True)).pack(side="left")
        ttk.Button(hb, text="Hiçbiri", command=lambda: self._hepsini_isaretle(False)).pack(side="left", padx=4)
        ttk.Button(hb, text="Listeyi temizle", command=self._hedefleri_temizle).pack(side="left")
        self.hedef_sayac = ttk.Label(hb, text="0 hedef işaretli", foreground="#245")
        self.hedef_sayac.pack(side="right")

        sag = ttk.LabelFrame(orta, text=" ③ Yüklenecek dosya / klasörler ", padding=6)
        orta.add(sag, weight=2)
        self.yerel_liste = tk.Listbox(sag, height=10, selectmode="extended")
        self.yerel_liste.pack(fill="both", expand=True)
        yb = ttk.Frame(sag)
        yb.pack(fill="x", pady=(4, 0))
        ttk.Button(yb, text="+ Dosya", command=self._yerel_dosya_ekle).pack(side="left")
        ttk.Button(yb, text="+ Klasör", command=self._yerel_klasor_ekle).pack(side="left", padx=4)
        ttk.Button(yb, text="Çıkar", command=self._yerel_cikar).pack(side="left")

        self.btn_toplu = ttk.Button(f, text="④ ⬆  İşaretli klasörlere yükle", command=self.toplu_yukle)
        self.btn_toplu.pack(fill="x", ipady=6)

    # ---------- 4. Rapor ----------
    def _sekme_rapor(self):
        f = ttk.Frame(self.sekmeler, padding=6)
        self.sekmeler.add(f, text="4. Rapor")
        self.rapor_ozet = ttk.Label(f, text="Henüz toplu işlem yapılmadı.", font=("Segoe UI", 10, "bold"))
        self.rapor_ozet.pack(anchor="w", pady=(0, 6))
        c, self.rapor_tablo = self._tablo(f, [("site", "Site", 170), ("klasor", "Klasör", 260),
                                              ("oge", "Dosya / Klasör", 200), ("sonuc", "Sonuç", 120),
                                              ("aciklama", "Açıklama", 300), ("sure", "Süre (sn)", 70)], 14)
        c.pack(fill="both", expand=True)
        rb = ttk.Frame(f)
        rb.pack(fill="x", pady=(6, 0))
        ttk.Button(rb, text="💾 Raporu Excel olarak kaydet", command=self.rapor_kaydet).pack(side="left")
        ttk.Button(rb, text="↶ Son toplu yüklemeyi geri al", command=self.son_partiyi_geri_al).pack(side="left", padx=6)

    # ======================================================= yardımcılar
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

    def ui(self, islev):
        """Arka plandaki işten pencereye güvenli şekilde iş gönderir."""
        self.kuyruk.put(("cagir", None, islev))

    def arka(self, is_, bitince=None, mesaj="Çalışıyor…", durdurulabilir=False):
        """Siteyle konuşan işleri arka planda yapar ki pencere donmasın. Aynı anda tek iş."""
        if self.mesgul:
            messagebox.showinfo("Bekleyin", "Önceki işlem sürüyor.")
            return False
        self.mesgul = True
        self.durdur.clear()
        self.config(cursor="watch")
        self._eski_durum = self.genel_durum.cget("text")
        self.genel_durum.configure(text=mesaj)
        if durdurulabilir:
            self.btn_durdur.configure(state="normal")

        def calis():
            try:
                self.kuyruk.put(("tamam", bitince, is_()))
            except BaglantiHatasi as e:
                self.kuyruk.put(("hata", None, str(e)))
            except Exception as e:  # noqa: BLE001
                self.kuyruk.put(("hata", None, f"Beklenmeyen hata: {e}"))
        threading.Thread(target=calis, daemon=True).start()
        return True

    def _kuyrugu_isle(self):
        try:
            while True:
                tur, bitince, veri = self.kuyruk.get_nowait()
                if tur == "cagir":
                    veri()
                    continue
                if tur == "ilerleme":
                    self.ilerleme["value"] = veri
                    continue
                self.mesgul = False
                self.config(cursor="")
                self.btn_durdur.configure(state="disabled")
                self.genel_durum.configure(text=self._eski_durum)
                if tur == "hata":
                    self.yaz("❌ " + veri)
                    messagebox.showerror("Hata", veri)
                elif bitince:
                    bitince(veri)
        except queue.Empty:
            pass
        self.after(80, self._kuyrugu_isle)

    def _bagli(self):
        return [sd for sd in self.durumlar if sd.durum == "bagli"]

    def _genel_durumu_guncelle(self):
        b = len(self._bagli())
        renk = "#070" if b and b == len(self.durumlar) else ("#a60" if b else "#a00")
        self._eski_durum = f"{len(self.durumlar)} siteden {b} tanesine bağlı"
        self.genel_durum.configure(text=self._eski_durum, foreground=renk)

    # ======================================================= Excel
    def sablon(self):
        yol = filedialog.asksaveasfilename(title="Boş şablonu kaydet", defaultextension=".xlsx",
                                           initialfile="siteler.xlsx", filetypes=[("Excel", "*.xlsx")])
        if yol:
            sablon_olustur(yol)
            self.yaz(f"Şablon oluşturuldu: {yol}")
            messagebox.showinfo("Şablon", "Şablon oluşturuldu. Her satıra bir site yazıp kaydedin, sonra "
                                "'Excel seç' ile gösterin.\n\nÖneri: Excel'de Dosya > Bilgi > Çalışma Kitabını "
                                "Koru > Parolayla Şifrele ile dosyaya şifre koyun.")

    def excel_sec(self):
        yol = filedialog.askopenfilename(title="Şifre dosyasını seçin", filetypes=[("Excel", "*.xlsx")])
        if yol:
            self.excel_sifresi = None
            self.excel_yukle(yol)

    def excel_yukle(self, yol):
        if self.mesgul:
            messagebox.showinfo("Bekleyin", "Önceki işlem sürüyor; bitince Excel'i yeniden seçin.")
            return
        while True:
            try:
                siteler, uyarilar = excelden_oku(yol, self.excel_sifresi)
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
        coklu.hepsini_kapat(self.durumlar)
        self.siteler = siteler
        self.durumlar = [coklu.SiteDurumu(s) for s in siteler]
        self.ayar["excel_yolu"] = yol
        gunluk.ayar_yaz(self.ayar)
        self.excel_etiket.configure(text=yol, foreground="#000")
        self.site_tablo.delete(*self.site_tablo.get_children())
        for i, sd in enumerate(self.durumlar):
            self.site_tablo.insert("", "end", iid=str(i), values=(sd.ad, f"{sd.site.sunucu}:{sd.site.port}",
                                                                  DURUM_METNI["bekliyor"], ""))
        self.agac.delete(*self.agac.get_children())
        self.ogeler.clear()
        self._hedefleri_temizle()
        self.genel_durum.configure(text="Bağlı değil", foreground="#a00")
        self.sekmeler.select(0)
        self.yaz(f"Excel okundu: {len(siteler)} site." + (" (şifreli dosya)" if self.excel_sifresi else ""))
        for u in uyarilar:
            self.yaz("⚠ " + u)

    # ======================================================= bağlanma
    def _site_satiri(self, sd):
        if sd not in self.durumlar:
            return
        i = str(self.durumlar.index(sd))
        if not self.site_tablo.exists(i):
            return
        aciklama = sd.hata
        if sd.durum == "bagli":
            aciklama = "Şifreli bağlantı (FTPS)" if sd.tur == "FTPS" else "⚠ Şifresiz bağlantı (FTP)"
        etiket = {"bagli": "iyi" if sd.tur == "FTPS" else "sari", "hata": "kotu"}.get(sd.durum, "")
        self.site_tablo.item(i, values=(sd.ad, f"{sd.site.sunucu}:{sd.site.port}", DURUM_METNI[sd.durum], aciklama),
                             tags=(etiket,))

    def tumune_baglan(self):
        if not self.durumlar:
            messagebox.showinfo("Excel", "Önce Excel dosyasını seçin.")
            return
        self.sekmeler.select(0)
        for sd in self.durumlar:
            sd.durum, sd.hata = "baglaniyor", ""
            self._site_satiri(sd)

        def is_():
            coklu.tumune_baglan(self.durumlar, bitti=lambda sd: self.ui(lambda: self._site_satiri(sd)))

        def bitti(_):
            self._genel_durumu_guncelle()
            self._agaci_kur()
            b = len(self._bagli())
            self.yaz(f"🔌 {len(self.durumlar)} siteden {b} tanesine bağlanıldı.")
            for sd in self.durumlar:
                if sd.durum == "hata":
                    self.yaz(f"   ❌ {sd.ad}: {sd.hata}")
        self.arka(is_, bitti, f"{len(self.durumlar)} siteye bağlanılıyor…")

    # ======================================================= 2. klasör ağacı
    def _agaci_kur(self):
        self.agac.delete(*self.agac.get_children())
        self.ogeler.clear()
        for sd in self._bagli():
            kok = self.agac.insert("", "end", text=f"🌐 {sd.ad}   ({sd.site.baslangic})")
            self.ogeler[kok] = (sd, Oge(sd.site.baslangic, sd.site.baslangic, True))
            self.agac.insert(kok, "end", iid=f"{kok}{BOS}", text="…")

    def _doldur(self, ebeveyn, sd, ogeler):
        for c in self.agac.get_children(ebeveyn):
            self.agac.delete(c)
            self.ogeler.pop(c, None)
        for o in ogeler:
            k = self.agac.insert(ebeveyn, "end", text=("📁 " if o.klasor else "📄 ") + o.ad,
                                 values=("" if o.klasor else boyut_metni(o.boyut), o.tarih))
            self.ogeler[k] = (sd, o)
            if o.klasor:
                self.agac.insert(k, "end", iid=f"{k}{BOS}", text="…")

    def _klasor_acildi(self, _):
        k = self.agac.focus()
        cocuklar = self.agac.get_children(k)
        if len(cocuklar) == 1 and cocuklar[0].endswith(BOS):
            self._klasoru_yenile(k)

    def _klasoru_yenile(self, k):
        if k not in self.ogeler:
            return
        sd, oge = self.ogeler[k]
        if sd.durum != "bagli":
            return

        def is_():
            with sd.kilit:
                return sd.bag.listele(oge.yol)

        def bitti(ogeler):
            if self.agac.exists(k):
                self._doldur(k, sd, ogeler)
                self.agac.item(k, open=True)
        self.arka(is_, bitti, "Klasör okunuyor…")

    def _hedef(self):
        """Tek site işlemlerinin hedef klasörü (ağaç kimliği)."""
        sec = self.agac.selection()
        if not sec:
            messagebox.showinfo("Klasör", "Önce ağaçtan bir klasör seçin.")
            return None
        k = sec[0]
        if k not in self.ogeler or not self.ogeler[k][1].klasor:
            k = self.agac.parent(k)
        return k if k in self.ogeler else None

    def _hedefi_goster(self):
        sec = self.agac.selection()
        if sec:
            k = sec[0] if sec[0] in self.ogeler and self.ogeler[sec[0]][1].klasor else self.agac.parent(sec[0])
            if k in self.ogeler:
                sd, o = self.ogeler[k]
                self.hedef_etiket.configure(text=f"Seçili klasör: {sd.ad} → {o.yol}")

    def yenile(self):
        k = self._hedef()
        if k:
            self._klasoru_yenile(k)

    def yeni_klasor(self):
        k = self._hedef()
        if not k:
            return
        sd, ust = self.ogeler[k]
        ad = simpledialog.askstring("Yeni alt klasör", f"{sd.ad} → '{ust.yol}' içine açılacak klasörün adı:", parent=self)
        if not ad:
            return
        ad = ad.strip().replace("/", "-").replace("\\", "-")

        def is_():
            with sd.kilit:
                yol = sd.bag.klasor_ac(ust.yol, ad)
            gunluk.yaz(sd.ad, "klasor_ac", yol, True)
            return yol

        def bitti(yol):
            self.yaz(f"📁 {sd.ad}: klasör açıldı → {yol}")
            self._klasoru_yenile(k)
        self.arka(is_, bitti, "Klasör açılıyor…")

    def _tek_yukle(self, yollar, klasor_mu):
        k = self._hedef()
        if not k:
            return
        if self.mesgul:
            messagebox.showinfo("Bekleyin", "Önceki işlem sürüyor.")
            return
        sd, hedef = self.ogeler[k]
        toplam = max(coklu.toplam_boyut(yollar), 1)
        gonderilen = [0]

        def ilerle(n):
            gonderilen[0] += n
            self.kuyruk.put(("ilerleme", None, 100 * gonderilen[0] / toplam))

        with sd.kilit:
            mevcut = {o.ad for o in sd.bag.listele(hedef.yol)}
        cakisan = [os.path.basename(os.path.normpath(y)) for y in yollar
                   if os.path.basename(os.path.normpath(y)) in mevcut]
        if cakisan and not messagebox.askyesno(
                "Aynı isim var", "Hedefte aynı isimde öğe var:\n" + "\n".join(cakisan)
                + "\n\nÜzerine yazılsın mı? (Klasörlerde içine eklenir, aynı isimli dosyaların üstüne yazılır.)"):
            return

        def is_():
            sonuc = []
            with sd.kilit:
                for y in yollar:
                    ad = os.path.basename(os.path.normpath(y))
                    ustune = ad in mevcut
                    if klasor_mu:
                        uz = sd.bag.klasor_yukle(y, hedef.yol, ilerle, birlestir=ustune)
                    else:
                        uz = sd.bag.dosya_yukle(y, hedef.yol, ilerle)
                    gunluk.yaz(sd.ad, "yukle_ustune" if ustune else "yukle", uz, klasor_mu)
                    sonuc.append(uz)
            return sonuc

        def bitti(sonuc):
            self.ilerleme["value"] = 0
            for s in sonuc:
                self.yaz(f"⬆ {sd.ad}: yüklendi → {s}")
            self._klasoru_yenile(k)
        self.ilerleme["value"] = 0
        self.arka(is_, bitti, "Yükleniyor…")

    def dosya_yukle(self):
        if self._hedef():
            yollar = filedialog.askopenfilenames(title="Yüklenecek dosyaları seçin")
            if yollar:
                self._tek_yukle(list(yollar), False)

    def klasor_yukle(self):
        if self._hedef():
            yol = filedialog.askdirectory(title="Yüklenecek klasörü seçin (içindekilerle birlikte)")
            if yol:
                self._tek_yukle([yol], True)

    # ---------- silme ----------
    def _toplu_onay(self, satirlar, baslik="⚠ Birden fazla dosya veya klasör silme işlemine onay verin"):
        """satirlar: ekranda listelenecek metinler. Döner: True / False."""
        p = tk.Toplevel(self)
        p.title("Silme onayı")
        p.transient(self)
        p.grab_set()
        ttk.Label(p, text=baslik, font=("Segoe UI", 10, "bold"), foreground="#a00", padding=10).pack(anchor="w")
        ttk.Label(p, padding=(10, 0), text=f"{len(satirlar)} öğe silinecek. Klasörler içindekilerle birlikte silinir.").pack(anchor="w")
        liste = tk.Listbox(p, height=min(14, len(satirlar)), width=100)
        for s in satirlar:
            liste.insert("end", s)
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
        """ogeler: [(site_adi, Oge)]. Ayara göre onay alır, onaylananları döndürür."""
        mod = self.silme_modu.get()
        if mod == "sorma":
            return ogeler
        if mod == "her":
            return [(s, o) for s, o in ogeler if messagebox.askyesno(
                "Silme onayı", f"Silinsin mi?\n\n{s} → {o.yol}"
                + ("\n\n(Klasör içindekilerle birlikte silinir.)" if o.klasor else ""))]
        if len(ogeler) == 1 and not ogeler[0][1].klasor:
            s, o = ogeler[0]
            return ogeler if messagebox.askyesno("Silme onayı", f"Bu dosya silinsin mi?\n\n{s} → {o.yol}") else []
        satirlar = [f"{'📁' if o.klasor else '📄'} {s} → {o.yol}" for s, o in ogeler]
        return ogeler if self._toplu_onay(satirlar) else []

    def sil(self):
        sec = [k for k in self.agac.selection() if k in self.ogeler and self.agac.parent(k)]
        if not sec:
            messagebox.showinfo("Sil", "Silmek için ağaçtan dosya/klasör seçin (sitenin ana klasörü silinemez).")
            return
        secilen = [self.ogeler[k] for k in sec]
        secilen = [(sd, o) for sd, o in secilen
                   if not any(sd2 is sd and u.klasor and u is not o and o.yol.startswith(u.yol.rstrip("/") + "/")
                              for sd2, u in secilen)]
        onayli = self._onayla([(sd.ad, o) for sd, o in secilen])
        if not onayli:
            return
        adlar = {(s, o.yol) for s, o in onayli}
        silinecek = [(sd, o) for sd, o in secilen if (sd.ad, o.yol) in adlar]
        ebeveyn = self.agac.parent(sec[0])

        def is_():
            sonuc = []
            for sd, o in silinecek:
                try:
                    with sd.kilit:
                        sd.bag.sil(o)
                    gunluk.yaz(sd.ad, "sil", o.yol, o.klasor)
                    sonuc.append(f"🗑 {sd.ad}: silindi → {o.yol}")
                except BaglantiHatasi as e:
                    sonuc.append(f"❌ {sd.ad}: {e}")
            return sonuc

        def bitti(sonuc):
            for s in sonuc:
                self.yaz(s)
            if self.agac.exists(ebeveyn):
                self._klasoru_yenile(ebeveyn)
        self.arka(is_, bitti, "Siliniyor…")

    def geri_al(self):
        kayitlar = gunluk.geri_alinabilirler()
        if not kayitlar:
            messagebox.showinfo("Geri al", "Programın yaptığı ve hâlâ duran bir değişiklik yok.")
            return
        p = tk.Toplevel(self)
        p.title("Geri al — programın sitelerde yaptıkları")
        p.transient(self)
        p.grab_set()
        ttk.Label(p, padding=10, text="Silinerek geri alınacakları seçin (Ctrl / Shift ile birden fazla). "
                  "Klasörler içindekilerle birlikte silinir.").pack(anchor="w")
        liste = tk.Listbox(p, selectmode="extended", height=min(18, len(kayitlar)), width=110)
        for k in kayitlar:
            liste.insert("end", f"{k['zaman']}   {k['site']}   {'📁' if k.get('klasor') else '📄'} {k['yol']}")
        liste.pack(fill="both", expand=True, padx=10)

        def sil_secilen():
            secim = [kayitlar[i] for i in liste.curselection()]
            if secim:
                p.destroy()
                self._kayitlari_geri_al(secim)
        d = ttk.Frame(p, padding=10)
        d.pack(fill="x")
        ttk.Button(d, text="Kapat", command=p.destroy).pack(side="right", padx=4)
        ttk.Button(d, text="Seçilenleri sil (geri al)", command=sil_secilen).pack(side="right")

    def _kayitlari_geri_al(self, kayitlar):
        ogeler = [(k["site"], Oge(posixpath.basename(k["yol"]), k["yol"], bool(k.get("klasor")))) for k in kayitlar]
        onayli = self._onayla(ogeler)
        if not onayli:
            return
        anahtar = {(s, o.yol) for s, o in onayli}
        kayitlar = [k for k in kayitlar if (k["site"], k["yol"]) in anahtar]
        self._rapor_baslat(f"Geri alma — {len(kayitlar)} öğe")

        def is_():
            return coklu.toplu_geri_al(self.durumlar, kayitlar, satir=lambda r: self.ui(lambda: self._rapor_satiri(r)))

        def bitti(rapor):
            self._rapor_bitir(rapor, "Geri alma")
            self._agaci_kur()
        self.arka(is_, bitti, "Geri alınıyor…")

    # ======================================================= 3. ara + hedefler
    def tumunde_ara(self):
        isim = self.ara_ad.get().strip()
        if not isim:
            messagebox.showinfo("Ara", "Aranacak klasör adını yazın (ör. sinan).")
            return
        if not self._bagli():
            messagebox.showinfo("Ara", "Önce 'Tüm sitelere bağlan' ile bağlanın.")
            return
        try:
            derinlik = max(1, min(10, int(self.ara_derinlik.get())))
        except ValueError:
            derinlik = 4
        atla = [a for a in self.ara_atla.get().split(",") if a.strip()]
        self.ayar.update(ara_derinlik=derinlik, ara_atla=self.ara_atla.get())
        gunluk.ayar_yaz(self.ayar)
        tam = not self.ara_icinde.get()
        self.yaz(f"🔍 '{isim}' aranıyor: {len(self._bagli())} site, {derinlik} kat derinlik"
                 + ("" if tam else ", adında geçenler de") + "…")

        def bulundu(sd, yol):
            self.ui(lambda: self._hedef_ekle(sd, yol, isaretle=True))

        def site_bitti(sd, n, bakilan, hata):
            m = f"   {sd.ad}: {n} klasör bulundu ({bakilan} klasöre bakıldı)" + (f" — ❌ {hata}" if hata else "")
            self.ui(lambda: self.yaz(m))

        def is_():
            return coklu.tumunde_ara(self._bagli(), isim, derinlik, tam, atla, self.durdur.is_set,
                                     bulundu, site_bitti)

        def bitti(sonuc):
            toplam = sum(len(b) for _, b in sonuc)
            bulamayan = [sd.ad for sd, b in sonuc if not b]
            self.yaz(f"🔍 Arama bitti: {toplam} klasör bulundu." + (" (Durduruldu)" if self.durdur.is_set() else ""))
            if bulamayan:
                self.yaz("   Bulunamayan siteler: " + ", ".join(bulamayan)
                         + " — derinliği artırmayı ya da 'adında geçenler de'yi deneyin.")
        self.arka(is_, bitti, f"'{isim}' aranıyor…", durdurulabilir=True)

    def _hedef_ekle(self, sd, yol, isaretle=True):
        kimlik = f"{self.durumlar.index(sd)}|{yol}"
        if kimlik in self.hedefler:
            return
        self.hedefler[kimlik] = (sd, yol)
        self.hedef_tablo.insert("", "end", iid=kimlik, values=("☑" if isaretle else "☐", sd.ad, yol))
        if isaretle:
            self.isaretli.add(kimlik)
        self._sayaci_guncelle()

    def _hedef_tikla(self, olay):
        kimlik = self.hedef_tablo.identify_row(olay.y)
        if not kimlik:
            return
        if kimlik in self.isaretli:
            self.isaretli.discard(kimlik)
        else:
            self.isaretli.add(kimlik)
        sd, yol = self.hedefler[kimlik]
        self.hedef_tablo.item(kimlik, values=("☑" if kimlik in self.isaretli else "☐", sd.ad, yol))
        self._sayaci_guncelle()

    def _hepsini_isaretle(self, deger):
        for kimlik, (sd, yol) in self.hedefler.items():
            (self.isaretli.add if deger else self.isaretli.discard)(kimlik)
            self.hedef_tablo.item(kimlik, values=("☑" if deger else "☐", sd.ad, yol))
        self._sayaci_guncelle()

    def _hedefleri_temizle(self):
        self.hedef_tablo.delete(*self.hedef_tablo.get_children())
        self.hedefler.clear()
        self.isaretli.clear()
        self._sayaci_guncelle()

    def _sayaci_guncelle(self):
        site = len({self.hedefler[k][0].ad for k in self.isaretli})
        self.hedef_sayac.configure(text=f"{len(self.isaretli)} hedef işaretli ({site} site) / {len(self.hedefler)} listede")

    def hedeflere_ekle(self):
        eklenen = 0
        for k in self.agac.selection():
            if k in self.ogeler and self.ogeler[k][1].klasor:
                sd, o = self.ogeler[k]
                self._hedef_ekle(sd, o.yol)
                eklenen += 1
        if not eklenen:
            messagebox.showinfo("Hedef", "Ağaçtan bir ya da birkaç klasör seçin (Ctrl ile çoklu seçim).")
            return
        self.yaz(f"➕ {eklenen} klasör toplu yükleme hedeflerine eklendi.")
        self.sekmeler.select(2)

    def _yerel_dosya_ekle(self):
        for y in filedialog.askopenfilenames(title="Yüklenecek dosyaları seçin"):
            if y not in self.yereller:
                self.yereller.append(y)
                self.yerel_liste.insert("end", "📄 " + y)

    def _yerel_klasor_ekle(self):
        y = filedialog.askdirectory(title="Yüklenecek klasörü seçin (içindekilerle birlikte)")
        if y and y not in self.yereller:
            self.yereller.append(y)
            self.yerel_liste.insert("end", "📁 " + y)

    def _yerel_cikar(self):
        for i in reversed(self.yerel_liste.curselection()):
            self.yerel_liste.delete(i)
            del self.yereller[i]

    # ======================================================= toplu yükleme
    def _cakisma_sor(self, cakismalar):
        """Döner: 'ustune' / 'atla' / None (vazgeç)"""
        p = tk.Toplevel(self)
        p.title("Aynı isimli öğeler var")
        p.transient(self)
        p.grab_set()
        adet = sum(len(v) for v in cakismalar.values())
        ttk.Label(p, padding=10, font=("Segoe UI", 10, "bold"),
                  text=f"{len(cakismalar)} hedef klasörde, yükleyeceğiniz {adet} öğeyle aynı isimde öğe var:").pack(anchor="w")
        liste = tk.Listbox(p, height=min(12, adet), width=100)
        for (site, klasor), adlar in cakismalar.items():
            for a in sorted(adlar):
                liste.insert("end", f"{site} → {klasor}/{a}")
        liste.pack(fill="both", expand=True, padx=10)
        ttk.Label(p, padding=10, foreground="#a00", text="Üstüne yazılanlar 'Geri al' ile geri alınamaz "
                  "(eski hali silinmiş olur).").pack(anchor="w")
        cevap = {"m": None}

        def sec(m):
            cevap["m"] = m
            p.destroy()
        d = ttk.Frame(p, padding=10)
        d.pack(fill="x")
        ttk.Button(d, text="Vazgeç", command=lambda: sec(None)).pack(side="right", padx=4)
        ttk.Button(d, text="Bunları atla, diğerlerini yükle", command=lambda: sec("atla")).pack(side="right", padx=4)
        ttk.Button(d, text="Üstüne yaz", command=lambda: sec("ustune")).pack(side="right")
        p.wait_window()
        return cevap["m"]

    def toplu_yukle(self):
        hedefler = [self.hedefler[k] for k in self.hedefler if k in self.isaretli]
        hedefler = [(sd, y) for sd, y in hedefler if sd.durum == "bagli"]
        yereller = [y for y in self.yereller if os.path.exists(y)]
        if not hedefler:
            messagebox.showinfo("Toplu yükleme", "② listesinde en az bir hedef klasörü işaretleyin.")
            return
        if not yereller:
            messagebox.showinfo("Toplu yükleme", "③ listesine yüklenecek dosya ya da klasör ekleyin.")
            return
        site_sayisi = len({sd.ad for sd, _ in hedefler})
        boyut = coklu.toplam_boyut(yereller)
        if not messagebox.askyesno(
                "Toplu yükleme", f"{len(yereller)} öğe ({boyut_metni(boyut)}) → {len(hedefler)} klasöre "
                f"({site_sayisi} site) yüklenecek.\n\nToplam gönderilecek: {boyut_metni(boyut * len(hedefler))}\n\nBaşlansın mı?"):
            return

        def kontrol_bitti(cakismalar):
            mod = "ustune"
            if cakismalar:
                mod = self._cakisma_sor(cakismalar)
                if not mod:
                    self.yaz("Toplu yükleme iptal edildi.")
                    return
            self._yuklemeyi_baslat(hedefler, yereller, cakismalar, mod, boyut)
        self.arka(lambda: coklu.cakismalari_bul(hedefler, yereller), kontrol_bitti, "Hedefler kontrol ediliyor…")

    def _yuklemeyi_baslat(self, hedefler, yereller, cakismalar, mod, boyut):
        parti = gunluk.yeni_parti()
        toplam = max(boyut * len(hedefler), 1)
        gonderilen = [0]
        kilit = threading.Lock()

        def ilerle(n):
            with kilit:
                gonderilen[0] += n
                deger = 100 * gonderilen[0] / toplam
            self.kuyruk.put(("ilerleme", None, deger))

        self._rapor_baslat(f"Toplu yükleme — {len(yereller)} öğe × {len(hedefler)} klasör")
        self.ilerleme["value"] = 0

        def is_():
            return coklu.toplu_yukle(hedefler, yereller, cakismalar, mod, parti, ilerle,
                                     satir=lambda r: self.ui(lambda: self._rapor_satiri(r)),
                                     durdur=self.durdur.is_set)

        def bitti(rapor):
            self.ilerleme["value"] = 100
            self._rapor_bitir(rapor, "Toplu yükleme")
        self.arka(is_, bitti, "Toplu yükleme sürüyor…", durdurulabilir=True)

    # ======================================================= 4. rapor
    def _rapor_baslat(self, baslik):
        self.rapor_tablo.delete(*self.rapor_tablo.get_children())
        self.rapor = []
        self.rapor_basligi = baslik
        self.rapor_ozet.configure(text=baslik + " — sürüyor…")
        self.sekmeler.select(3)

    def _rapor_satiri(self, r):
        self.rapor.append(r)
        etiket = "iyi" if r.basarili else ("sari" if r.sonuc == "Atlandı" else "kotu")
        isaret = "✅" if r.basarili else ("⏭" if r.sonuc == "Atlandı" else "❌")
        self.rapor_tablo.insert("", "end", values=(r.site, r.klasor, r.oge, f"{isaret} {r.sonuc}", r.aciklama, r.sure),
                                tags=(etiket,))

    def _rapor_bitir(self, rapor, ad):
        basarili = sum(r.basarili for r in rapor)
        atlanan = sum(r.sonuc == "Atlandı" for r in rapor)
        hata = len(rapor) - basarili - atlanan
        ozet = f"{self.rapor_basligi}: {basarili} başarılı, {atlanan} atlandı, {hata} hata"
        self.rapor_ozet.configure(text=ozet, foreground="#0a6b0a" if not hata else "#b00000")
        self.yaz(("✅ " if not hata else "⚠ ") + ozet)
        if hata:
            messagebox.showwarning(ad, ozet + "\n\nAyrıntılar Rapor sekmesinde.")

    def rapor_kaydet(self):
        if not self.rapor:
            messagebox.showinfo("Rapor", "Kaydedilecek rapor yok.")
            return
        yol = filedialog.asksaveasfilename(title="Raporu kaydet", defaultextension=".xlsx",
                                           initialfile=f"rapor_{gunluk.yeni_parti()[1:16]}.xlsx",
                                           filetypes=[("Excel", "*.xlsx")])
        if yol:
            coklu.rapor_kaydet(self.rapor, yol, self.rapor_basligi)
            self.yaz(f"💾 Rapor kaydedildi: {yol}")

    def son_partiyi_geri_al(self):
        parti = gunluk.son_parti()
        kayitlar = gunluk.geri_alinabilirler(parti=parti) if parti else []
        if not kayitlar:
            messagebox.showinfo("Geri al", "Geri alınabilecek bir toplu yükleme yok.\n"
                                "(Üstüne yazılan öğeler geri alınamaz.)")
            return
        self._kayitlari_geri_al(kayitlar)

    def _kapat(self):
        self.durdur.set()
        coklu.hepsini_kapat(self.durumlar)
        self.destroy()


if __name__ == "__main__":
    Uygulama().mainloop()
