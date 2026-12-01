"""App giao dien trich xuat chu tu man hinh. Can file screen_ocr.py cung thu muc."""

import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

import screen_ocr as ocr

LANGUAGES = {"Việt + Anh": "vie+eng", "Tiếng Anh": "eng", "Tiếng Việt": "vie"}
WATCH_MS = 2000


class App:
    def __init__(self, root):
        self.root = root
        self.region = None
        self.busy = False
        self.watch_job = None
        self.last_text = None
        self.results = queue.Queue()

        root.title("Screen Text Copy Tool")
        root.geometry("640x420")
        root.minsize(560, 300)

        bar = ttk.Frame(root, padding=8)
        bar.pack(fill="x")
        self.capture_btn = ttk.Button(bar, text="Chọn vùng (Ctrl+N)", command=self.capture)
        self.capture_btn.pack(side="left")
        self.lang = ttk.Combobox(bar, values=list(LANGUAGES), state="readonly", width=12)
        self.lang.current(0)
        self.lang.pack(side="left", padx=8)
        self.auto_copy = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, text="Tự copy", variable=self.auto_copy).pack(side="left")
        self.watching = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            bar, text="Theo dõi vùng", variable=self.watching, command=self.toggle_watch
        ).pack(side="left", padx=8)

        bottom = ttk.Frame(root, padding=8)
        bottom.pack(side="bottom", fill="x")
        self.status = tk.StringVar(value="Sẵn sàng")
        ttk.Label(bottom, textvariable=self.status).pack(side="left")
        ttk.Button(bottom, text="Lưu file", command=self.save).pack(side="right")
        ttk.Button(bottom, text="Copy", command=self.copy).pack(side="right", padx=8)

        self.text = ScrolledText(root, wrap="word", font=("Segoe UI", 11), undo=True)
        self.text.pack(fill="both", expand=True, padx=8)

        root.bind("<Control-n>", lambda _: (self.capture(), "break")[1])
        self.text.bind("<Control-n>", lambda _: (self.capture(), "break")[1])
        self.poll()

    def capture(self):
        if self.busy:
            return
        self.busy = True
        self.stop_watch()
        self.capture_btn.config(state="disabled")
        self.root.withdraw()  # an app de khong che man hinh
        self.root.after(300, self._select)

    def _select(self):
        try:
            region, image = ocr.select_region(self.root)
        except Exception as e:
            region, image = None, None
            messagebox.showerror("Lỗi chụp màn hình", str(e))
        self.root.deiconify()
        self.capture_btn.config(state="normal")
        self.busy = False
        if region:
            self.region = region
            self.run_ocr(image, from_watch=False)

    def run_ocr(self, image, from_watch):
        """Chay OCR o luong rieng de giao dien khong bi dung."""
        self.busy = True
        if not from_watch:
            self.status.set("Đang đọc chữ...")
        lang = LANGUAGES[self.lang.get()]

        def work():
            try:
                ocr.check_languages(lang)
                self.results.put((ocr.extract_text(image, lang, 6), None, from_watch))
            except (Exception, SystemExit) as e:
                self.results.put((None, str(e), from_watch))

        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        try:
            text, error, from_watch = self.results.get_nowait()
        except queue.Empty:
            pass
        else:
            self.busy = False
            self.show_result(text, error, from_watch)
        self.root.after(100, self.poll)

    def show_result(self, text, error, from_watch):
        if error:
            self.stop_watch()
            self.status.set("Có lỗi")
            messagebox.showerror("Lỗi OCR", error)
            return
        if from_watch and not self.watching.get():
            return
        if not from_watch or (text and text != self.last_text):
            self.last_text = text
            self.text.delete("1.0", "end")
            self.text.insert("1.0", text)
            if text and self.auto_copy.get() and not from_watch:
                self.copy()
            else:
                self.status.set("Đã cập nhật" if text else "Không nhận được chữ nào")
        else:
            self.status.set("Đang theo dõi...")
        if self.watching.get() and self.watch_job is None:
            self.watch_job = self.root.after(WATCH_MS, self.watch_tick)

    def toggle_watch(self):
        if not self.watching.get():
            self.stop_watch()
            self.status.set("Đã dừng theo dõi")
        elif self.region is None:
            self.watching.set(False)
            self.status.set("Hãy chọn vùng trước")
        else:
            self.status.set("Đang theo dõi...")
            self.watch_job = self.root.after(0, self.watch_tick)

    def stop_watch(self):
        self.watching.set(False)
        if self.watch_job:
            self.root.after_cancel(self.watch_job)
            self.watch_job = None

    def watch_tick(self):
        self.watch_job = None
        if not self.watching.get():
            return
        if self.busy:
            self.watch_job = self.root.after(WATCH_MS, self.watch_tick)
            return
        try:
            with ocr.MSS() as sct:
                image = ocr.grab(sct, self.region)
        except Exception as e:
            self.show_result(None, str(e), True)
            return
        self.run_ocr(image, from_watch=True)

    def get_text(self):
        return self.text.get("1.0", "end-1c")

    def copy(self):
        if self.get_text():
            self.root.clipboard_clear()
            self.root.clipboard_append(self.get_text())
            self.status.set("Đã copy")

    def save(self):
        if not self.get_text():
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".txt", filetypes=[("Text", "*.txt")]
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.get_text())
            self.status.set("Đã lưu file")
        except OSError as e:
            messagebox.showerror("Không lưu được", str(e))


def main():
    ocr.enable_dpi_awareness()
    root = tk.Tk()
    try:
        ocr.setup_tesseract()
    except SystemExit as e:
        root.withdraw()
        messagebox.showerror("Thiếu Tesseract", str(e))
        return
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
