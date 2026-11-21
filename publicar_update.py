"""
publicar_update.py — Script do Admin para gerar uma nova Release do GPR Modpack.
Uso:
    python publicar_update.py --version 1.1.0 --notes "Progressao Apotheosis 12 bosses + RAS + Malum"
Gera a pasta release_output/ com:
  - manifest.json
  - gpr-patch-v1.1.0.zip
  - GPR-Shaders-Addon-Client.zip (se existir na pasta Downloads ou mods/*iris*)
Basta arrastar esses arquivos para uma nova Release no GitHub!
"""

import argparse
import hashlib
import json
import pathlib
import zipfile


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser(description="Gera pacote de atualização para GitHub Releases do GPR Updater.")
    parser.add_argument("--version", required=True, help="Versão da release (ex: 1.0.0 ou 1.1.0)")
    parser.add_argument("--notes", default="", help="Resumo das novidades exibido no Updater")
    parser.add_argument("--config", default="updater_config.json", help="Caminho do updater_config.json")
    args = parser.parse_args()

    here = pathlib.Path(__file__).parent
    cfg = json.loads((here / args.config).read_text(encoding="utf-8-sig"))
    repo = cfg["github_repo"].strip()
    gpr_dir = pathlib.Path(cfg["gpr_local_dir"])
    managed_paths = cfg.get("managed_paths", [])
    remove_files = cfg.get("remove_files", [])

    tag = f"v{args.version.lstrip('v')}"
    out_dir = here / "release_output"
    out_dir.mkdir(exist_ok=True)

    patch_name = f"gpr-patch-{tag}.zip"
    patch_path = out_dir / patch_name
    files_manifest = {}

    with zipfile.ZipFile(patch_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel_entry in managed_paths:
            src = gpr_dir / rel_entry
            if not src.exists():
                print(f"[AVISO] Ignorando caminho inexistente: {src}")
                continue
            if src.is_file():
                arc = rel_entry.replace("\\", "/")
                zf.write(src, arc)
                files_manifest[arc] = sha256_file(src)
            else:
                for f in sorted(src.rglob("*")):
                    if f.is_file():
                        arc = f.relative_to(gpr_dir).as_posix()
                        zf.write(f, arc)
                        files_manifest[arc] = sha256_file(f)

    patch_sha = sha256_file(patch_path)
    print(f"[OK] Criado {patch_path.name} ({patch_path.stat().st_size / 1024:.1f} KB, {len(files_manifest)} arquivos)")

    # Pacote opcional de Shaders (Iris + ComplementaryUnbound)
    optional_shaders = None
    iris_files = list((gpr_dir / "mods").glob("*iris*"))
    shader_files = list((gpr_dir / "shaderpacks").glob("*.zip")) if (gpr_dir / "shaderpacks").exists() else []
    if iris_files:
        shaders_zip_name = "GPR-Shaders-Addon-Client.zip"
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
        optional_shaders = {
            "url": f"https://github.com/{repo}/releases/download/{tag}/{shaders_zip_name}",
            "sha256": sha256_file(shaders_zip_path),
            "files": shader_manifest,
        }
        print(f"[OK] Criado {shaders_zip_name} ({shaders_zip_path.stat().st_size / 1024 / 1024:.2f} MB)")

    manifest = {
        "version": args.version.lstrip("v"),
        "tag": tag,
        "notes": args.notes,
        "patch_url": f"https://github.com/{repo}/releases/download/{tag}/{patch_name}",
        "patch_sha256": patch_sha,
        "files": files_manifest,
        "remove": remove_files,
        "optional_shaders": optional_shaders,
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[OK] Criado {manifest_path}")
    print("\nProximo passo:")
    print(f"  1. Crie uma Release no GitHub (repo: {repo}) com a tag: {tag}")
    print(f"  2. Suba TODOS os arquivos da pasta: {out_dir}")
    print("  3. Publique a Release! Todos os jogadores receberao ao clicar em ATUALIZAR.")


if __name__ == "__main__":
    main()
