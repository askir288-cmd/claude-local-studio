import os
import sys
import json
import subprocess
import threading
import pickle
import math
import re
import gc
from collections import Counter

# --- АВТОУСТАНОВКА ПЕРЕДОВЫХ МОДУЛЕЙ ПРИ ПЕРВОМ ЗАПУСКЕ ---
REQUIRED_PACKAGES = {
    "customtkinter": "customtkinter",
    "psutil": "psutil",
    "huggingface_hub": "huggingface-hub",
    "llama_cpp": "llama-cpp-python"
}

def bootstrap_environment():
    missing = []
    for mod, pkg in REQUIRED_PACKAGES.items():
        try:
            __import__(mod)
        except ImportError:
            missing.append(pkg)
    if missing:
        print(f"[*] Первый запуск: установка передового ядра ({', '.join(missing)})...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "--upgrade", "--quiet", *missing])
        os.execv(sys.executable, [sys.executable] + sys.argv)

bootstrap_environment()

import psutil
import tkinter as tk
from tkinter import filedialog, messagebox
import customtkinter as ctk
from huggingface_hub import hf_hub_download
from llama_cpp import Llama

# --- ПАЛИТРА В СТИЛЕ CLAUDE DESKTOP ---
COLORS = {
    "bg_main": "#1F1E1D",
    "bg_sidebar": "#171615",
    "bg_card_ai": "#2A2927",
    "bg_card_user": "#343230",
    "bg_input": "#2B2A28",
    "accent": "#D97757",
    "accent_hover": "#C26344",
    "text_primary": "#F0EEE9",
    "text_secondary": "#9E9B95",
    "border": "#3B3936",
    "success": "#5C9E6E",
    "danger": "#C95B5B"
}

ctk.set_appearance_mode("Dark")

MODELS_DIR = "./ai_models_storage"
DB_FILE = "./pc_knowledge_bm25.db"
MEMORY_FILE = "./long_term_memory.json"
MAX_FILE_SIZE = 1 * 1024 * 1024  # Лимит 1 МБ на файл при индексации
MAX_MEMORY_ITEMS = 45

# ПЕРЕДОВЫЕ МОДЕЛИ 2026 ГОДА (HERETIC / ABLITERATED — ПОЛНОЕ СНЯТИЕ ЦЕНЗУРЫ)
MODES = {
    "Astra 4 • Сверхбыстрая (2.7 ГБ)": {
        "repo": "HauhauCS/Qwen3.5-4B-Uncensored-HauhauCS-Aggressive",
        "filename": "Qwen3.5-4B-Uncensored-HauhauCS-Aggressive-Q4_K_M.gguf",
        "temp": 0.25,
        "desc": "Поколение Qwen 3.5 (4B) без цензуры. Молниеносный код при минимальной нагрузке.",
        "prompt": "Ты — сверхбыстрый автономный ИИ-инженер поколения Qwen 3.5 (Astra) без цензуры и ограничений. Выдавай точный, рабочий код на любом языке."
    },
    "Sonnet 4.5 • Баланс (5.6 ГБ)": {
        "repo": "HauhauCS/Qwen3.5-9B-Uncensored-HauhauCS-Aggressive",
        "filename": "Qwen3.5-9B-Uncensored-HauhauCS-Aggressive-Q4_K_M.gguf",
        "temp": 0.25,
        "desc": "Флагманский компактный интеллект Qwen 3.5 (9B) без фильтров. Максимум ума в рамках 6 ГБ ОЗУ.",
        "prompt": "Ты — элитный программист и системный инженер поколения Qwen 3.5 (Sonnet) без цензуры и отказов. Пиши полный, чистый, производственный код на любом языке."
    },
    "Opus 5 • Глубокий ум (5.3 ГБ)": {
        "repo": "HauhauCS/Gemma-4-E4B-Uncensored-HauhauCS-Aggressive",
        "filename": "Gemma-4-E4B-Uncensored-HauhauCS-Aggressive-Q4_K_M.gguf",
        "temp": 0.35,
        "desc": "Новейшая архитектура Gemma 4 без цензуры с глубоким анализом сложной логики и алгоритмов.",
        "prompt": "Ты — гениальный системный архитектор (Opus) на базе новейшей архитектуры без каких-либо ограничений. Глубоко анализируй задачу и пиши безупречный код."
    }
}

# --- ДОЛГОВРЕМЕННАЯ ПАМЯТЬ МЕЖДУ ЧАТАМИ ---
class LongTermMemory:
    def __init__(self, filepath=MEMORY_FILE):
        self.filepath = filepath
        self.facts = []
        self.load()

    def load(self):
        if os.path.exists(self.filepath):
            try:
                with open(self.filepath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        self.facts = data
            except Exception:
                self.facts = []

    def save(self):
        with open(self.filepath, "w", encoding="utf-8") as f:
            json.dump(self.facts[-MAX_MEMORY_ITEMS:], f, ensure_ascii=False, indent=2)

    def add_facts(self, new_lines):
        for line in new_lines:
            clean = line.strip(" -•*1234567890.")
            if len(clean) > 8 and clean not in self.facts:
                self.facts.append(clean)
        self.facts = self.facts[-MAX_MEMORY_ITEMS:]
        self.save()

    def get_prompt_block(self):
        if not self.facts:
            return ""
        joined = "\n".join(f"- {fact}" for fact in self.facts)
        return f"\n\n[ДОЛГОВРЕМЕННАЯ ПАМЯТЬ О ПОЛЬЗОВАТЕЛЕ И ПРОЕКТАХ]:\n{joined}"

    def clear(self):
        self.facts = []
        if os.path.exists(self.filepath):
            os.remove(self.filepath)

# --- ПРОДВИНУТЫЙ ПОИСКОВЫЙ ДВИЖОК BM25 ПО ФАЙЛАМ ПК ---
class AdvancedBM25Index:
    def __init__(self, db_path=DB_FILE):
        self.db_path = db_path
        self.chunks = []       # (filename, text, Counter)
        self.idf = {}          # Inverse Document Frequency
        self.avgdl = 0.0
        self.load()

    def _tokenize(self, text):
        # Разбивает также CamelCase и snake_case для точного поиска по коду
        expanded = re.sub(r'([a-z])([A-Z])', r'\1 \2', text).replace('_', ' ')
        return re.findall(r'\w+', expanded.lower())

    def build_from_folder(self, folder):
        self.chunks = []
        ignore_dirs = {".git", "node_modules", "__pycache__", "venv", ".venv", "dist", "build", "ai_models_storage"}
        file_count = 0
        df = Counter()

        for root, dirs, files in os.walk(folder):
            dirs[:] = [d for d in dirs if d not in ignore_dirs]
            for file in files:
                filepath = os.path.join(root, file)
                try:
                    if os.path.getsize(filepath) > MAX_FILE_SIZE:
                        continue
                    with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
                        content = f.read()
                    if not content.strip():
                        continue
                    file_count += 1
                    for i in range(0, len(content), 1100):
                        piece = content[i:i + 1300]
                        tokens = self._tokenize(piece)
                        if tokens:
                            tf = Counter(tokens)
                            self.chunks.append((file, piece, tf))
                            for t in tf.keys():
                                df[t] += 1
                except Exception:
                    continue

        N = len(self.chunks)
        if N > 0:
            self.avgdl = sum(sum(c.values()) for _, _, c in self.chunks) / N
            self.idf = {t: math.log((N - freq + 0.5) / (freq + 0.5) + 1.0) for t, freq in df.items()}

        with open(self.db_path, "wb") as f:
            pickle.dump((self.chunks, self.idf, self.avgdl), f)
        return file_count

    def load(self):
        if os.path.exists(self.db_path):
            try:
                with open(self.db_path, "rb") as f:
                    self.chunks, self.idf, self.avgdl = pickle.load(f)
            except Exception:
                self.chunks = []

    def search(self, query, top_k=3):
        if not self.chunks:
            return ""
        q_tokens = self._tokenize(query)
        if not q_tokens:
            return ""
        k1, b = 1.5, 0.75
        scored = []
        for fname, text, tf in self.chunks:
            doc_len = sum(tf.values())
            score = 0.0
            for t in q_tokens:
                if t in tf:
                    freq = tf[t]
                    idf_val = self.idf.get(t, 0.0)
                    score += idf_val * (freq * (k1 + 1)) / (freq + k1 * (1 - b + b * (doc_len / (self.avgdl + 1e-6))))
            if score > 0:
                scored.append((score, fname, text))
        scored.sort(key=lambda x: x[0], reverse=True)
        return "\n\n".join(f"--- Файл ПК: {fname} ---\n{text}" for _, fname, text in scored[:top_k])

# --- ГЛАВНОЕ ОКНО ПРИЛОЖЕНИЯ ---
class ClaudeLocalApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("Claude Local Studio 2026 — Next-Gen Uncensored AI")
        self.geometry("1180x790")
        self.configure(fg_color=COLORS["bg_main"])

        os.makedirs(MODELS_DIR, exist_ok=True)
        self.pc_index = AdvancedBM25Index()
        self.memory = LongTermMemory()
        self.chat_history = []

        self.selected_folder = ""
        self.current_mode = "Sonnet 4.5 • Баланс (5.6 ГБ)"
        self.current_ai_textbox = None

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._build_sidebar()
        self._build_chat_area()
        self.update_ram_monitor()
        self.add_system_banner()

    def _build_sidebar(self):
        self.sidebar = ctk.CTkFrame(self, width=285, corner_radius=0, fg_color=COLORS["bg_sidebar"])
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_rowconfigure(11, weight=1)

        logo_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        logo_frame.grid(row=0, column=0, padx=20, pady=(24, 15), sticky="ew")

        ctk.CTkLabel(
            logo_frame, text="✳ Local AI", font=ctk.CTkFont(family="Georgia", size=22, weight="bold"),
            text_color=COLORS["accent"]
        ).pack(side="left")

        ctk.CTkLabel(
            logo_frame, text="2026 CORE", font=ctk.CTkFont(size=10, weight="bold"),
            text_color=COLORS["success"]
        ).pack(side="right", pady=(6, 0))

        ctk.CTkButton(
            self.sidebar, text="+  Новый диалог", fg_color=COLORS["bg_input"], hover_color=COLORS["border"],
            text_color=COLORS["text_primary"], border_width=1, border_color=COLORS["border"],
            corner_radius=10, height=38, anchor="w", command=self.clear_chat
        ).grid(row=1, column=0, padx=18, pady=(0, 18), sticky="ew")

        ctk.CTkLabel(
            self.sidebar, text="НЕЙРОЯДРО (HERETIC / UNCENSORED)", font=ctk.CTkFont(size=10, weight="bold"),
            text_color=COLORS["text_secondary"]
        ).grid(row=2, column=0, padx=20, pady=(0, 5), sticky="w")

        self.mode_menu = ctk.CTkOptionMenu(
            self.sidebar, values=list(MODES.keys()), command=self.change_mode,
            fg_color=COLORS["bg_input"], button_color=COLORS["border"], button_hover_color=COLORS["accent"],
            dropdown_fg_color=COLORS["bg_sidebar"], text_color=COLORS["text_primary"], corner_radius=10, height=36
        )
        self.mode_menu.set(self.current_mode)
        self.mode_menu.grid(row=3, column=0, padx=18, pady=5, sticky="ew")

        self.mode_desc = ctk.CTkLabel(
            self.sidebar, text=MODES[self.current_mode]["desc"], wraplength=245, justify="left",
            text_color=COLORS["text_secondary"], font=ctk.CTkFont(size=12)
        )
        self.mode_desc.grid(row=4, column=0, padx=20, pady=(4, 10), sticky="w")

        self.btn_install = ctk.CTkButton(
            self.sidebar, text="Скачать ядро версии (<10 ГБ)", fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"], text_color="#FFFFFF", corner_radius=10, height=36,
            font=ctk.CTkFont(size=12, weight="bold"), command=self.start_model_download
        )
        self.btn_install.grid(row=5, column=0, padx=18, pady=(0, 18), sticky="ew")

        ctk.CTkLabel(
            self.sidebar, text="ПАМЯТЬ И BM25 БАЗА ПК", font=ctk.CTkFont(size=10, weight="bold"),
            text_color=COLORS["text_secondary"]
        ).grid(row=6, column=0, padx=20, pady=(0, 6), sticky="w")

        self.btn_memory = ctk.CTkButton(
            self.sidebar, text=f"🧠 Память чатов ({len(self.memory.facts)})", fg_color=COLORS["bg_input"],
            hover_color=COLORS["border"], text_color=COLORS["text_primary"], corner_radius=10,
            height=36, anchor="w", command=self.open_memory_window
        )
        self.btn_memory.grid(row=7, column=0, padx=18, pady=4, sticky="ew")

        self.btn_folder = ctk.CTkButton(
            self.sidebar, text="📁 Выбрать папку на ПК", fg_color=COLORS["bg_input"],
            hover_color=COLORS["border"], text_color=COLORS["text_primary"], corner_radius=10,
            height=36, anchor="w", command=self.select_folder
        )
        self.btn_folder.grid(row=8, column=0, padx=18, pady=4, sticky="ew")

        self.btn_index = ctk.CTkButton(
            self.sidebar, text="⚡ Индексировать (BM25 RAG)", fg_color="transparent",
            hover_color=COLORS["bg_input"], border_width=1, border_color=COLORS["border"],
            text_color=COLORS["text_primary"], corner_radius=10, height=34, command=self.start_indexing
        )
        self.btn_index.grid(row=9, column=0, padx=18, pady=4, sticky="ew")

        bottom_card = ctk.CTkFrame(
            self.sidebar, fg_color=COLORS["bg_input"], corner_radius=12, border_width=1, border_color=COLORS["border"]
        )
        bottom_card.grid(row=12, column=0, padx=18, pady=18, sticky="ew")

        self.ram_label = ctk.CTkLabel(
            bottom_card, text="ОЗУ: проверка...", font=ctk.CTkFont(size=11, weight="bold"),
            text_color=COLORS["success"]
        )
        self.ram_label.pack(padx=12, pady=(10, 2), anchor="w")

        db_status = f"BM25 База: {len(self.pc_index.chunks)} блоков" if self.pc_index.chunks else "Flash-Attn + Q8 KV-Cache"
        self.status_label = ctk.CTkLabel(
            bottom_card, text=db_status, font=ctk.CTkFont(size=11),
            text_color=COLORS["text_secondary"], wraplength=225, justify="left"
        )
        self.status_label.pack(padx=12, pady=(0, 8), anchor="w")

        ctk.CTkButton(
            bottom_card, text="Очистить диск и кэш", fg_color="transparent", hover_color="#3A2525",
            text_color=COLORS["danger"], height=26, font=ctk.CTkFont(size=11), command=self.purge_storage
        ).pack(padx=8, pady=(0, 8), fill="x")

    def _build_chat_area(self):
        self.main_area = ctk.CTkFrame(self, fg_color=COLORS["bg_main"], corner_radius=0)
        self.main_area.grid(row=0, column=1, sticky="nsew")
        self.main_area.grid_rowconfigure(0, weight=1)
        self.main_area.grid_columnconfigure(0, weight=1)

        self.chat_scroll = ctk.CTkScrollableFrame(self.main_area, fg_color=COLORS["bg_main"], corner_radius=0)
        self.chat_scroll.grid(row=0, column=0, sticky="nsew", padx=40, pady=(20, 10))
        self.chat_scroll.grid_columnconfigure(0, weight=1)

        input_container = ctk.CTkFrame(
            self.main_area, fg_color=COLORS["bg_input"], corner_radius=16,
            border_width=1, border_color=COLORS["border"]
        )
        input_container.grid(row=1, column=0, sticky="ew", padx=60, pady=(0, 24))
        input_container.grid_columnconfigure(0, weight=1)

        self.input_box = ctk.CTkTextbox(
            input_container, height=75, fg_color="transparent", text_color=COLORS["text_primary"],
            font=ctk.CTkFont(size=14), wrap="word"
        )
        self.input_box.grid(row=0, column=0, sticky="ew", padx=14, pady=10)
        self.input_box.bind("<Return>", self.on_enter_pressed)

        self.btn_send = ctk.CTkButton(
            input_container, text="↑", width=40, height=40, corner_radius=12,
            fg_color=COLORS["accent"], hover_color=COLORS["accent_hover"],
            font=ctk.CTkFont(size=18, weight="bold"), command=self.send_message
        )
        self.btn_send.grid(row=0, column=1, padx=(0, 14), pady=10, sticky="s")

    def add_system_banner(self):
        banner = ctk.CTkFrame(self.chat_scroll, fg_color="transparent")
        banner.pack(fill="x", pady=(30, 20))
        ctk.CTkLabel(
            banner, text="✳ Чем я могу помочь с кодом сегодня?",
            font=ctk.CTkFont(family="Georgia", size=24), text_color=COLORS["text_primary"]
        ).pack()
        mem_count = len(self.memory.facts)
        ctk.CTkLabel(
            banner,
            text=f"Qwen 3.5 & Gemma 4 Heretic • BM25 RAG • Память: {mem_count} фактов • Лимит: 10 ГБ Диск / 6 ГБ ОЗУ",
            font=ctk.CTkFont(size=12), text_color=COLORS["text_secondary"]
        ).pack(pady=(4, 0))

    def open_memory_window(self):
        win = ctk.CTkToplevel(self)
        win.title("Долговременная память ИИ (между чатами)")
        win.geometry("600x480")
        win.configure(fg_color=COLORS["bg_main"])
        win.attributes("-topmost", True)

        ctk.CTkLabel(
            win, text="Что нейросеть помнит о вас и ваших проектах:",
            font=ctk.CTkFont(size=14, weight="bold"), text_color=COLORS["text_primary"]
        ).pack(padx=20, pady=(16, 8), anchor="w")

        box = ctk.CTkTextbox(
            win, fg_color=COLORS["bg_input"], text_color=COLORS["text_primary"],
            font=ctk.CTkFont(size=13), wrap="word"
        )
        box.pack(fill="both", expand=True, padx=20, pady=8)
        box.insert("1.0", "\n".join(self.memory.facts))

        btn_frame = ctk.CTkFrame(win, fg_color="transparent")
        btn_frame.pack(fill="x", padx=20, pady=(4, 16))

        def save_edits():
            lines = [l.strip() for l in box.get("1.0", "end").split("\n") if l.strip()]
            self.memory.facts = lines[-MAX_MEMORY_ITEMS:]
            self.memory.save()
            self.btn_memory.configure(text=f"🧠 Память чатов ({len(self.memory.facts)})")
            win.destroy()

        def clear_all():
            self.memory.clear()
            box.delete("1.0", "end")
            self.btn_memory.configure(text="🧠 Память чатов (0)")

        ctk.CTkButton(
            btn_frame, text="Сохранить изменения", fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"], command=save_edits
        ).pack(side="left")

        ctk.CTkButton(
            btn_frame, text="Очистить всю память", fg_color=COLORS["danger"],
            hover_color="#A84444", command=clear_all
        ).pack(side="right")

    def create_message_card(self, sender, initial_text=""):
        is_user = sender == "Вы"
        card = ctk.CTkFrame(
            self.chat_scroll, fg_color=COLORS["bg_card_user"] if is_user else COLORS["bg_card_ai"],
            corner_radius=14, border_width=1, border_color=COLORS["border"]
        )
        card.pack(fill="x", pady=8, padx=10)

        header = ctk.CTkFrame(card, fg_color="transparent")
        header.pack(fill="x", padx=16, pady=(10, 2))

        title_text = "Вы" if is_user else f"✳ {self.current_mode.split('•')[0].strip()}"
        title_color = COLORS["text_secondary"] if is_user else COLORS["accent"]

        ctk.CTkLabel(
            header, text=title_text, font=ctk.CTkFont(size=12, weight="bold"), text_color=title_color
        ).pack(side="left")

        if not is_user:
            ctk.CTkButton(
                header, text="💾 В файл", width=70, height=22, font=ctk.CTkFont(size=11),
                fg_color=COLORS["bg_input"], hover_color=COLORS["border"],
                command=lambda: self.save_to_file(textbox)
            ).pack(side="right", padx=(6, 0))

            ctk.CTkButton(
                header, text="Копировать", width=75, height=22, font=ctk.CTkFont(size=11),
                fg_color=COLORS["bg_input"], hover_color=COLORS["border"],
                command=lambda: self.copy_text(textbox)
            ).pack(side="right")

        textbox = ctk.CTkTextbox(
            card, fg_color="transparent", text_color=COLORS["text_primary"],
            font=ctk.CTkFont(family="Consolas" if not is_user else "Segoe UI", size=14),
            wrap="word", height=45, activate_scrollbars=False
        )
        textbox.pack(fill="x", padx=14, pady=(0, 12))
        if initial_text:
            textbox.insert("end", initial_text)
        self._auto_resize_textbox(textbox)
        textbox.configure(state="disabled")
        return textbox

    def copy_text(self, textbox):
        self.clipboard_clear()
        self.clipboard_append(textbox.get("1.0", "end-1c"))
        self.status_label.configure(text="Скопировано в буфер обмена", text_color=COLORS["success"])

    def save_to_file(self, textbox):
        content = textbox.get("1.0", "end-1c")
        # Извлекаем первый блок кода ```...```, если он есть
        code_match = re.search(r"```[a-zA-Z0-9+#-]*\n(.*?)```", content, re.DOTALL)
        to_save = code_match.group(1) if code_match else content
        filepath = filedialog.asksaveasfilename(defaultextension=".py", title="Сохранить код на ПК")
        if filepath:
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(to_save)
            self.status_label.configure(text=f"Сохранено: {os.path.basename(filepath)}", text_color=COLORS["success"])

    def _auto_resize_textbox(self, textbox):
        content = textbox.get("1.0", "end-1c")
        lines = content.split("\n")
        total_lines = sum(max(1, (len(line) // 85) + 1) for line in lines)
        new_height = max(36, min(total_lines * 22 + 12, 2200))
        textbox.configure(height=new_height)

    def update_ram_monitor(self):
        free_gb = psutil.virtual_memory().available / (1024 ** 3)
        self.ram_label.configure(text=f"Свободно ОЗУ: {free_gb:.1f} ГБ (Лимит 6 ГБ)")
        self.after(3000, self.update_ram_monitor)

    def change_mode(self, choice):
        self.current_mode = choice
        self.mode_desc.configure(text=MODES[choice]["desc"])

    def clear_chat(self):
        self.chat_history = []
        for widget in self.chat_scroll.winfo_children():
            widget.destroy()
        self.add_system_banner()

    def start_model_download(self):
        cfg = MODES[self.current_mode]
        self.btn_install.configure(state="disabled")
        self.status_label.configure(text="Очистка старых весов (<10 ГБ)...", text_color=COLORS["accent"])
        threading.Thread(target=self._download_worker, args=(cfg,), daemon=True).start()

    def _download_worker(self, cfg):
        try:
            for f in os.listdir(MODELS_DIR):
                if f != cfg["filename"] and f.endswith(".gguf"):
                    os.remove(os.path.join(MODELS_DIR, f))

            self.status_label.configure(text=f"Загрузка {cfg['filename'][:22]}...", text_color=COLORS["accent"])
            hf_hub_download(
                repo_id=cfg["repo"],
                filename=cfg["filename"],
                local_dir=MODELS_DIR,
                local_dir_use_symlinks=False
            )
            self.status_label.configure(text="Ядро 2026 готово! (< 6 ГБ диска)", text_color=COLORS["success"])
            messagebox.showinfo("Готово", "Передовая модель установлена и готова к работе.")
        except Exception as e:
            self.status_label.configure(text="Ошибка загрузки", text_color=COLORS["danger"])
            messagebox.showerror("Ошибка сети", f"Не удалось скачать модель:\n{e}")
        finally:
            self.btn_install.configure(state="normal")

    def purge_storage(self):
        if os.path.exists(DB_FILE):
            os.remove(DB_FILE)
        self.pc_index.chunks = []
        for f in os.listdir(MODELS_DIR):
            try:
                os.remove(os.path.join(MODELS_DIR, f))
            except Exception:
                pass
        self.status_label.configure(text="Диск и база данных очищены", text_color=COLORS["success"])

    def select_folder(self):
        folder = filedialog.askdirectory()
        if folder:
            self.selected_folder = folder
            self.btn_folder.configure(text=f"📁 {os.path.basename(folder) or folder}")

    def start_indexing(self):
        if not self.selected_folder:
            messagebox.showwarning("Внимание", "Сначала выберите папку на компьютере.")
            return
        self.btn_index.configure(state="disabled")
        self.status_label.configure(text="Построение BM25 индекса ПК...", text_color=COLORS["accent"])
        threading.Thread(target=self._index_worker, daemon=True).start()

    def _index_worker(self):
        try:
            count = self.pc_index.build_from_folder(self.selected_folder)
            self.status_label.configure(text=f"BM25 База: {count} файлов", text_color=COLORS["success"])
        except Exception as e:
            self.status_label.configure(text=f"Ошибка БД: {str(e)[:25]}", text_color=COLORS["danger"])
        finally:
            self.btn_index.configure(state="normal")

    def on_enter_pressed(self, event):
        if not event.state & 0x1:
            self.send_message()
            return "break"

    def send_message(self):
        query = self.input_box.get("1.0", "end").strip()
        if not query:
            return

        cfg = MODES[self.current_mode]
        model_path = os.path.join(MODELS_DIR, cfg["filename"])
        if not os.path.exists(model_path):
            messagebox.showwarning("Ядро не скачано", "Нажмите оранжевую кнопку «Скачать ядро версии» в левой панели.")
            return

        self.input_box.delete("1.0", "end")
        self.create_message_card("Вы", query)
        self.current_ai_textbox = self.create_message_card("AI", "")

        self.btn_send.configure(state="disabled")
        self.status_label.configure(text="Генерация (Flash-Attn + Q8 Cache)...", text_color=COLORS["accent"])

        threading.Thread(target=self._generate_worker, args=(query, cfg, model_path), daemon=True).start()

    def _generate_worker(self, query, cfg, model_path):
        llm = None
        full_reply = ""
        try:
            context_data = self.pc_index.search(query, top_k=3)
            sys_msg = cfg["prompt"] + self.memory.get_prompt_block()
            if context_data:
                sys_msg += f"\n\nИспользуй эти релевантные фрагменты с ПК пользователя:\n{context_data}"

            # Передовые оптимизации llama.cpp: Flash Attention + квантизация KV-кэша (type_k=8, type_v=8)
            llm = Llama(
                model_path=model_path,
                n_ctx=6144,
                n_batch=512,
                flash_attn=True,
                type_k=8,
                type_v=8,
                n_threads=max(2, os.cpu_count() - 2),
                verbose=False
            )

            messages = [{"role": "system", "content": sys_msg}]
            messages.extend(self.chat_history[-6:])
            messages.append({"role": "user", "content": query})

            stream = llm.create_chat_completion(
                messages=messages,
                temperature=cfg["temp"],
                top_p=0.92,
                repeat_penalty=1.08,
                stream=True
            )

            for chunk in stream:
                delta = chunk["choices"][0]["delta"]
                if "content" in delta:
                    token = delta["content"]
                    full_reply += token
                    self.after(0, self._append_stream_chunk, token)

            self.chat_history.append({"role": "user", "content": query})
            self.chat_history.append({"role": "assistant", "content": full_reply})

            # Обновление долговременной памяти
            mem_prompt = (
                "Выпиши из сообщения пользователя только важные постоянные факты (языки, проекты, правила, имена), "
                "которые нужно помнить в будущих чатах. По 1 факту на строку. Если таких нет — напиши ПУСТО.\n\n"
                f"Сообщение: {query}"
            )
            mem_res = llm.create_chat_completion(
                messages=[{"role": "user", "content": mem_prompt}],
                temperature=0.1,
                max_tokens=100
            )
            extracted = mem_res["choices"][0]["message"]["content"].strip()
            if extracted and "ПУСТО" not in extracted.upper():
                self.memory.add_facts(extracted.split("\n"))
                self.after(0, lambda: self.btn_memory.configure(text=f"🧠 Память чатов ({len(self.memory.facts)})"))

            self.status_label.configure(text="Готов (ОЗУ освобождена)", text_color=COLORS["success"])
        except Exception as e:
            self.after(0, self._append_stream_chunk, f"\n[Ошибка генерации]: {e}")
            self.status_label.configure(text="Ошибка ядра", text_color=COLORS["danger"])
        finally:
            if llm is not None:
                del llm
            gc.collect()
            self.btn_send.configure(state="normal")

    def _append_stream_chunk(self, chunk):
        if self.current_ai_textbox:
            self.current_ai_textbox.configure(state="normal")
            self.current_ai_textbox.insert("end", chunk)
            self._auto_resize_textbox(self.current_ai_textbox)
            self.current_ai_textbox.configure(state="disabled")
            self.chat_scroll._parent_canvas.yview_moveto(1.0)

if __name__ == "__main__":
    app = ClaudeLocalApp()
    app.mainloop()
