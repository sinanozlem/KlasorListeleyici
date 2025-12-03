import os
import csv
import tkinter as tk
from tkinter import filedialog, messagebox
from datetime import datetime

def get_desktop_path():
    return os.path.join(os.path.expanduser("~"), "Desktop")

def list_items(target_folder, mode, include_details, filter_exts=None):
    """
    mode: 'files', 'dirs', 'all'
    filter_exts:
      - None ise: tüm dosya ve klasörler
      - set([...]) ise: sadece bu uzantıdaki dosyalar VE bu dosyaların bulunduğu klasörler
    Dönen:
      [{'type': 'DOSYA/ KLASÖR', 'path': '...', 'size': int/'' , 'mtime': '...'}]
    """
    all_dirs = {}   # path -> {'mtime': ...}
    all_files = []  # {'path', 'size', 'mtime', 'ext'}

    for root, dirs, files in os.walk(target_folder):
        # Klasör (root) kaydı
        if root not in all_dirs:
            if include_details:
                try:
                    stat = os.stat(root)
                    mtime = datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
                except Exception:
                    mtime = ""
            else:
                mtime = ""
            all_dirs[root] = {"mtime": mtime}

        # Dosyalar
        for f in files:
            full_path = os.path.join(root, f)
            if include_details:
                try:
                    stat = os.stat(full_path)
                    size = stat.st_size
                    mtime = datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
                except Exception:
                    size = ""
                    mtime = ""
            else:
                size = ""
                mtime = ""
            _, ext = os.path.splitext(f)
            all_files.append({
                "path": full_path,
                "size": size,
                "mtime": mtime,
                "ext": ext.lower()
            })

    # Uzantı filtresi yoksa: tüm dosyalar + tüm klasörler
    if not filter_exts:
        matching_files = all_files
        included_dirs = all_dirs
    else:
        # Sadece uygun uzantılı dosyalar
        matching_files = [f for f in all_files if f["ext"] in filter_exts]

        # Bu dosyaların bulunduğu klasörler ve üst klasörler
        included_dirs = {}
        for f in matching_files:
            parent = os.path.dirname(f["path"])
            while True:
                if not parent.startswith(target_folder):
                    break
                if parent in all_dirs:
                    included_dirs[parent] = all_dirs[parent]
                if parent == target_folder:
                    break
                parent = os.path.dirname(parent)

    items = []

    # Klasörler
    if mode in ("dirs", "all"):
        for dirpath in sorted(included_dirs.keys()):
            meta = included_dirs[dirpath]
            items.append({
                "type": "KLASÖR",
                "path": dirpath,
                "size": "",
                "mtime": meta["mtime"] if include_details else "",
            })

    # Dosyalar
    if mode in ("files", "all"):
        for f in sorted(matching_files, key=lambda x: x["path"]):
            items.append({
                "type": "DOSYA",
                "path": f["path"],
                "size": f["size"] if include_details else "",
                "mtime": f["mtime"] if include_details else "",
            })

    return items

def export_to_txt(items, include_details, output_path):
    with open(output_path, "w", encoding="utf-8") as f:
        if include_details:
            f.write("TÜR;YOL;BOYUT (byte);SON DEĞİŞİKLİK\n")
            for it in items:
                f.write(f"{it['type']};{it['path']};{it['size']};{it['mtime']}\n")
        else:
            f.write("TÜR;YOL\n")
            for it in items:
                f.write(f"{it['type']};{it['path']}\n")

def export_to_csv(items, include_details, output_path):
    # Excel uyumu için utf-8-sig + ; ayracı
    with open(output_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, delimiter=';')
        if include_details:
            writer.writerow(["TÜR", "YOL", "BOYUT (byte)", "SON DEĞİŞİKLİK"])
            for it in items:
                writer.writerow([it["type"], it["path"], it["size"], it["mtime"]])
        else:
            writer.writerow(["TÜR", "YOL"])
            for it in items:
                writer.writerow([it["type"], it["path"]])

def build_tree_lines(items, include_details, root_folder):
    """
    PDF için ağaç yapısında satırlar üretir.
    Her satır: {'tree': '    [D] klasör', 'size': '1234', 'mtime': '...', 'type': 'DOSYA/ KLASÖR'}
    """
    sorted_items = sorted(items, key=lambda x: x["path"])
    lines = []

    for it in sorted_items:
        rel = os.path.relpath(it["path"], root_folder)
        parts = rel.split(os.sep)
        depth = len(parts) - 1
        name = parts[-1]

        indent = "    " * depth
        type_tag = "[D]" if it["type"] == "KLASÖR" else "[F]"

        tree_text = f"{indent}{type_tag} {name}"

        size_str = ""
        mtime_str = ""
        if include_details:
            if it["type"] == "DOSYA" and it["size"] not in ("", None):
                size_str = str(it["size"])
            if it["mtime"]:
                mtime_str = it["mtime"]

        lines.append({
            "tree": tree_text,
            "size": size_str,
            "mtime": mtime_str,
            "type": it["type"],
        })

    return lines

def export_to_pdf(items, include_details, output_path, root_folder):
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas
        from reportlab.lib import colors
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
    except ImportError:
        raise ImportError(
            "PDF çıktısı için 'reportlab' kütüphanesi gerekli.\n"
            "Kurmak için:\n\npip install reportlab"
        )

    # Türkçe karakter desteği için Arial
    font_name = "TurkishFont"
    try:
        font_path = r"C:\Windows\Fonts\arial.ttf"
        if os.path.exists(font_path):
            pdfmetrics.registerFont(TTFont(font_name, font_path))
        else:
            font_name = "Helvetica"
    except Exception:
        font_name = "Helvetica"

    c = canvas.Canvas(output_path, pagesize=A4)
    width, height = A4

    x_margin = 40
    y = height - 60
    row_height = 14

    # Sütun düzeni:
    # Sol: ağaç (tree)
    # Sağ: boyut ve son değişiklik (iki ayrı sütun, sağa yaslı)
    tree_col_width = 260
    size_col_right = x_margin + tree_col_width + 80   # boyut sütunu sağ sınırı
    mtime_col_right = size_col_right + 140            # tarih sütunu sağ sınırı

    # Başlık
    c.setFont(font_name, 11)
    c.drawString(x_margin, height - 30, "Klasör Ağacı Görünümü")
    c.setFont(font_name, 8)
    c.drawString(x_margin, height - 44, f"Kök klasör: {root_folder}")

    # Sütun başlıkları
    y = height - 70
    c.setFont(font_name, 8)
    c.drawString(x_margin, y, "Klasör / Dosya Yapısı")
    c.drawRightString(size_col_right, y, "Boyut (byte)")
    c.drawRightString(mtime_col_right, y, "Son değiştirilme")
    y -= row_height

    tree_lines = build_tree_lines(items, include_details, root_folder)

    for line in tree_lines:
        if y < 40:
            # Yeni sayfa
            c.showPage()
            c.setFont(font_name, 11)
            c.drawString(x_margin, height - 30, "Klasör Ağacı Görünümü")
            c.setFont(font_name, 8)
            c.drawString(x_margin, height - 44, f"Kök klasör: {root_folder}")

            y = height - 70
            c.setFont(font_name, 8)
            c.drawString(x_margin, y, "Klasör / Dosya Yapısı")
            c.drawRightString(size_col_right, y, "Boyut (byte)")
            c.drawRightString(mtime_col_right, y, "Son değiştirilme")
            y -= row_height

        # Satır arka plan rengi (pastel)
        if line["type"] == "KLASÖR":
            bg_color = colors.Color(0.85, 0.90, 1.0)  # pastel mavi
        else:
            bg_color = colors.Color(0.90, 1.0, 0.90)  # pastel yeşil

        c.setFillColor(bg_color)
        c.rect(
            x_margin - 5,
            y - (row_height - 2),
            width - (x_margin * 2 - 10),
            row_height,
            fill=1,
            stroke=0
        )

        c.setFillColorRGB(0, 0, 0)
        text_y = y - row_height + 10

        c.setFont(font_name, 8)
        # Sol sütun: ağaç yapısı
        c.drawString(x_margin, text_y, line["tree"][:200])
        # Sağdaki iki sütun: sağa yaslı
        if line["size"]:
            c.drawRightString(size_col_right, text_y, line["size"][:30])
        if line["mtime"]:
            c.drawRightString(mtime_col_right, text_y, line["mtime"][:40])

        y -= row_height

    c.save()

def browse_target_folder():
    folder = filedialog.askdirectory(title="Listeleme yapılacak klasörü seçin")
    if folder:
        entry_target.delete(0, tk.END)
        entry_target.insert(0, folder)

def browse_output_folder():
    folder = filedialog.askdirectory(title="Çıktı klasörünü seçin")
    if folder:
        entry_output.delete(0, tk.END)
        entry_output.insert(0, folder)

def get_output_path_with_conflict_dialog(base_folder, base_name, ext):
    """
    Var olan dosyanın üzerine yazmadan önce kullanıcıya sorar.
    ext: 'txt', 'csv', 'pdf'
    """
    initial_path = os.path.join(base_folder, f"{base_name}.{ext}")
    if not os.path.exists(initial_path):
        return initial_path

    dialog = tk.Toplevel(root)
    dialog.title("Dosya zaten var")
    dialog.transient(root)
    dialog.grab_set()

    msg = (
        f"Bu isimde bir dosya zaten var:\n\n"
        f"{initial_path}\n\n"
        f"Ne yapmak istersiniz?"
    )
    label = tk.Label(dialog, text=msg, justify="left", padx=15, pady=10)
    label.pack(fill="both", expand=True)

    entry_frame = tk.Frame(dialog, padx=10, pady=5)
    entry_frame.pack(fill="x")
    tk.Label(entry_frame, text="Yeni dosya adı:").pack(anchor="w")
    name_var = tk.StringVar(value=base_name)
    entry_name = tk.Entry(entry_frame, textvariable=name_var)
    entry_name.pack(fill="x")

    result = {"path": None}

    def overwrite():
        result["path"] = initial_path
        dialog.destroy()

    def save_new():
        new_name = name_var.get().strip()
        if not new_name:
            messagebox.showerror("Hata", "Dosya adı boş olamaz.", parent=dialog)
            return
        new_path = os.path.join(base_folder, f"{new_name}.{ext}")
        if os.path.exists(new_path):
            messagebox.showerror("Hata", f"Bu isimde bir dosya zaten var:\n{new_path}", parent=dialog)
            return
        result["path"] = new_path
        dialog.destroy()

    def cancel():
        dialog.destroy()

    button_frame = tk.Frame(dialog, pady=10)
    button_frame.pack()

    btn_overwrite = tk.Button(button_frame, text="Üzerine yaz", command=overwrite)
    btn_overwrite.pack(side="left", padx=5)

    btn_save_new = tk.Button(button_frame, text="Yeni adla kaydet", command=save_new)
    btn_save_new.pack(side="left", padx=5)

    btn_cancel = tk.Button(button_frame, text="Vazgeç", command=cancel)
    btn_cancel.pack(side="left", padx=5)

    dialog.update_idletasks()
    w = dialog.winfo_width()
    h = dialog.winfo_height()
    x = root.winfo_x() + (root.winfo_width() // 2) - (w // 2)
    y = root.winfo_y() + (root.winfo_height() // 2) - (h // 2)
    dialog.geometry(f"+{x}+{y}")

    root.wait_window(dialog)
    return result["path"]

def show_result_dialog(output_path, count):
    dialog = tk.Toplevel(root)
    dialog.title("İşlem tamamlandı")
    dialog.transient(root)
    dialog.grab_set()

    msg = (
        f"İşlem tamamlandı!\n\n"
        f"Toplam {count} öğe listelendi.\n\n"
        f"Kayıt dosyası:\n{output_path}"
    )

    label = tk.Label(dialog, text=msg, justify="left", padx=15, pady=10)
    label.pack(fill="both", expand=True)

    button_frame = tk.Frame(dialog, pady=10)
    button_frame.pack()

    def open_file():
        try:
            os.startfile(output_path)
        except Exception as e:
            messagebox.showerror("Hata", f"Dosya açılamadı:\n{e}")

    btn_open = tk.Button(button_frame, text="Dosyayı aç", command=open_file)
    btn_open.pack(side="left", padx=5)

    btn_close = tk.Button(button_frame, text="Kapat", command=dialog.destroy)
    btn_close.pack(side="left", padx=5)

    dialog.update_idletasks()
    w = dialog.winfo_width()
    h = dialog.winfo_height()
    x = root.winfo_x() + (root.winfo_width() // 2) - (w // 2)
    y = root.winfo_y() + (root.winfo_height() // 2) - (h // 2)
    dialog.geometry(f"+{x}+{y}")

def run_listing():
    target_folder = entry_target.get().strip()
    output_folder = entry_output.get().strip()

    if not target_folder:
        messagebox.showerror("Hata", "Lütfen listeleme yapılacak klasörü seçin.")
        return

    if not os.path.exists(target_folder):
        messagebox.showerror("Hata", "Listeleme yapılacak klasör bulunamadı.")
        return

    if not output_folder:
        output_folder = get_desktop_path()

    if not os.path.exists(output_folder):
        messagebox.showerror("Hata", "Çıktı klasörü bulunamadı.")
        return

    # Listeleme modu
    mode_value = mode_var.get()
    if mode_value == 1:
        mode = "files"
    elif mode_value == 2:
        mode = "dirs"
    else:
        mode = "all"

    include_details = bool(details_var.get())

    # Çıktı formatı
    format_value = format_var.get()
    if format_value == 1:
        ext = "txt"
    elif format_value == 2:
        ext = "csv"
    else:
        ext = "pdf"

    # Uzantı filtresi
    raw_filter = entry_filter.get().strip()
    filter_exts = None
    if raw_filter:
        parts = [p.strip() for p in raw_filter.split(",") if p.strip()]
        if parts:
            filter_exts = set()
            for p in parts:
                if not p.startswith("."):
                    p = "." + p
                filter_exts.add(p.lower())

    # Çıktı yolu (çakışma kontrolü ile)
    base_name = "liste"
    output_path = get_output_path_with_conflict_dialog(output_folder, base_name, ext)
    if output_path is None:
        status_label.config(text="İşlem iptal edildi.")
        return

    btn_run.config(state="disabled")
    status_label.config(text="Listeleme yapılıyor, lütfen bekleyin...")

    try:
        items = list_items(target_folder, mode, include_details, filter_exts=filter_exts)

        if ext == "txt":
            export_to_txt(items, include_details, output_path)
        elif ext == "csv":
            export_to_csv(items, include_details, output_path)
        elif ext == "pdf":
            export_to_pdf(items, include_details, output_path, target_folder)

        status_label.config(text="İşlem tamamlandı.")
        show_result_dialog(output_path, len(items))
    except ImportError as ie:
        messagebox.showerror("Hata", str(ie))
        status_label.config(text="PDF için kütüphane gerekli.")
    except Exception as e:
        messagebox.showerror("Hata", f"Bir hata oluştu:\n{e}")
        status_label.config(text="Hata oluştu.")
    finally:
        btn_run.config(state="normal")

# --- ARAYÜZ ---

root = tk.Tk()
root.title("Klasör Listeleyici")

root.geometry("700x420")
root.resizable(False, False)

# Listeleme yapılacak klasör
frame_target = tk.Frame(root, padx=10, pady=5)
frame_target.pack(fill="x")

label_target = tk.Label(frame_target, text="Listeleme yapılacak klasör:")
label_target.pack(anchor="w")

target_container = tk.Frame(frame_target)
target_container.pack(fill="x")

entry_target = tk.Entry(target_container)
entry_target.pack(side="left", fill="x", expand=True)

btn_browse_target = tk.Button(target_container, text="Gözat...", command=browse_target_folder)
btn_browse_target.pack(side="left", padx=5)

# Çıktı klasörü
frame_output = tk.Frame(root, padx=10, pady=5)
frame_output.pack(fill="x")

label_output = tk.Label(frame_output, text="Çıktı dosyasının kaydedileceği klasör (varsayılan: Masaüstü):")
label_output.pack(anchor="w")

output_container = tk.Frame(frame_output)
output_container.pack(fill="x")

entry_output = tk.Entry(output_container)
entry_output.pack(side="left", fill="x", expand=True)

entry_output.insert(0, get_desktop_path())

btn_browse_output = tk.Button(output_container, text="Gözat...", command=browse_output_folder)
btn_browse_output.pack(side="left", padx=5)

# Listeleme modu
frame_mode = tk.Frame(root, padx=10, pady=5)
frame_mode.pack(fill="x")

label_mode = tk.Label(frame_mode, text="Listeleme türü:")
label_mode.pack(anchor="w")

mode_var = tk.IntVar(value=3)  # 1: dosya, 2: klasör, 3: hepsi

radio_files = tk.Radiobutton(frame_mode, text="Sadece dosyalar", variable=mode_var, value=1)
radio_dirs = tk.Radiobutton(frame_mode, text="Sadece klasörler", variable=mode_var, value=2)
radio_all = tk.Radiobutton(frame_mode, text="Dosya + klasör birlikte", variable=mode_var, value=3)

radio_files.pack(side="left")
radio_dirs.pack(side="left", padx=10)
radio_all.pack(side="left")

# Özellik ekleme
frame_details = tk.Frame(root, padx=10, pady=5)
frame_details.pack(fill="x")

details_var = tk.IntVar(value=1)
check_details = tk.Checkbutton(
    frame_details,
    text="Dosya ve klasör özelliklerini listeye ekle (boyut, son değişiklik tarihi)",
    variable=details_var
)
check_details.pack(anchor="w")

# Uzantı filtresi
frame_filter = tk.Frame(root, padx=10, pady=5)
frame_filter.pack(fill="x")

label_filter = tk.Label(
    frame_filter,
    text="Dosya uzantı filtresi (isteğe bağlı, örnek: .ts,.tsx,.js veya ts,tsx,js):"
)
label_filter.pack(anchor="w")

entry_filter = tk.Entry(frame_filter)
entry_filter.pack(fill="x")

# Çıktı biçimi
frame_format = tk.Frame(root, padx=10, pady=5)
frame_format.pack(fill="x")

label_format = tk.Label(frame_format, text="Çıktı biçimi:")
label_format.pack(anchor="w")

format_var = tk.IntVar(value=1)  # 1: txt, 2: csv, 3: pdf

radio_txt = tk.Radiobutton(frame_format, text="TXT", variable=format_var, value=1)
radio_csv = tk.Radiobutton(frame_format, text="CSV", variable=format_var, value=2)
radio_pdf = tk.Radiobutton(frame_format, text="PDF", variable=format_var, value=3)

radio_txt.pack(side="left")
radio_csv.pack(side="left", padx=10)
radio_pdf.pack(side="left")

# Çalıştır & durum
frame_bottom = tk.Frame(root, padx=10, pady=10)
frame_bottom.pack(fill="x")

btn_run = tk.Button(frame_bottom, text="Listeyi oluştur", command=run_listing)
btn_run.pack(side="left")

status_label = tk.Label(frame_bottom, text="Hazır.", anchor="w")
status_label.pack(side="left", padx=15)

if __name__ == "__main__":
    root.mainloop()
