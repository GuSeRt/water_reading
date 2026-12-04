import tkinter as tk
from tkinter import ttk


def create_window() -> tuple[tk.Tk, ttk.Frame]:
    root = tk.Tk()
    root.title("Счётчики воды")
    root.geometry("860x570")
    root.minsize(760, 510)

    content = ttk.Frame(root, padding=24)
    content.pack(fill="both", expand=True)

    ttk.Label(content, text="Счётчики воды", font=("Segoe UI", 24, "bold")).pack(anchor="w")
    ttk.Label(content, text="Учёт показаний холодной и горячей воды").pack(
        anchor="w", pady=(2, 18)
    )
    return root, content


def main() -> None:
    root, _ = create_window()
    root.mainloop()


if __name__ == "__main__":
    main()
