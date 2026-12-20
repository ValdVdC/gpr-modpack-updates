"""
Modpack Hub v2.2.0
Launcher/Atualizador multi-modpack genérico e minimalista (Original e Pirata) via GitHub Releases.
Catálogo remoto (catalog.json) permite adicionar ou trocar modpacks inteiros sem recompilar o .exe.
"""

import hashlib
import io
import json
import os
import pathlib
import queue
import sys
import threading
import urllib.error
import urllib.request
import webbrowser
import zipfile
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image

# ==============================================================================
# CONFIGURAÇÃO PRINCIPAL
# ==============================================================================
APP_VERSION = "2.2.0"
DEFAULT_CATALOG_REPO = "ValdVdC/gpr-modpack-updates"
CATALOG_URLS = [
    f"https://raw.githubusercontent.com/{DEFAULT_CATALOG_REPO}/main/catalog.json",
    f"https://github.com/{DEFAULT_CATALOG_REPO}/releases/latest/download/catalog.json",
]

FALLBACK_CATALOG = {
    "hub_name": "Modpack Hub",
    "updater_version": APP_VERSION,
    "updater_download_url": f"https://github.com/{DEFAULT_CATALOG_REPO}/releases/latest/download/Modpack-Hub.exe",
    "modpacks": [
        {
            "id": "cursed",
            "name": "Cursed Walking Tactical",
            "tagline": "Apocalipse zumbi tático com TaCZ, carregadores físicos, loot 3D e Create 6.",
            "mc_version": "1.20.1",
            "loader": "Forge 47.4.28",
            "server_ip": "enx-cirion-129.enx.host:10955",
            "accent_color": "#22c55e",
            "badge": "ATIVO",
            "repo": DEFAULT_CATALOG_REPO,
            "manifest_url": f"https://github.com/{DEFAULT_CATALOG_REPO}/releases/latest/download/manifest.json",
            "default_folder": "Cursed",
        }
    ],
}

# Paleta neutra (Linear / Modrinth inspired — sem excesso de bordas ou azulado artificial)
BG_CANVAS = "#0e0f12"
BG_SIDEBAR = "#13151a"
BG_SURFACE = "#1a1d24"
BG_SURFACE_HOVER = "#232732"
BG_INPUT = "#111318"
HAIRLINE = "#222630"

FG_PRIMARY = "#f3f4f6"
FG_SECONDARY = "#9ca3af"
FG_MUTED = "#6b7280"

STATUS_OK = "#34d399"
STATUS_WARN = "#fbbf24"
STATUS_ERR = "#f87171"
STATUS_INFO = "#60a5fa"


def resource_path(rel: str) -> pathlib.Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return pathlib.Path(sys._MEIPASS) / rel
    return pathlib.Path(__file__).parent / rel


def get_settings_path() -> pathlib.Path:
    appdata = os.environ.get("APPDATA") or str(pathlib.Path.home())
    cfg_dir = pathlib.Path(appdata) / "ModpackHub"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    return cfg_dir / "settings_v2.json"


def guess_instance_dir(folder_name: str) -> str:
    folder_name = folder_name or "Modpack"
    appdata = os.environ.get("APPDATA")
    home = pathlib.Path.home()
    candidates = []
    if appdata:
        ap = pathlib.Path(appdata)
        candidates.extend([
            ap / ".minecraft" / "versions" / folder_name,
            ap / ".tlauncher" / "legacy" / "Minecraft" / "game" / "versions" / folder_name,
            ap / "PrismLauncher" / "instances" / folder_name / ".minecraft",
            ap / "ModrinthApp" / "profiles" / folder_name,
            ap / ".minecraft",
        ])
    candidates.append(home / "curseforge" / "minecraft" / "Instances" / folder_name)
    for c in candidates:
        if c.exists():
            return str(c)
    return str(candidates[0] if candidates else home / folder_name)


def shorten_path(path_str: str, max_len: int = 44) -> str:
    if len(path_str) <= max_len:
        return path_str
    parts = pathlib.Path(path_str).parts
    if len(parts) >= 3:
        tail = str(pathlib.Path(*parts[-2:]))
        return f"…\\{tail}"
    return "…" + path_str[-(max_len - 1):]


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def safe_rel_path(base: pathlib.Path, rel: str) -> pathlib.Path:
    target = (base / rel).resolve()
    base_res = base.resolve()
    if base_res not in target.parents and target != base_res:
        raise ValueError(f"Caminho inválido no manifesto: {rel}")
    return target


def http_get_bytes(url: str, progress_cb=None, timeout: int = 30) -> bytes:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": f"Modpack-Hub/{APP_VERSION}", "Cache-Control": "no-cache"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        chunks = []
        downloaded = 0
        while True:
            buf = resp.read(65536)
            if not buf:
                break
            chunks.append(buf)
            downloaded += len(buf)
            if progress_cb and total > 0:
                progress_cb(downloaded, total)
        return b"".join(chunks)


def parse_version_tuple(v: str) -> tuple:
    out = []
    for tok in v.lstrip("v").split("."):
        try:
            out.append(int(tok))
        except ValueError:
            out.append(0)
    return tuple(out)


def darken_hex(hex_color: str, factor: float = 0.86) -> str:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return "#ca8a04"
    r = max(0, min(255, int(int(h[0:2], 16) * factor)))
    g = max(0, min(255, int(int(h[2:4], 16) * factor)))
    b = max(0, min(255, int(int(h[4:6], 16) * factor)))
    return f"#{r:02x}{g:02x}{b:02x}"


def normalize_addons(manifest: dict) -> list[dict]:
    addons = []
    if isinstance(manifest.get("optional_addons"), list):
        for a in manifest["optional_addons"]:
            if isinstance(a, dict) and a.get("url"):
                addons.append(a)
    opt_shaders = manifest.get("optional_shaders")
    if isinstance(opt_shaders, dict) and opt_shaders.get("url"):
        if not any(a.get("id") == "shaders" for a in addons):
            addons.append({
                "id": "shaders",
                "name": "Shaders opcionais (Iris + Complementary)",
                "description": "Recomendado para PC médio ou forte",
                "url": opt_shaders["url"],
                "sha256": opt_shaders.get("sha256", ""),
                "files": opt_shaders.get("files", {}),
            })
    return addons


# ==============================================================================
# MODAIS SECUNDÁRIOS (mantêm a tela principal limpa)
# ==============================================================================
class AddPackDialog(ctk.CTkToplevel):
    def __init__(self, parent, on_add):
        super().__init__(parent)
        self.on_add = on_add
        self.title("Adicionar modpack")
        self.geometry("420x310")
        self.resizable(False, False)
        self.configure(fg_color=BG_CANVAS)
        self.transient(parent)
        self.grab_set()

        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=24, pady=20)

        ctk.CTkLabel(wrap, text="Adicionar modpack", font=("Segoe UI", 16, "bold"), text_color=FG_PRIMARY).pack(anchor="w")
        ctk.CTkLabel(
            wrap,
            text="Informe um repositório GitHub (usuario/repo) ou link de manifest.json.",
            font=("Segoe UI", 11),
            text_color=FG_SECONDARY,
            wraplength=370,
            justify="left",
        ).pack(anchor="w", pady=(2, 14))

        ctk.CTkLabel(wrap, text="Nome", font=("Segoe UI", 11), text_color=FG_SECONDARY).pack(anchor="w")
        self.name_entry = ctk.CTkEntry(wrap, placeholder_text="Ex: GPR Temporada 2", fg_color=BG_INPUT, border_color=HAIRLINE, height=34)
        self.name_entry.pack(fill="x", pady=(3, 10))

        ctk.CTkLabel(wrap, text="Repositório GitHub ou URL", font=("Segoe UI", 11), text_color=FG_SECONDARY).pack(anchor="w")
        self.repo_entry = ctk.CTkEntry(wrap, placeholder_text="Ex: ValdVdC/outro-modpack", fg_color=BG_INPUT, border_color=HAIRLINE, height=34)
        self.repo_entry.pack(fill="x", pady=(3, 10))

        ctk.CTkLabel(wrap, text="Pasta padrão (opcional)", font=("Segoe UI", 11), text_color=FG_SECONDARY).pack(anchor="w")
        self.folder_entry = ctk.CTkEntry(wrap, placeholder_text="Ex: GPR-T2", fg_color=BG_INPUT, border_color=HAIRLINE, height=34)
        self.folder_entry.pack(fill="x", pady=(3, 16))

        row = ctk.CTkFrame(wrap, fg_color="transparent")
        row.pack(fill="x")
        ctk.CTkButton(row, text="Cancelar", fg_color="transparent", hover_color=BG_SURFACE, text_color=FG_SECONDARY, width=90, height=34, command=self.destroy).pack(side="right", padx=(6, 0))
        ctk.CTkButton(row, text="Adicionar", fg_color="#eab308", hover_color="#ca8a04", text_color="#0e0f12", font=("Segoe UI", 12, "bold"), width=106, height=34, command=self._submit).pack(side="right")

    def _submit(self):
        name = self.name_entry.get().strip()
        src = self.repo_entry.get().strip()
        folder = self.folder_entry.get().strip() or name.replace(" ", "") or "Modpack"
        if not name or not src:
            messagebox.showwarning("Campos obrigatórios", "Preencha o nome e o repositório/URL.", parent=self)
            return
        if src.startswith("http://") or src.startswith("https://"):
            manifest_url = src
            repo = ""
        else:
            repo = src.strip("/")
            manifest_url = f"https://github.com/{repo}/releases/latest/download/manifest.json"
        pack_id = "custom_" + hashlib.md5((name + manifest_url).encode("utf-8")).hexdigest()[:8]
        self.on_add({
            "id": pack_id,
            "name": name,
            "tagline": repo or manifest_url,
            "mc_version": "Custom",
            "loader": "GitHub",
            "server_ip": "",
            "accent_color": "#60a5fa",
            "repo": repo,
            "manifest_url": manifest_url,
            "default_folder": folder,
            "custom": True,
        })
        self.destroy()


class LogModal(ctk.CTkToplevel):
    def __init__(self, parent, lines: list[str], on_clear):
        super().__init__(parent)
        self.title("Console de sincronização")
        self.geometry("620x380")
        self.configure(fg_color=BG_CANVAS)
        self.transient(parent)

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=18, pady=(14, 6))
        ctk.CTkLabel(top, text="Console", font=("Segoe UI", 14, "bold"), text_color=FG_PRIMARY).pack(side="left")
        ctk.CTkButton(
            top, text="Limpar", fg_color=BG_SURFACE, hover_color=BG_SURFACE_HOVER,
            text_color=FG_SECONDARY, font=("Segoe UI", 11), width=70, height=26,
            command=lambda: (on_clear(), self.set_text("")),
        ).pack(side="right")

        self.box = ctk.CTkTextbox(self, fg_color=BG_INPUT, text_color=FG_SECONDARY, font=("Consolas", 11), corner_radius=8, border_width=1, border_color=HAIRLINE)
        self.box.pack(fill="both", expand=True, padx=18, pady=(0, 16))
        self.set_text("\n".join(lines))

    def set_text(self, text: str):
        self.box.configure(state="normal")
        self.box.delete("1.0", "end")
        self.box.insert("1.0", text)
        self.box.see("end")
        self.box.configure(state="disabled")

    def append_line(self, line: str):
        if not self.winfo_exists():
            return
        self.box.configure(state="normal")
        self.box.insert("end", line + "\n")
        self.box.see("end")
        self.box.configure(state="disabled")


class SettingsModal(ctk.CTkToplevel):
    def __init__(self, parent, pack: dict, current_dir: str, on_save_dir, on_open_dir, on_remove_custom=None):
        super().__init__(parent)
        self.on_save_dir = on_save_dir
        self.title(f"Configurações · {pack.get('name', '')}")
        self.geometry("500x240")
        self.resizable(False, False)
        self.configure(fg_color=BG_CANVAS)
        self.transient(parent)
        self.grab_set()

        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=22, pady=18)

        ctk.CTkLabel(wrap, text="Pasta da instância", font=("Segoe UI", 13, "bold"), text_color=FG_PRIMARY).pack(anchor="w")
        ctk.CTkLabel(wrap, text="Pasta onde ficam mods/ e config/ (funciona com launcher Original ou Pirata).", font=("Segoe UI", 11), text_color=FG_SECONDARY).pack(anchor="w", pady=(2, 10))

        row = ctk.CTkFrame(wrap, fg_color="transparent")
        row.pack(fill="x", pady=(0, 14))
        self.dir_var = ctk.StringVar(value=current_dir)
        ctk.CTkEntry(row, textvariable=self.dir_var, font=("Consolas", 11), fg_color=BG_INPUT, border_color=HAIRLINE, height=34).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(row, text="Procurar", fg_color=BG_SURFACE, hover_color=BG_SURFACE_HOVER, text_color=FG_PRIMARY, width=84, height=34, command=self._browse).pack(side="left")

        bottom = ctk.CTkFrame(wrap, fg_color="transparent")
        bottom.pack(fill="x", pady=(10, 0))
        ctk.CTkButton(bottom, text="Abrir pasta", fg_color="transparent", hover_color=BG_SURFACE, border_width=1, border_color=HAIRLINE, text_color=FG_SECONDARY, width=96, height=34, command=on_open_dir).pack(side="left")

        if pack.get("custom") and on_remove_custom:
            ctk.CTkButton(
                bottom, text="Remover pack", fg_color="transparent", hover_color="#2a1619",
                text_color=STATUS_ERR, width=104, height=34,
                command=lambda: (on_remove_custom(pack["id"]), self.destroy()),
            ).pack(side="left", padx=(8, 0))

        ctk.CTkButton(bottom, text="Salvar", fg_color="#eab308", hover_color="#ca8a04", text_color="#0e0f12", font=("Segoe UI", 12, "bold"), width=96, height=34, command=self._save).pack(side="right")

    def _browse(self):
        chosen = filedialog.askdirectory(initialdir=self.dir_var.get(), title="Selecionar pasta da instância", parent=self)
        if chosen:
            self.dir_var.set(chosen)

    def _save(self):
        val = self.dir_var.get().strip()
        if val:
            self.on_save_dir(val)
        self.destroy()


# ==============================================================================
# JANELA PRINCIPAL
# ==============================================================================
class GPRHubApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")

        self.title("Modpack Hub")
        self.geometry("860x540")
        self.minsize(760, 480)
        self.configure(fg_color=BG_CANVAS)

        ico_path = resource_path("assets/hub_icon.ico")
        if ico_path.exists():
            try:
                self.iconbitmap(str(ico_path))
            except Exception:
                pass

        self.ui_queue: queue.Queue = queue.Queue()
        self.busy = False
        self.catalog = dict(FALLBACK_CATALOG)
        self.modpacks: list[dict] = []
        self.active_pack: dict | None = None
        self.remote_manifest: dict | None = None
        self.addon_vars: dict[str, ctk.BooleanVar] = {}
        self.pack_rows: dict[str, tuple[ctk.CTkFrame, ctk.CTkFrame]] = {}
        self.log_lines: list[str] = []
        self.log_modal: LogModal | None = None

        self.settings = self._load_settings()

        self._build_ui()
        self._apply_catalog(FALLBACK_CATALOG, initial=True)

        self.after(70, self._poll_queue)
        self.after(180, self._refresh_catalog_async)

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------
    def _load_settings(self) -> dict:
        p = get_settings_path()
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                pass
        legacy = p.parent / "settings.json"
        if legacy.exists():
            try:
                old = json.loads(legacy.read_text(encoding="utf-8"))
                return {
                    "selected_pack_id": "gpr",
                    "pack_dirs": {"gpr": old.get("gpr_dir", guess_instance_dir("GPR"))},
                    "pack_addons": {"gpr": {"shaders": bool(old.get("install_shaders", False))}},
                    "custom_packs": [],
                }
            except Exception:
                pass
        return {"selected_pack_id": "cursed", "pack_dirs": {}, "pack_addons": {}, "custom_packs": []}

    def _save_settings(self):
        try:
            get_settings_path().write_text(json.dumps(self.settings, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    def _get_pack_dir(self, pack: dict) -> str:
        pid = pack["id"]
        saved = self.settings.setdefault("pack_dirs", {}).get(pid)
        if saved:
            return saved
        guessed = guess_instance_dir(pack.get("default_folder", pid.upper()))
        self.settings["pack_dirs"][pid] = guessed
        return guessed

    def _get_addon_state(self, pack_id: str, addon_id: str) -> bool:
        return bool(self.settings.setdefault("pack_addons", {}).setdefault(pack_id, {}).get(addon_id, False))

    def _set_addon_state(self, pack_id: str, addon_id: str, val: bool):
        self.settings.setdefault("pack_addons", {}).setdefault(pack_id, {})[addon_id] = bool(val)
        self._save_settings()

    # ------------------------------------------------------------------
    # UI Layout (Clean, Open, Quiet)
    # ------------------------------------------------------------------
    def _build_ui(self):
        self.grid_columnconfigure(2, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # === LEFT SIDEBAR ===
        sidebar = ctk.CTkFrame(self, width=215, fg_color=BG_SIDEBAR, corner_radius=0)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)
        sidebar.grid_rowconfigure(2, weight=1)
        sidebar.grid_columnconfigure(0, weight=1)

        # Brand
        brand = ctk.CTkFrame(sidebar, fg_color="transparent")
        brand.grid(row=0, column=0, sticky="ew", padx=18, pady=(20, 14))
        logo_path = resource_path("assets/hub_logo.png")
        if logo_path.exists():
            try:
                pil_logo = Image.open(logo_path)
                ratio = 26 / pil_logo.height
                ctk_logo = ctk.CTkImage(light_image=pil_logo, dark_image=pil_logo, size=(int(pil_logo.width * ratio), 26))
                ctk.CTkLabel(brand, image=ctk_logo, text="").pack(side="left", padx=(0, 8))
            except Exception:
                pass
        ctk.CTkLabel(brand, text="Hub", font=("Segoe UI", 16, "bold"), text_color=FG_PRIMARY).pack(side="left")
        ctk.CTkLabel(brand, text=f"v{APP_VERSION}", font=("Segoe UI", 10), text_color=FG_MUTED).pack(side="right", pady=(3, 0))

        ctk.CTkLabel(sidebar, text="MODPACKS", font=("Segoe UI", 10, "bold"), text_color=FG_MUTED).grid(row=1, column=0, sticky="w", padx=18, pady=(4, 6))

        self.pack_list = ctk.CTkScrollableFrame(sidebar, fg_color="transparent", scrollbar_button_color=BG_SURFACE)
        self.pack_list.grid(row=2, column=0, sticky="nsew", padx=8, pady=(0, 8))

        # Quiet bottom sidebar links
        side_foot = ctk.CTkFrame(sidebar, fg_color="transparent")
        side_foot.grid(row=3, column=0, sticky="ew", padx=12, pady=(4, 14))
        ctk.CTkButton(
            side_foot, text="+  Adicionar modpack", anchor="w", fg_color="transparent",
            hover_color=BG_SURFACE, text_color=FG_SECONDARY, font=("Segoe UI", 11), height=30, corner_radius=7,
            command=self._open_add_pack,
        ).pack(fill="x", pady=(0, 2))
        self.reload_btn = ctk.CTkButton(
            side_foot, text="↻  Atualizar catálogo", anchor="w", fg_color="transparent",
            hover_color=BG_SURFACE, text_color=FG_MUTED, font=("Segoe UI", 11), height=30, corner_radius=7,
            command=self._refresh_catalog_async,
        )
        self.reload_btn.pack(fill="x")

        # 1px vertical hairline divider
        ctk.CTkFrame(self, width=1, fg_color=HAIRLINE, corner_radius=0).grid(row=0, column=1, sticky="ns")

        # === MAIN CANVAS ===
        canvas = ctk.CTkFrame(self, fg_color=BG_CANVAS, corner_radius=0)
        canvas.grid(row=0, column=2, sticky="nsew")
        canvas.grid_columnconfigure(0, weight=1)
        canvas.grid_rowconfigure(2, weight=1)

        # 1. Top Header (no box!)
        header = ctk.CTkFrame(canvas, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=32, pady=(26, 16))
        header.grid_columnconfigure(0, weight=1)

        title_block = ctk.CTkFrame(header, fg_color="transparent")
        title_block.grid(row=0, column=0, sticky="w")
        self.pack_title_lbl = ctk.CTkLabel(title_block, text="Modpack Hub", font=("Segoe UI", 26, "bold"), text_color=FG_PRIMARY)
        self.pack_title_lbl.pack(anchor="w")
        self.pack_meta_lbl = ctk.CTkLabel(title_block, text="1.21.1 · NeoForge", font=("Segoe UI", 12), text_color=FG_SECONDARY)
        self.pack_meta_lbl.pack(anchor="w", pady=(2, 0))

        # Quiet utility actions (IP copy + Logs + Settings)
        tools = ctk.CTkFrame(header, fg_color="transparent")
        tools.grid(row=0, column=1, sticky="ne", pady=(4, 0))

        self.ip_btn = ctk.CTkButton(
            tools, text="", fg_color=BG_SURFACE, hover_color=BG_SURFACE_HOVER,
            text_color=FG_SECONDARY, font=("Consolas", 11), height=32, corner_radius=8,
            command=self._copy_ip,
        )
        self.ip_btn.pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            tools, text="Log", fg_color="transparent", hover_color=BG_SURFACE,
            border_width=1, border_color=HAIRLINE, text_color=FG_SECONDARY,
            font=("Segoe UI", 11), width=48, height=32, corner_radius=8,
            command=self._open_log_modal,
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            tools, text="Config", fg_color="transparent", hover_color=BG_SURFACE,
            border_width=1, border_color=HAIRLINE, text_color=FG_SECONDARY,
            font=("Segoe UI", 11), width=64, height=32, corner_radius=8,
            command=self._open_settings_modal,
        ).pack(side="left")

        # Hairline divider
        ctk.CTkFrame(canvas, height=1, fg_color=HAIRLINE).grid(row=1, column=0, sticky="ew", padx=32)

        # 2. Middle Open Content Area
        body = ctk.CTkFrame(canvas, fg_color="transparent")
        body.grid(row=2, column=0, sticky="nsew", padx=32, pady=22)
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(2, weight=1)

        # Status line (clean colored dot + text)
        status_row = ctk.CTkFrame(body, fg_color="transparent")
        status_row.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        self.status_dot = ctk.CTkLabel(status_row, text="●", font=("Segoe UI", 12), text_color=STATUS_WARN)
        self.status_dot.pack(side="left", padx=(0, 8))
        self.status_headline = ctk.CTkLabel(status_row, text="Verificando atualizações...", font=("Segoe UI", 13, "bold"), text_color=FG_PRIMARY)
        self.status_headline.pack(side="left")
        self.status_sub = ctk.CTkLabel(status_row, text="", font=("Segoe UI", 12), text_color=FG_SECONDARY)
        self.status_sub.pack(side="left", padx=(10, 0))

        # Optional self-update subtle link
        self.self_update_btn = ctk.CTkButton(
            status_row, text="", fg_color="transparent", hover_color=BG_SURFACE,
            text_color=STATUS_INFO, font=("Segoe UI", 11, "underline"), height=24, width=10
        )

        # Release notes (clean typography directly on canvas)
        ctk.CTkLabel(body, text="NOVIDADES", font=("Segoe UI", 10, "bold"), text_color=FG_MUTED).grid(row=1, column=0, sticky="w", pady=(0, 6))
        self.notes_box = ctk.CTkTextbox(
            body, fg_color="transparent", text_color=FG_SECONDARY,
            font=("Segoe UI", 12), wrap="word", border_width=0, activate_scrollbars=True
        )
        self.notes_box.grid(row=2, column=0, sticky="nsew", pady=(0, 14))
        self.notes_box.configure(state="disabled")

        # Inline optional addons (no card box, just quiet toggles)
        self.addons_frame = ctk.CTkFrame(body, fg_color="transparent")
        self.addons_frame.grid(row=3, column=0, sticky="ew")

        # 3. Bottom Action Footer (separated by 1px hairline)
        ctk.CTkFrame(canvas, height=1, fg_color=HAIRLINE).grid(row=3, column=0, sticky="ew")

        footer = ctk.CTkFrame(canvas, fg_color=BG_SIDEBAR, corner_radius=0)
        footer.grid(row=4, column=0, sticky="ew")
        footer.grid_columnconfigure(0, weight=1)

        # Ultra-thin progress bar across the very top edge of the footer
        self.progress = ctk.CTkProgressBar(footer, height=3, corner_radius=0, fg_color=BG_SIDEBAR, progress_color="#eab308")
        self.progress.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.progress.set(0)

        foot_left = ctk.CTkFrame(footer, fg_color="transparent")
        foot_left.grid(row=1, column=0, sticky="w", padx=32, pady=16)

        self.progress_lbl = ctk.CTkLabel(foot_left, text="Pronto", font=("Segoe UI", 11), text_color=FG_SECONDARY)
        self.progress_lbl.pack(anchor="w")

        self.dir_link = ctk.CTkButton(
            foot_left, text="", anchor="w", fg_color="transparent", hover_color=BG_SURFACE,
            text_color=FG_MUTED, font=("Consolas", 10), height=20, width=10,
            command=self._open_settings_modal,
        )
        self.dir_link.pack(anchor="w", pady=(2, 0))

        foot_right = ctk.CTkFrame(footer, fg_color="transparent")
        foot_right.grid(row=1, column=1, sticky="e", padx=32, pady=16)

        self.check_btn = ctk.CTkButton(
            foot_right, text="Verificar", fg_color="transparent", hover_color=BG_SURFACE,
            border_width=1, border_color=HAIRLINE, text_color=FG_SECONDARY,
            font=("Segoe UI", 12), width=90, height=38, corner_radius=8,
            command=self._check_updates_async,
        )
        self.check_btn.pack(side="left", padx=(0, 10))

        self.action_btn = ctk.CTkButton(
            foot_right, text="Atualizar", fg_color="#eab308", hover_color="#ca8a04",
            text_color="#0e0f12", font=("Segoe UI", 13, "bold"), width=150, height=38, corner_radius=8,
            command=self._apply_update_async,
        )
        self.action_btn.pack(side="left")

    # ------------------------------------------------------------------
    # Sidebar & Pack Selection
    # ------------------------------------------------------------------
    def _apply_catalog(self, catalog_data: dict, initial: bool = False):
        self.catalog = catalog_data
        self.modpacks = list(catalog_data.get("modpacks", [])) + list(self.settings.get("custom_packs", []))

        remote_app_ver = catalog_data.get("updater_version", APP_VERSION)
        dl_url = catalog_data.get("updater_download_url", "")
        if dl_url and parse_version_tuple(remote_app_ver) > parse_version_tuple(APP_VERSION):
            self.self_update_btn.configure(text=f"Atualizar Hub (v{remote_app_ver})", command=lambda u=dl_url: webbrowser.open(u))
            self.self_update_btn.pack(side="right")

        self._render_sidebar()
        target_id = self.settings.get("selected_pack_id")
        chosen = next((p for p in self.modpacks if p["id"] == target_id), None) or (self.modpacks[0] if self.modpacks else None)
        if chosen:
            self._select_pack(chosen, auto_check=not initial)

    def _render_sidebar(self):
        for ch in self.pack_list.winfo_children():
            ch.destroy()
        self.pack_rows.clear()

        for pack in self.modpacks:
            pid = pack["id"]
            accent = pack.get("accent_color", "#eab308")

            row = ctk.CTkFrame(self.pack_list, fg_color="transparent", corner_radius=8, height=50, cursor="hand2")
            row.pack(fill="x", pady=2, padx=4)
            row.pack_propagate(False)

            indicator = ctk.CTkFrame(row, width=3, height=26, fg_color="transparent", corner_radius=2)
            indicator.pack(side="left", padx=(6, 10), pady=12)

            txt = ctk.CTkFrame(row, fg_color="transparent")
            txt.pack(side="left", fill="both", expand=True, pady=7)

            ctk.CTkLabel(txt, text=pack.get("name", pid), font=("Segoe UI", 12, "bold"), text_color=FG_PRIMARY, anchor="w").pack(fill="x")
            sub = f"{pack.get('mc_version', '')} · {pack.get('loader', '').split()[0]}".strip(" ·")
            ctk.CTkLabel(txt, text=sub, font=("Segoe UI", 10), text_color=FG_MUTED, anchor="w").pack(fill="x")

            def _bind(w, p=pack):
                w.bind("<Button-1>", lambda _e, pk=p: self._select_pack(pk, auto_check=True))
                for c in w.winfo_children():
                    _bind(c, p)

            _bind(row, pack)
            self.pack_rows[pid] = (row, indicator)

    def _select_pack(self, pack: dict, auto_check: bool = True):
        if self.busy:
            return
        self.active_pack = pack
        self.remote_manifest = None
        self.settings["selected_pack_id"] = pack["id"]
        self._save_settings()

        accent = pack.get("accent_color", "#eab308")
        for pid, (row, ind) in self.pack_rows.items():
            if pid == pack["id"]:
                row.configure(fg_color=BG_SURFACE)
                ind.configure(fg_color=accent)
            else:
                row.configure(fg_color="transparent")
                ind.configure(fg_color="transparent")

        self.pack_title_lbl.configure(text=pack.get("name", pack["id"]))
        meta_parts = [p for p in [pack.get("mc_version"), pack.get("loader")] if p]
        self.pack_meta_lbl.configure(text=" · ".join(meta_parts))
        self.progress.configure(progress_color=accent)
        self.action_btn.configure(fg_color=accent, hover_color=darken_hex(accent))

        ip = pack.get("server_ip", "").strip()
        if ip:
            self.ip_btn.configure(text=f"{ip}  ⧉")
            self.ip_btn.pack(side="left", padx=(0, 6))
        else:
            self.ip_btn.pack_forget()

        cur_dir = self._get_pack_dir(pack)
        self.dir_link.configure(text=f"Pasta: {shorten_path(cur_dir)}")
        self._render_addons([])
        self._set_notes(pack.get("tagline", ""))

        if auto_check:
            self._check_updates_async()

    def _render_addons(self, addons: list[dict]):
        for ch in self.addons_frame.winfo_children():
            ch.destroy()
        self.addon_vars.clear()
        if not addons:
            return

        pid = self.active_pack["id"] if self.active_pack else "gpr"
        accent = self.active_pack.get("accent_color", "#eab308") if self.active_pack else "#eab308"
        for addon in addons:
            aid = addon.get("id") or addon.get("name", "addon")
            var = ctk.BooleanVar(value=self._get_addon_state(pid, aid))
            self.addon_vars[aid] = var
            row = ctk.CTkFrame(self.addons_frame, fg_color="transparent")
            row.pack(fill="x", pady=2)
            ctk.CTkSwitch(
                row,
                text=addon.get("name", aid),
                variable=var,
                progress_color=accent,
                button_color=FG_PRIMARY,
                font=("Segoe UI", 11),
                text_color=FG_PRIMARY,
                switch_width=36,
                switch_height=18,
                command=lambda p=pid, a=aid, v=var: self._set_addon_state(p, a, v.get()),
            ).pack(side="left")
            if addon.get("description"):
                ctk.CTkLabel(row, text=f" · {addon['description']}", font=("Segoe UI", 11), text_color=FG_MUTED).pack(side="left")

    # ------------------------------------------------------------------
    # Queue & Helpers
    # ------------------------------------------------------------------
    def _log(self, msg: str):
        self.ui_queue.put(("log", msg))

    def _set_notes(self, text: str):
        self.ui_queue.put(("notes", text))

    def _set_progress(self, msg: str, frac: float | None = None):
        self.ui_queue.put(("progress", (msg, frac)))

    def _set_status_line(self, dot_color: str, headline: str, sub: str = ""):
        self.ui_queue.put(("status_line", (dot_color, headline, sub)))

    def _set_busy(self, busy: bool):
        self.busy = busy
        st = "disabled" if busy else "normal"
        self.action_btn.configure(state=st)
        self.check_btn.configure(state=st)
        self.reload_btn.configure(state=st)

    def _poll_queue(self):
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                if kind == "log":
                    self.log_lines.append(payload)
                    if self.log_modal and self.log_modal.winfo_exists():
                        self.log_modal.append_line(payload)
                elif kind == "notes":
                    self.notes_box.configure(state="normal")
                    self.notes_box.delete("1.0", "end")
                    self.notes_box.insert("1.0", payload)
                    self.notes_box.configure(state="disabled")
                elif kind == "progress":
                    msg, frac = payload
                    self.progress_lbl.configure(text=msg)
                    if frac is not None:
                        self.progress.set(max(0.0, min(1.0, frac)))
                elif kind == "status_line":
                    color, head, sub = payload
                    self.status_dot.configure(text_color=color)
                    self.status_headline.configure(text=head)
                    self.status_sub.configure(text=sub)
                elif kind == "addons":
                    self._render_addons(payload)
                elif kind == "catalog":
                    self._apply_catalog(payload, initial=False)
                elif kind == "cta":
                    self.action_btn.configure(text=payload)
                elif kind == "done":
                    self._set_busy(False)
        except queue.Empty:
            pass
        self.after(70, self._poll_queue)

    # ------------------------------------------------------------------
    # Actions & Modals
    # ------------------------------------------------------------------
    def _copy_ip(self):
        if not self.active_pack:
            return
        ip = self.active_pack.get("server_ip", "").strip()
        if not ip:
            return
        self.clipboard_clear()
        self.clipboard_append(ip)
        self.ip_btn.configure(text="IP copiado ✓", text_color=STATUS_OK)
        self.after(1600, lambda s=ip: self.ip_btn.configure(text=f"{s}  ⧉", text_color=FG_SECONDARY))

    def _open_add_pack(self):
        def _added(pack: dict):
            self.settings.setdefault("custom_packs", []).append(pack)
            self.settings["selected_pack_id"] = pack["id"]
            self._save_settings()
            self._apply_catalog(self.catalog, initial=False)
        AddPackDialog(self, _added)

    def _open_log_modal(self):
        if self.log_modal and self.log_modal.winfo_exists():
            self.log_modal.focus()
            return
        self.log_modal = LogModal(self, self.log_lines, lambda: self.log_lines.clear())

    def _open_settings_modal(self):
        if not self.active_pack:
            return
        pack = self.active_pack
        cur_dir = self._get_pack_dir(pack)

        def _save_dir(new_dir: str):
            self.settings.setdefault("pack_dirs", {})[pack["id"]] = new_dir
            self._save_settings()
            self.dir_link.configure(text=f"Pasta: {shorten_path(new_dir)}")
            self._check_updates_async()

        def _open_dir():
            p = pathlib.Path(self._get_pack_dir(pack))
            p.mkdir(parents=True, exist_ok=True)
            os.startfile(str(p))

        def _remove_custom(pid: str):
            self.settings["custom_packs"] = [x for x in self.settings.get("custom_packs", []) if x["id"] != pid]
            self.settings["selected_pack_id"] = "gpr"
            self._save_settings()
            self._apply_catalog(self.catalog, initial=False)

        SettingsModal(self, pack, cur_dir, _save_dir, _open_dir, _remove_custom)

    # ------------------------------------------------------------------
    # Workers
    # ------------------------------------------------------------------
    def _refresh_catalog_async(self):
        if self.busy:
            return
        self._set_busy(True)
        threading.Thread(target=self._refresh_catalog_worker, daemon=True).start()

    def _refresh_catalog_worker(self):
        loaded = None
        for url in CATALOG_URLS:
            try:
                self._log(f"[CATÁLOGO] {url}")
                raw = http_get_bytes(url, timeout=12)
                data = json.loads(raw.decode("utf-8"))
                if isinstance(data, dict) and data.get("modpacks"):
                    loaded = data
                    self._log(f"[OK] Catálogo carregado ({len(data['modpacks'])} pack(s)).")
                    break
            except Exception:
                continue
        if loaded is None:
            loaded = dict(FALLBACK_CATALOG)
            self._log("[INFO] Usando catálogo interno padrão.")
        self.ui_queue.put(("done", None))
        self.ui_queue.put(("catalog", loaded))

    def _version_file(self, pack_dir: pathlib.Path, pack_id: str) -> pathlib.Path:
        return pack_dir / (".gpr_version" if pack_id == "gpr" else f".pack_version_{pack_id}")

    def _get_local_version(self, pack_dir: pathlib.Path, pack_id: str) -> str:
        vf = self._version_file(pack_dir, pack_id)
        return vf.read_text(encoding="utf-8").strip() if vf.exists() else ""

    @staticmethod
    def _parse_ver_tuple(v: str) -> tuple[int, ...]:
        parts = []
        for token in (v or "").lstrip("vV").split("."):
            digits = "".join(ch for ch in token if ch.isdigit())
            parts.append(int(digits) if digits else 0)
        return tuple(parts)

    def _format_cumulative_notes(self, manifest: dict, local_ver: str, remote_ver: str, fallback: str) -> str:
        changelog = manifest.get("changelog") or []
        if not isinstance(changelog, list) or not changelog:
            return (manifest.get("notes") or "").strip() or fallback

        local_t = self._parse_ver_tuple(local_ver) if local_ver else ()
        missing = []
        for entry in changelog:
            if not isinstance(entry, dict):
                continue
            ev = str(entry.get("version", "")).strip()
            en = str(entry.get("notes", "")).strip()
            if not ev or not en:
                continue
            if not local_t or self._parse_ver_tuple(ev) > local_t:
                missing.append(f"• v{ev}\n  {en}")

        if missing:
            return "\n\n".join(missing)
        return (manifest.get("notes") or "").strip() or fallback

    def _check_updates_async(self):
        if self.busy or not self.active_pack:
            return
        self._set_busy(True)
        threading.Thread(target=self._check_updates_worker, daemon=True).start()

    def _check_updates_worker(self):
        try:
            pack = self.active_pack
            if not pack:
                return
            pack_dir = pathlib.Path(self._get_pack_dir(pack))
            local_ver = self._get_local_version(pack_dir, pack["id"])
            manifest_url = pack.get("manifest_url") or f"https://github.com/{pack.get('repo', '')}/releases/latest/download/manifest.json"

            self._set_status_line(STATUS_WARN, "Verificando...", "")
            self._set_progress("Consultando GitHub...", 0.25)
            self._log(f"[CHECK] {pack['name']} -> {manifest_url}")

            raw = http_get_bytes(manifest_url, timeout=20)
            manifest = json.loads(raw.decode("utf-8"))
            self.remote_manifest = manifest

            remote_ver = manifest.get("version", "?")
            notes = self._format_cumulative_notes(manifest, local_ver, remote_ver, pack.get("tagline", "Sem notas de versão."))
            files = manifest.get("files", {})
            self.ui_queue.put(("addons", normalize_addons(manifest)))

            pending = sum(
                1 for rel, h in files.items()
                if (not safe_rel_path(pack_dir, rel).exists()) or (sha256_file(safe_rel_path(pack_dir, rel)) != h)
            )
            to_remove = sum(1 for rel in manifest.get("remove", []) if safe_rel_path(pack_dir, rel).exists())
            has_mods = (pack_dir / "mods").exists() and any((pack_dir / "mods").glob("*.jar"))
            need_full = bool(manifest.get("full_pack_url")) and not has_mods

            self._set_notes(notes)

            if pending == 0 and to_remove == 0 and local_ver == remote_ver and not need_full:
                self._set_status_line(STATUS_OK, f"Atualizado (v{remote_ver})", "Tudo pronto para jogar")
                self._set_progress("Nenhum arquivo pendente", 0.0)
                self.ui_queue.put(("cta", "Verificar"))
                self._log(f"[OK] {pack['name']} atualizado na v{remote_ver}.")
            elif need_full:
                self._set_status_line(STATUS_INFO, f"Pronto para instalar (v{remote_ver})", "Instalação completa")
                self._set_progress("Aguardando instalação", 0.0)
                self.ui_queue.put(("cta", "Instalar"))
                self._log(f"[INSTALL] {pack['name']} v{remote_ver} pronto para instalação.")
            else:
                diff_parts = []
                if pending:
                    diff_parts.append(f"{pending} arquivo(s)")
                if to_remove:
                    diff_parts.append(f"{to_remove} removido(s)")
                sub = " · ".join(diff_parts) if diff_parts else (f"v{local_ver} → v{remote_ver}" if local_ver else "")
                self._set_status_line(STATUS_WARN, f"Atualização v{remote_ver} disponível", sub)
                self._set_progress("Pronto para atualizar", 0.0)
                self.ui_queue.put(("cta", "Atualizar"))
                self._log(f"[UPDATE] v{remote_ver} disponível ({pending} atualizar, {to_remove} remover).")
        except urllib.error.HTTPError as e:
            self._set_status_line(STATUS_ERR, f"Erro HTTP {e.code}", "Release não encontrada no GitHub")
            self._set_progress("Falha na verificação", 0.0)
            self._log(f"[ERRO HTTP {e.code}] {e}")
        except Exception as e:
            self._set_status_line(STATUS_ERR, "Sem conexão", "Verifique sua internet")
            self._set_progress("Falha na verificação", 0.0)
            self._log(f"[ERRO] {e}")
        finally:
            self.ui_queue.put(("done", None))

    def _apply_update_async(self):
        if self.busy or not self.active_pack:
            return
        self._set_busy(True)
        threading.Thread(target=self._apply_update_worker, daemon=True).start()

    def _extract_zip(self, zip_bytes: bytes, dest_dir: pathlib.Path, tag: str) -> int:
        cnt = 0
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                dest = safe_rel_path(dest_dir, info.filename)
                dest.parent.mkdir(parents=True, exist_ok=True)
                content = zf.read(info.filename)
                if dest.exists() and hashlib.sha256(content).hexdigest() == sha256_file(dest):
                    continue
                dest.write_bytes(content)
                cnt += 1
                self._log(f"  + [{tag}] {info.filename}")
        return cnt

    def _apply_update_worker(self):
        try:
            pack = self.active_pack
            if not pack:
                return
            pack_dir = pathlib.Path(self._get_pack_dir(pack))
            pack_dir.mkdir(parents=True, exist_ok=True)

            if not self.remote_manifest:
                self._check_updates_worker()
                if not self.remote_manifest:
                    return

            manifest = self.remote_manifest
            remote_ver = manifest.get("version", "?")
            files = manifest.get("files", {})

            # 1. Full pack (se necessário)
            has_mods = (pack_dir / "mods").exists() and any((pack_dir / "mods").glob("*.jar"))
            full_url = manifest.get("full_pack_url")
            if full_url and not has_mods:
                self._set_status_line(STATUS_INFO, f"Instalando v{remote_ver}...", "")
                self._log(f"[DOWNLOAD] Baixando pack completo v{remote_ver}...")
                full_bytes = http_get_bytes(
                    full_url,
                    progress_cb=lambda d, t: self._set_progress(
                        f"Baixando pack: {d / 1048576:.1f} / {t / 1048576:.1f} MB",
                        0.05 + (d / t) * 0.45,
                    ),
                    timeout=300,
                )
                if manifest.get("full_pack_sha256") and hashlib.sha256(full_bytes).hexdigest() != manifest["full_pack_sha256"]:
                    raise RuntimeError("SHA-256 inválido no pacote completo.")
                self._set_progress("Extraindo pack completo...", 0.52)
                self._extract_zip(full_bytes, pack_dir, "PACK")

            # 2. Patch incremental
            patch_url = manifest.get("patch_url")
            patch_sha = manifest.get("patch_sha256")
            need_patch = any(
                (not safe_rel_path(pack_dir, rel).exists()) or (sha256_file(safe_rel_path(pack_dir, rel)) != h)
                for rel, h in files.items()
            )
            if need_patch and patch_url:
                self._set_status_line(STATUS_WARN, f"Atualizando para v{remote_ver}...", "")
                self._log(f"[DOWNLOAD] Baixando patch v{remote_ver}...")
                zip_bytes = http_get_bytes(
                    patch_url,
                    progress_cb=lambda d, t: self._set_progress(
                        f"Baixando v{remote_ver}: {d / 1024:.0f} / {t / 1024:.0f} KB",
                        0.55 + (d / t) * 0.25,
                    ),
                    timeout=120,
                )
                if patch_sha and hashlib.sha256(zip_bytes).hexdigest() != patch_sha:
                    raise RuntimeError("SHA-256 inválido no download do patch.")
                self._set_progress("Aplicando arquivos...", 0.84)
                cnt = self._extract_zip(zip_bytes, pack_dir, "PATCH")
                self._log(f"[OK] {cnt} arquivo(s) atualizado(s).")

            # 3. Remoção de obsoletos
            for rel in manifest.get("remove", []):
                target = safe_rel_path(pack_dir, rel)
                if target.exists() and target.is_file():
                    target.unlink()
                    self._log(f"  - [REMOVIDO] {rel}")

            # 4. Addons opcionais
            for addon in normalize_addons(manifest):
                aid = addon.get("id") or addon.get("name", "addon")
                var = self.addon_vars.get(aid)
                if not (var and var.get()):
                    continue
                addon_files = addon.get("files", {})
                need_addon = (not addon_files) or any(
                    (not safe_rel_path(pack_dir, rel).exists()) or (sha256_file(safe_rel_path(pack_dir, rel)) != h)
                    for rel, h in addon_files.items()
                )
                if need_addon:
                    self._set_progress(f"Baixando {addon.get('name', aid)}...", 0.92)
                    a_bytes = http_get_bytes(addon["url"], timeout=120)
                    if addon.get("sha256") and hashlib.sha256(a_bytes).hexdigest() != addon["sha256"]:
                        raise RuntimeError(f"SHA-256 inválido no addon {addon.get('name', aid)}.")
                    self._extract_zip(a_bytes, pack_dir, "ADDON")
                    self._log(f"[OK] Addon '{addon.get('name', aid)}' instalado.")

            self._version_file(pack_dir, pack["id"]).write_text(remote_ver, encoding="utf-8")
            self._set_status_line(STATUS_OK, f"Atualizado (v{remote_ver})", "Pode abrir seu launcher e jogar")
            self._set_progress("Concluído", 1.0)
            self.ui_queue.put(("cta", "Verificar"))
            self._log(f"[OK] {pack['name']} v{remote_ver} sincronizado.")
        except Exception as e:
            self._set_status_line(STATUS_ERR, "Erro ao atualizar", "Veja o Log para detalhes")
            self._set_progress("Falha na atualização", 0.0)
            self._log(f"[ERRO] {e}")
            self.after(0, lambda err=str(e): messagebox.showerror("Erro no Modpack Hub", err))
        finally:
            self.ui_queue.put(("done", None))


if __name__ == "__main__":
    app = GPRHubApp()
    app.mainloop()
