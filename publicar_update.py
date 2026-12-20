"""
publicar_update.py — Script do Admin para gerar Releases multi-modpack do GPR Modpack Hub.

Uso:
    python publicar_update.py --pack gpr --version 1.0.1 --notes "Correcoes e novos ajustes"
    python publicar_update.py --pack outro-pack --version 1.0.0 --notes "Lancamento" --full-zip "C:/caminho/pack-completo.zip"

Gera:
  - release_output/<pack>/manifest.json (ou release_output/manifest.json para o pack principal)
  - release_output/<pack>/<pack>-patch-vX.Y.Z.zip
  - catalog.json atualizado na raiz (basta dar git push para aparecer para todos os jogadores!)
"""

import argparse
import hashlib
import json
import pathlib
import shutil
import zipfile


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def rebuild_catalog(here: pathlib.Path, cfg: dict, updater_version: str = "2.0.0"):
    cat_repo = cfg.get("catalog_repo", "ValdVdC/gpr-modpack-updates").strip()
    modpacks = []
    for pid, pcfg in cfg.get("packs", {}).items():
        repo = pcfg.get("github_repo", cat_repo).strip()
        manifest_url = pcfg.get("manifest_url") or f"https://github.com/{repo}/releases/latest/download/manifest.json"
        modpacks.append({
            "id": pid,
            "name": pcfg.get("name", pid.upper()),
            "tagline": pcfg.get("tagline", ""),
            "mc_version": pcfg.get("mc_version", "1.21.1"),
            "loader": pcfg.get("loader", "NeoForge"),
            "server_ip": pcfg.get("server_ip", ""),
            "accent_color": pcfg.get("accent_color", "#e5a93c"),
            "badge": pcfg.get("badge", ""),
            "repo": repo,
            "manifest_url": manifest_url,
            "default_folder": pcfg.get("default_folder", pid.upper()),
        })
    catalog = {
        "hub_name": cfg.get("hub_name", "Modpack Hub"),
        "updater_version": updater_version,
        "updater_download_url": f"https://github.com/{cat_repo}/releases/latest/download/Modpack-Hub.exe",
        "modpacks": modpacks,
    }
    cat_path = here / "catalog.json"
    cat_path.write_text(json.dumps(catalog, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[OK] Atualizado {cat_path} ({len(modpacks)} modpack(s))")


def main():
    parser = argparse.ArgumentParser(description="Gera pacote de atualização para GitHub Releases do Modpack Hub.")
    parser.add_argument("--pack", default="cursed", help="ID do modpack em updater_config.json (padrão: cursed)")
    parser.add_argument("--version", required=True, help="Versão da release (ex: 1.0.1)")
    parser.add_argument("--notes", default="", help="Resumo das novidades exibido no Hub")
    parser.add_argument("--full-zip", default="", help="Opcional: caminho de um .zip com o modpack completo para novas instalações")
    parser.add_argument("--config", default="updater_config.json", help="Caminho do updater_config.json")
    args = parser.parse_args()

    here = pathlib.Path(__file__).parent
    cfg = json.loads((here / args.config).read_text(encoding="utf-8-sig"))
    packs = cfg.get("packs", {})
    if args.pack not in packs:
        raise SystemExit(f"[ERRO] Pack '{args.pack}' não encontrado em {args.config}. Disponíveis: {list(packs.keys())}")

    pcfg = packs[args.pack]
    repo = pcfg["github_repo"].strip()
    local_dir = pathlib.Path(pcfg["local_dir"])
    overlay_dir = pathlib.Path(pcfg["overlay_dir"]) if pcfg.get("overlay_dir") else None
    managed_paths = pcfg.get("managed_paths", [])
    remove_files = pcfg.get("remove_files", [])

    def resolve_src(rel_entry: str) -> pathlib.Path:
        """Arquivos em overlay_dir (staging da proxima versao) tem prioridade sobre a pasta ativa."""
        if overlay_dir is not None:
            cand = overlay_dir / rel_entry
            if cand.exists():
                return cand
        return local_dir / rel_entry

    tag = f"v{args.version.lstrip('v')}"
    out_dir = here / "release_output"
    out_dir.mkdir(exist_ok=True)

    patch_name = f"{args.pack}-patch-{tag}.zip"
    patch_path = out_dir / patch_name
    files_manifest = {}

    with zipfile.ZipFile(patch_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel_entry in managed_paths:
            src = resolve_src(rel_entry)
            if not src.exists():
                print(f"[AVISO] Ignorando caminho inexistente: {src}")
                continue
            if src.is_file():
                arc = rel_entry.replace("\\", "/")
                zf.write(src, arc)
                files_manifest[arc] = sha256_file(src)
            else:
                base_root = overlay_dir if (overlay_dir and (src == overlay_dir or overlay_dir in src.parents)) else local_dir
                for f in sorted(src.rglob("*")):
                    if f.is_file():
                        arc = f.relative_to(base_root).as_posix()
                        zf.write(f, arc)
                        files_manifest[arc] = sha256_file(f)

    patch_sha = sha256_file(patch_path)
    print(f"[OK] Criado {patch_path.name} ({patch_path.stat().st_size / 1024:.1f} KB, {len(files_manifest)} arquivos)")

    optional_addons = []
    iris_files = list((local_dir / "mods").glob("*iris*")) if (local_dir / "mods").exists() else []
    shader_files = list((local_dir / "shaderpacks").glob("*.zip")) if (local_dir / "shaderpacks").exists() else []
    if iris_files:
        shaders_zip_name = f"{args.pack.upper()}-Shaders-Addon-Client.zip"
        shaders_zip_path = out_dir / shaders_zip_name
        shader_manifest = {}
        with zipfile.ZipFile(shaders_zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for f in iris_files:
                arc = f"mods/{f.name.replace('.deactivation', '')}"
                zf.write(f, arc)
                shader_manifest[arc] = sha256_file(f)
            for s in shader_files:
                arc = f"shaderpacks/{s.name}"
                zf.write(s, arc)
                shader_manifest[arc] = sha256_file(s)
        optional_addons.append({
            "id": "shaders",
            "name": "Shaders Opcionais (Iris + ComplementaryUnbound)",
            "description": "Iluminação e água avançadas — recomendado para PC médio/forte",
            "url": f"https://github.com/{repo}/releases/download/{tag}/{shaders_zip_name}",
            "sha256": sha256_file(shaders_zip_path),
            "files": shader_manifest,
        })
        print(f"[OK] Criado {shaders_zip_name} ({shaders_zip_path.stat().st_size / 1048576:.2f} MB)")

    manifest = {
        "pack_id": args.pack,
        "version": args.version.lstrip("v"),
        "tag": tag,
        "notes": args.notes,
        "patch_url": f"https://github.com/{repo}/releases/download/{tag}/{patch_name}",
        "patch_sha256": patch_sha,
        "files": files_manifest,
        "remove": remove_files,
        "optional_addons": optional_addons,
    }

    if args.full_zip:
        fz = pathlib.Path(args.full_zip)
        if not fz.exists():
            raise SystemExit(f"[ERRO] --full-zip não encontrado: {fz}")
        dest_fz = out_dir / fz.name
        if fz.resolve() != dest_fz.resolve():
            shutil.copy2(fz, dest_fz)
        manifest["full_pack_url"] = f"https://github.com/{repo}/releases/download/{tag}/{fz.name}"
        manifest["full_pack_sha256"] = sha256_file(dest_fz)
        print(f"[OK] Anexado pack completo: {fz.name}")

    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[OK] Criado {manifest_path}")

    rebuild_catalog(here, cfg)

    print("\nPróximo passo:")
    print(f"  1. Crie/publique a Release {tag} no GitHub ({repo}) com os arquivos de: {out_dir}")
    print("  2. Dê git push no catalog.json se adicionou/editou algum modpack!")


if __name__ == "__main__":
    main()
