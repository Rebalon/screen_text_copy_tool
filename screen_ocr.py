"""Trich xuat chu tu man hinh bang mss + Pillow + Tesseract.

Cai dat:  pip install -U mss pillow pytesseract
Can cai rieng chuong trinh Tesseract OCR.

Vi du:
  python screen_ocr.py                    # keo chuot chon vung, doc 1 lan
  python screen_ocr.py -o ketqua.txt      # luu them ra file
  python screen_ocr.py --watch 2          # doc lai vung da chon moi 2 giay
"""

import argparse
import ctypes
import os
import shutil
import sys
import time
import tkinter as tk
from pathlib import Path

import mss
import pytesseract
from PIL import Image, ImageOps, ImageTk

# Ban mss moi dung MSS, ban cu dung mss
MSS = getattr(mss, "MSS", None) or mss.mss


def enable_dpi_awareness():
    """Tranh lech toa do khi Windows phong to man hinh 125%, 150%..."""
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except (AttributeError, OSError):
            ctypes.windll.user32.SetProcessDPIAware()


def setup_tesseract(custom_path=None):
    candidates = [
        custom_path,
        shutil.which("tesseract"),
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe"),
    ]
    if custom_path and not os.path.isfile(custom_path):
        sys.exit(f"Khong tim thay file: {custom_path}")
    for path in candidates:
        if path and os.path.isfile(path):
            pytesseract.pytesseract.tesseract_cmd = path
            return
    sys.exit("Khong tim thay Tesseract. Hay cai dat hoac dung --tesseract <duong dan>.")


def check_languages(lang):
    installed = set(pytesseract.get_languages(config=""))
    missing = [code for code in lang.split("+") if code not in installed]
    if missing:
        sys.exit(f"Thieu goi ngon ngu: {', '.join(missing)}. Dang co: {', '.join(sorted(installed))}")


def grab(sct, region):
    shot = sct.grab(region)
    return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


def select_region(parent=None):
    """Hien anh chup toan man hinh, cho keo chuot chon vung. Esc de huy."""
    with MSS() as sct:
        screen = dict(sct.monitors[0])  # gom tat ca man hinh
        background = grab(sct, screen)

    root = tk.Toplevel(parent) if parent else tk.Tk()
    root.overrideredirect(True)
    root.geometry(f"{screen['width']}x{screen['height']}+{screen['left']}+{screen['top']}")
    root.attributes("-topmost", True)

    canvas = tk.Canvas(root, cursor="crosshair", highlightthickness=0)
    canvas.pack(fill="both", expand=True)
    photo = ImageTk.PhotoImage(background, master=root)
    canvas.create_image(0, 0, image=photo, anchor="nw")

    state = {"start": None, "rect": None, "box": None}

    def on_press(event):
        state["start"] = (event.x, event.y)
        if state["rect"]:
            canvas.delete(state["rect"])
        state["rect"] = canvas.create_rectangle(
            event.x, event.y, event.x, event.y, outline="red", width=2
        )

    def on_drag(event):
        if state["start"]:
            canvas.coords(state["rect"], *state["start"], event.x, event.y)

    def on_release(event):
        if not state["start"]:
            return
        x0, y0 = state["start"]
        left, right = sorted((x0, event.x))
        top, bottom = sorted((y0, event.y))
        left, top = max(left, 0), max(top, 0)
        right, bottom = min(right, screen["width"]), min(bottom, screen["height"])
        if right - left >= 5 and bottom - top >= 5:
            state["box"] = (left, top, right, bottom)
            root.destroy()

    canvas.bind("<ButtonPress-1>", on_press)
    canvas.bind("<B1-Motion>", on_drag)
    canvas.bind("<ButtonRelease-1>", on_release)
    root.bind("<Escape>", lambda _: root.destroy())
    root.focus_force()
    if parent:
        root.grab_set()
        parent.wait_window(root)
    else:
        root.mainloop()

    if state["box"] is None:
        return None, None
    left, top, right, bottom = state["box"]
    region = {
        "left": screen["left"] + left,
        "top": screen["top"] + top,
        "width": right - left,
        "height": bottom - top,
    }
    return region, background.crop(state["box"])


def preprocess(img, scale=2):
    gray = ImageOps.grayscale(img)
    # Nen toi, chu sang: dao mau de OCR de doc hon
    histogram = gray.histogram()
    mean = sum(i * n for i, n in enumerate(histogram)) / (gray.width * gray.height)
    if mean < 110:
        gray = ImageOps.invert(gray)
    gray = ImageOps.autocontrast(gray)
    gray = gray.resize((gray.width * scale, gray.height * scale), Image.Resampling.LANCZOS)
    return ImageOps.expand(gray, border=10, fill=gray.getpixel((0, 0)))


def extract_text(img, lang, psm):
    return pytesseract.image_to_string(preprocess(img), lang=lang, config=f"--psm {psm}").strip()


def copy_to_clipboard(text):
    root = tk.Tk()
    root.withdraw()
    root.clipboard_clear()
    root.clipboard_append(text)
    root.update()
    # Giu cua so an mot chut de clipboard kip nhan du lieu
    root.after(300, root.destroy)
    root.mainloop()


def output_text(text, output):
    print("-" * 40)
    print(text or "(Khong nhan duoc chu nao)")
    print("-" * 40)
    if text and output:
        with Path(output).open("a", encoding="utf-8") as f:
            f.write(text + "\n\n")
        print(f"Da luu vao {output}")


def watch(region, args):
    print("Dang theo doi. Nhan Ctrl+C de dung.")
    last = None
    with MSS() as sct:
        while True:
            text = extract_text(grab(sct, region), args.lang, args.psm)
            if text and text != last:  # chi in khi noi dung thay doi
                output_text(text, args.output)
                last = text
            time.sleep(args.watch)


def parse_args():
    parser = argparse.ArgumentParser(description="Trich xuat chu tu man hinh")
    parser.add_argument("-l", "--lang", default="vie+eng", help="mac dinh: vie+eng")
    parser.add_argument("--psm", type=int, default=6, help="che do bo cuc cua Tesseract (mac dinh: 6)")
    parser.add_argument("-o", "--output", help="ghi noi tiep ket qua vao file")
    parser.add_argument("-w", "--watch", type=float, help="doc lai moi N giay")
    parser.add_argument("--no-copy", action="store_true", help="khong copy vao clipboard")
    parser.add_argument("--tesseract", help="duong dan toi tesseract.exe")
    args = parser.parse_args()
    if args.watch is not None and args.watch <= 0:
        parser.error("--watch phai lon hon 0")
    return args


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    args = parse_args()
    enable_dpi_awareness()
    setup_tesseract(args.tesseract)
    check_languages(args.lang)

    region, image = select_region()
    if region is None:
        print("Da huy.")
        return

    if args.watch:
        try:
            watch(region, args)
        except KeyboardInterrupt:
            print("\nDa dung.")
        return

    text = extract_text(image, args.lang, args.psm)
    output_text(text, args.output)
    if text and not args.no_copy:
        copy_to_clipboard(text)
        print("Da copy vao clipboard.")


if __name__ == "__main__":
    main()
