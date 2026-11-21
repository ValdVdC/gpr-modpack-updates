"""
GPR Modpack Updater — Atualizador unificado (Original e Pirata) via GitHub Releases.
Sincroniza apenas arquivos alterados (mods, config, kubejs, traduções) na pasta da instância GPR.
"""

import hashlib
import json
import os
import pathlib
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import urllib.error
import urllib.request
import zipfile

# ==============================================================================
# CONFIGURAÇÃO DO REPOSITÓRIO GITHUB (edite aqui antes de gerar o .exe!)
# Exemplo: "joaosilva/gpr-modpack-updates"
# ==============================================================================
DEFAULT_GITHUB_REPO = "ValdVdC/gpr-modpack-updates"
APP_VERSION = "1.0.0"

# Cores do tema escuro GPR
BG_DARK = "#0f111a"
BG_CARD = "#171a26"
BG_INPUT = "#1f2333"
FG_TEXT = "#e6e9f2"
FG_MUTED = "#9aa3b8"
ACCENT_GOLD = "#e5a93c"
ACCENT_GOLD_HOVER = "#f0bc59"
ACCENT_GREEN = "#4ade80"
ACCENT_RED = "#f87171"


def get_app_data_config_path() -> pathlib.Path:
    appdata = os.environ.get("APPDATA") or str(pathlib.Path.home())
    cfg_dir = pathlib.Path(appdata) / "GPR-Updater"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    return cfg_dir / "settings.json"


def guess_default_gpr_dir() -> str:
    appdata = os.environ.get("APPDATA")
    if appdata:
        candidates = [
            pathlib.Path(appdata) / ".minecraft" / "versions" / "GPR",
            pathlib.Path(appdata) / ".tlauncher" / "legacy" / "Minecraft" / "game" / "versions" / "GPR",
            pathlib.Path(appdata) / ".minecraft",
        ]
        for c in candidates:
            if c.exists():
                return str(c)
        return str(candidates[0])
    return str(pathlib.Path.home())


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
        raise ValueError(f"Caminho invalido/inseguro no manifesto: {rel}")
    return target


def http_get_bytes(url: str, progress_cb=None, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": f"GPR-Updater/{APP_VERSION}"})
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


class GPRUpdaterApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title(f"GPR Modpack Updater v{APP_VERSION}")
        self.root.geometry("680x540")
        self.root.minsize(640, 500)
        self.root.configure(bg=BG_DARK)

        self.log_queue: queue.Queue = queue.Queue()
        self.busy = False
        self.remote_manifest = None

        self.settings = self._load_settings()
        self.repo_var = tk.StringVar(value=self.settings.get("github_repo", DEFAULT_GITHUB_REPO))
        self.dir_var = tk.StringVar(value=self.settings.get("gpr_dir", guess_default_gpr_dir()))
        self.shaders_var = tk.BooleanVar(value=bool(self.settings.get("install_shaders", False)))

        self._build_ui()
        self.root.after(100, self._poll_queue)
        self.root.after(300, self._check_updates_async)

    def _load_settings(self) -> dict:
        cfg = get_app_data_config_path()
        if cfg.exists():
            try:
                return json.loads(cfg.read_text(encoding="utf-8"))
            except Exception:
                pass
        # Tambem tenta ler repo local se houver updater_config.json ao lado do .exe
        local_cfg = pathlib.Path(sys.executable if getattr(sys, "frozen", False) else __file__).parent / "updater_config.json"
        if local_cfg.exists():
            try:
                d = json.loads(local_cfg.read_text(encoding="utf-8"))
                return {"github_repo": d.get("github_repo", DEFAULT_GITHUB_REPO)}
            except Exception:
                pass
        return {}

    def _save_settings(self):
        cfg = get_app_data_config_path()
        data = {
            "github_repo": self.repo_var.get().strip(),
            "gpr_dir": self.dir_var.get().strip(),
            "install_shaders": self.shaders_var.get(),
        }
        try:
            cfg.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    def _build_ui(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Gold.Horizontal.TProgressbar",
            troughcolor=BG_INPUT,
            background=ACCENT_GOLD,
            bordercolor=BG_INPUT,
            lightcolor=ACCENT_GOLD,
            darkcolor=ACCENT_GOLD,
            thickness=10,
        )

        # Header
        header = tk.Frame(self.root, bg=BG_DARK, padx=20, pady=14)
        header.pack(fill="x")
        tk.Label(
            header, text="GPR MODPACK UPDATER", font=("Segoe UI", 18, "bold"),
            fg=ACCENT_GOLD, bg=BG_DARK
        ).pack(anchor="w")
        tk.Label(
            header, text="Atualização automática de mods, configs e traduções (funciona com Original e Pirata)",
            font=("Segoe UI", 9), fg=FG_MUTED, bg=BG_DARK
        ).pack(anchor="w", pady=(2, 0))

        # Card de pasta e versão
        card = tk.Frame(self.root, bg=BG_CARD, padx=16, pady=14, highlightbackground="#252a3d", highlightthickness=1)
        card.pack(fill="x", padx=20, pady=(0, 12))

        tk.Label(card, text="Pasta da instância GPR (onde ficam mods/ e config/):", font=("Segoe UI", 9, "bold"), fg=FG_TEXT, bg=BG_CARD).pack(anchor="w")
        dir_row = tk.Frame(card, bg=BG_CARD)
        dir_row.pack(fill="x", pady=(6, 10))

        self.dir_entry = tk.Entry(
            dir_row, textvariable=self.dir_var, font=("Consolas", 9),
            bg=BG_INPUT, fg=FG_TEXT, insertbackground=FG_TEXT, relief="flat", bd=6
        )
        self.dir_entry.pack(side="left", fill="x", expand=True)

        tk.Button(
            dir_row, text="Escolher...", command=self._browse_dir,
            font=("Segoe UI", 9, "bold"), bg="#282e45", fg=FG_TEXT,
            activebackground="#343c59", activeforeground=FG_TEXT, relief="flat", padx=12, pady=5, cursor="hand2"
        ).pack(side="left", padx=(8, 0))

        # Status de versão
        info_row = tk.Frame(card, bg=BG_CARD)
        info_row.pack(fill="x", pady=(2, 6))
        self.version_label = tk.Label(
            info_row, text="Versão instalada: verificando...", font=("Segoe UI", 9, "bold"),
            fg=ACCENT_GOLD, bg=BG_CARD
        )
        self.version_label.pack(side="left")

        self.shaders_chk = tk.Checkbutton(
            card, text="Incluir Shaders opcionais (Iris + ComplementaryUnbound — requer PC médio/forte)",
            variable=self.shaders_var, command=self._save_settings,
            font=("Segoe UI", 9), fg=FG_TEXT, bg=BG_CARD, selectcolor=BG_INPUT,
            activebackground=BG_CARD, activeforeground=FG_TEXT, cursor="hand2"
        )
        self.shaders_chk.pack(anchor="w", pady=(4, 0))

        # Botões
        btn_row = tk.Frame(self.root, bg=BG_DARK, padx=20)
        btn_row.pack(fill="x", pady=(0, 10))

        self.update_btn = tk.Button(
            btn_row, text="ATUALIZAR MODPACK", command=self._apply_update_async,
            font=("Segoe UI", 11, "bold"), bg=ACCENT_GOLD, fg="#11131c",
            activebackground=ACCENT_GOLD_HOVER, activeforeground="#11131c",
            relief="flat", padx=20, pady=9, cursor="hand2"
        )
        self.update_btn.pack(side="left")

        self.check_btn = tk.Button(
            btn_row, text="Verificar novamente", command=self._check_updates_async,
            font=("Segoe UI", 9), bg="#23283b", fg=FG_TEXT,
            activebackground="#2f364f", activeforeground=FG_TEXT,
            relief="flat", padx=14, pady=9, cursor="hand2"
        )
        self.check_btn.pack(side="left", padx=(10, 0))

        # Progresso
        prog_frame = tk.Frame(self.root, bg=BG_DARK, padx=20)
        prog_frame.pack(fill="x", pady=(0, 8))
        self.status_label = tk.Label(prog_frame, text="Pronto.", font=("Segoe UI", 9), fg=FG_MUTED, bg=BG_DARK)
        self.status_label.pack(anchor="w", pady=(0, 4))
        self.progress = ttk.Progressbar(prog_frame, style="Gold.Horizontal.TProgressbar", mode="determinate", maximum=100)
        self.progress.pack(fill="x")

        # Log
        log_frame = tk.Frame(self.root, bg=BG_CARD, padx=10, pady=10, highlightbackground="#252a3d", highlightthickness=1)
        log_frame.pack(fill="both", expand=True, padx=20, pady=(0, 16))
        self.log_text = tk.Text(
            log_frame, font=("Consolas", 9), bg=BG_CARD, fg=FG_TEXT,
            relief="flat", wrap="word", state="disabled"
        )
        scroll = tk.Scrollbar(log_frame, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.log_text.pack(side="left", fill="both", expand=True)

    def _browse_dir(self):
        chosen = filedialog.askdirectory(initialdir=self.dir_var.get() or guess_default_gpr_dir(), title="Selecione a pasta da instância GPR")
        if chosen:
            self.dir_var.set(chosen)
            self._save_settings()
            self._check_updates_async()

    def _log(self, msg: str):
        self.log_queue.put(("log", msg))

    def _set_status(self, msg: str, pct: float = None):
        self.log_queue.put(("status", (msg, pct)))

    def _set_version_text(self, msg: str, color: str = ACCENT_GOLD):
        self.log_queue.put(("version", (msg, color)))

    def _poll_queue(self):
        try:
            while True:
                kind, payload = self.log_queue.get_nowait()
                if kind == "log":
                    self.log_text.configure(state="normal")
                    self.log_text.insert("end", payload + "\n")
                    self.log_text.see("end")
                    self.log_text.configure(state="disabled")
                elif kind == "status":
                    msg, pct = payload
                    self.status_label.configure(text=msg)
                    if pct is not None:
                        self.progress["value"] = pct
                elif kind == "version":
                    msg, color = payload
                    self.version_label.configure(text=msg, fg=color)
                elif kind == "done":
                    self.busy = False
                    self.update_btn.configure(state="normal")
                    self.check_btn.configure(state="normal")
        except queue.Empty:
            pass
        self.root.after(80, self._poll_queue)

    def _get_local_version(self, gpr_dir: pathlib.Path) -> str:
        vf = gpr_dir / ".gpr_version"
        if vf.exists():
            return vf.read_text(encoding="utf-8").strip()
        return "não sincronizada"

    def _check_updates_async(self):
        if self.busy:
            return
        self.busy = True
        self.update_btn.configure(state="disabled")
        self.check_btn.configure(state="disabled")
        threading.Thread(target=self._check_updates_worker, daemon=True).start()

    def _check_updates_worker(self):
        try:
            repo = self.repo_var.get().strip()
            gpr_dir = pathlib.Path(self.dir_var.get().strip())
            local_ver = self._get_local_version(gpr_dir)

            if "SEU_USUARIO" in repo or "/" not in repo:
                self._set_version_text(f"Instalada: {local_ver} | Repositório GitHub não configurado", ACCENT_RED)
                self._log("[AVISO] Configure o repositório GitHub em gpr_updater.py (DEFAULT_GITHUB_REPO) antes de distribuir.")
                self._set_status("Aguardando configuração do repositório.", 0)
                return

            manifest_url = f"https://github.com/{repo}/releases/latest/download/manifest.json"
            self._set_status("Consultando última versão no GitHub...", 20)
            self._log(f"Verificando {manifest_url} ...")

            raw = http_get_bytes(manifest_url, timeout=20)
            manifest = json.loads(raw.decode("utf-8"))
            self.remote_manifest = manifest

            remote_ver = manifest.get("version", "?")
            notes = manifest.get("notes", "")
            files = manifest.get("files", {})

            # Conta quantos arquivos diferem localmente
            pending = 0
            for rel, expected_hash in files.items():
                p = safe_rel_path(gpr_dir, rel)
                if not p.exists() or sha256_file(p) != expected_hash:
                    pending += 1
            to_remove = sum(1 for rel in manifest.get("remove", []) if safe_rel_path(gpr_dir, rel).exists())

            if pending == 0 and to_remove == 0 and local_ver == remote_ver:
                self._set_version_text(f"Atualizado! Versão {remote_ver}", ACCENT_GREEN)
                self._set_status("Seu modpack já está na versão mais recente.", 100)
                self._log(f"[OK] Tudo atualizado na versão {remote_ver}. Pode abrir seu launcher e jogar!")
            else:
                self._set_version_text(f"Instalada: {local_ver}  ->  Disponível: {remote_ver}", ACCENT_GOLD)
                self._set_status(f"Atualização disponível: {pending} arquivo(s) para atualizar, {to_remove} para remover.", 0)
                self._log(f"[UPDATE] Nova versão {remote_ver} disponível! ({pending} arquivo(s) novos/alterados, {to_remove} removidos)")
                if notes:
                    self._log(f"  Novidades: {notes}")
        except urllib.error.HTTPError as e:
            self._set_version_text("Erro ao consultar GitHub", ACCENT_RED)
            self._log(f"[ERRO HTTP {e.code}] Não foi possível baixar manifest.json. Verifique se existe uma Release pública com manifest.json.")
            self._set_status("Falha na verificação.", 0)
        except Exception as e:
            self._set_version_text("Sem conexão ou erro", ACCENT_RED)
            self._log(f"[ERRO] {e}")
            self._set_status("Falha na verificação.", 0)
        finally:
            self.log_queue.put(("done", None))

    def _apply_update_async(self):
        if self.busy:
            return
        self._save_settings()
        self.busy = True
        self.update_btn.configure(state="disabled")
        self.check_btn.configure(state="disabled")
        threading.Thread(target=self._apply_update_worker, daemon=True).start()

    def _apply_update_worker(self):
        try:
            gpr_dir = pathlib.Path(self.dir_var.get().strip())
            if not gpr_dir.exists():
                gpr_dir.mkdir(parents=True, exist_ok=True)

            if not self.remote_manifest:
                self._check_updates_worker()
                if not self.remote_manifest:
                    return

            manifest = self.remote_manifest
            remote_ver = manifest.get("version", "?")
            patch_url = manifest.get("patch_url")
            patch_sha = manifest.get("patch_sha256")
            files = manifest.get("files", {})

            # Verifica se realmente precisa baixar o patch principal
            need_patch = any(
                (not safe_rel_path(gpr_dir, rel).exists()) or (sha256_file(safe_rel_path(gpr_dir, rel)) != h)
                for rel, h in files.items()
            )

            if need_patch and patch_url:
                self._log(f"Baixando pacote de atualização v{remote_ver}...")
                self._set_status(f"Baixando atualização v{remote_ver}...", 10)
                zip_bytes = http_get_bytes(
                    patch_url,
                    progress_cb=lambda d, t: self._set_status(
                        f"Baixando v{remote_ver}: {d / 1024:.0f} KB / {t / 1024:.0f} KB",
                        10 + (d / t) * 55,
                    ),
                    timeout=120,
                )
                if patch_sha:
                    actual = hashlib.sha256(zip_bytes).hexdigest()
                    if actual != patch_sha:
                        raise RuntimeError(f"SHA-256 inválido no download ({actual[:10]} != {patch_sha[:10]})")
                    self._log("[OK] Integridade SHA-256 verificada.")

                self._set_status("Extraindo arquivos atualizados...", 70)
                import io
                updated_count = 0
                with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
                    for info in zf.infolist():
                        if info.is_dir():
                            continue
                        dest = safe_rel_path(gpr_dir, info.filename)
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        content = zf.read(info.filename)
                        if dest.exists() and hashlib.sha256(content).hexdigest() == sha256_file(dest):
                            continue
                        dest.write_bytes(content)
                        updated_count += 1
                        self._log(f"  + Atualizado: {info.filename}")
                self._log(f"[OK] {updated_count} arquivo(s) atualizado(s).")
            else:
                self._log("[OK] Arquivos principais já estão em dia.")

            # Remove arquivos obsoletos listados no manifesto
            removed_count = 0
            for rel in manifest.get("remove", []):
                target = safe_rel_path(gpr_dir, rel)
                if target.exists() and target.is_file():
                    target.unlink()
                    removed_count += 1
                    self._log(f"  - Removido mod/arquivo antigo: {rel}")
            if removed_count:
                self._log(f"[OK] {removed_count} arquivo(s) antigo(s) removido(s).")

            # Shaders opcionais
            opt_shaders = manifest.get("optional_shaders")
            if self.shaders_var.get() and opt_shaders and opt_shaders.get("url"):
                shader_files = opt_shaders.get("files", {})
                need_shaders = any(
                    (not safe_rel_path(gpr_dir, rel).exists()) or (sha256_file(safe_rel_path(gpr_dir, rel)) != h)
                    for rel, h in shader_files.items()
                )
                if need_shaders:
                    self._log("Baixando Shaders opcionais (Iris + ComplementaryUnbound)...")
                    self._set_status("Baixando Shaders opcionais...", 80)
                    s_bytes = http_get_bytes(opt_shaders["url"], timeout=120)
                    if opt_shaders.get("sha256"):
                        if hashlib.sha256(s_bytes).hexdigest() != opt_shaders["sha256"]:
                            raise RuntimeError("SHA-256 inválido no pacote de Shaders.")
                    import io
                    with zipfile.ZipFile(io.BytesIO(s_bytes), "r") as zf:
                        for info in zf.infolist():
                            if info.is_dir():
                                continue
                            dest = safe_rel_path(gpr_dir, info.filename)
                            dest.parent.mkdir(parents=True, exist_ok=True)
                            dest.write_bytes(zf.read(info.filename))
                            self._log(f"  + Shader: {info.filename}")
                    self._log("[OK] Shaders instalados! Ative em Opções -> Gráficos -> Shaders (tecla O).")
                else:
                    self._log("[OK] Shaders opcionais já instalados.")

            (gpr_dir / ".gpr_version").write_text(remote_ver, encoding="utf-8")
            self._set_version_text(f"Atualizado! Versão {remote_ver}", ACCENT_GREEN)
            self._set_status("Atualização concluída com sucesso!", 100)
            self._log("\n=== PRONTO! Pode abrir seu launcher (Original ou Pirata) e jogar! ===")
        except Exception as e:
            self._log(f"[ERRO] Falha durante a atualização: {e}")
            self._set_status("Erro ao atualizar.", 0)
            self.root.after(0, lambda err=str(e): messagebox.showerror("Erro no GPR Updater", err))
        finally:
            self.log_queue.put(("done", None))


if __name__ == "__main__":
    root = tk.Tk()
    app = GPRUpdaterApp(root)
    root.mainloop()
