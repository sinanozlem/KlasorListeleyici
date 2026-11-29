# Klasör Listeleyici v2.0 — Site Dosya Yöneticisi

Web sitelerine FTP/FTPS ile bağlanıp klasörleri gösteren; dosya/klasör yükleyen, alt klasör açan, onaylı silen ve "geri al" yapabilen Windows programı.

- Site bilgileri bir Excel dosyasından okunur (`sablon/siteler_sablon.xlsx`). Excel'e Excel'in açılış şifresini koymanız önerilir.
- **Şifre içeren Excel dosyalarını bu depoya koymayın** (`.gitignore` engeller).
- Silme onayı: Ayarlar > Silme onayı (toplu tek uyarı / her öğe / sorma). Sitenin ana klasörü silinemez.
- EXE: `v2` dalına her gönderimde GitHub Actions üretir (Actions > son çalışma > Artifacts). Ya da Windows'ta `EXE_YAP.bat`.

v1.0 (yalnızca yerel klasör listeleme): `klasör_listeleyici_gui.py`
