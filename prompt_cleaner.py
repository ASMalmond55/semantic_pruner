import tkinter as tk
from tkinter import filedialog, messagebox


def remove_spaces_and_vowels(text, keep_vowels_words=None):
    import re
    text = re.sub(r'^#{1,6}\s+', '', text, flags=re.MULTILINE)
    vowels = set("aeiouAEIOU")
    if not keep_vowels_words:
        return "".join(ch for ch in text if ch not in vowels and not ch.isspace())

    protected = {w.strip().lower() for w in keep_vowels_words if w.strip()}
    pattern = re.compile(r'\b(' + '|'.join(re.escape(w) for w in protected) + r')\b', re.IGNORECASE)

    parts = pattern.split(text)
    result = []
    for i, part in enumerate(parts):
        if part.lower() in protected:
            result.append(part.replace(" ", ""))
        else:
            result.append("".join(ch for ch in part if ch not in vowels and not ch.isspace()))
    return "".join(result)


def load_file():
    path = filedialog.askopenfilename(filetypes=[("Text files", "*.txt"), ("All files", "*.*")])
    if not path:
        return
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()
    keep_words = keep_entry.get().split(",") if keep_entry.get().strip() else None
    result = remove_spaces_and_vowels(content, keep_words)
    output_text.delete("1.0", tk.END)
    output_text.insert(tk.END, result)


def copy_to_clipboard():
    content = output_text.get("1.0", tk.END).strip()
    if not content:
        messagebox.showinfo("Info", "Nothing to copy.")
        return
    root.clipboard_clear()
    root.clipboard_append(content)
    messagebox.showinfo("Copied", "Result copied to clipboard.")


root = tk.Tk()
root.title("Prompt Cleaner - Remove Spaces & Vowels")
root.geometry("700x400")

keep_frame = tk.Frame(root)
keep_frame.pack(fill=tk.X, padx=10, pady=(10, 0))

keep_label = tk.Label(keep_frame, text="Keep vowels in (comma-separated words whose vowels will be preserved):")
keep_label.pack(anchor=tk.W)

keep_entry = tk.Entry(keep_frame)
keep_entry.pack(fill=tk.X)

btn_frame = tk.Frame(root)
btn_frame.pack(pady=10)

load_btn = tk.Button(btn_frame, text="Load File", command=load_file, width=15)
load_btn.pack(side=tk.LEFT, padx=5)

copy_btn = tk.Button(btn_frame, text="Copy Result", command=copy_to_clipboard, width=15)
copy_btn.pack(side=tk.LEFT, padx=5)

output_text = tk.Text(root, wrap=tk.WORD)
output_text.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

root.mainloop()
