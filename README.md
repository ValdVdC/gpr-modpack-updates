# GPR Modpack Updater (Original & Pirata)

Atualizador leve e unificado para o **GPR Modpack** hospedado gratuitamente via **GitHub Releases**.
Funciona com qualquer launcher que seus amigos já usem (Minecraft Oficial, TLauncher, SKlauncher, Prism, CurseForge) porque sincroniza direto na pasta da instância `GPR`!

## 1. Configuração única (5 minutos)

1. Crie um repositório **público** no GitHub (ex: `SEU_USUARIO/gpr-modpack-updates`).
2. Abra `updater_config.json` e `gpr_updater.py` e troque `SEU_USUARIO/gpr-modpack-updates` pelo nome do seu repositório.
3. Dê duplo clique em **`build_exe.bat`** — ele gera o executável único **`dist/GPR-Updater.exe`** para você enviar no Discord/WhatsApp para todos os jogadores (só precisa enviar o `.exe` **uma única vez**!).

## 2. Como publicar um update novo (leva 30 segundos)

Sempre que você alterar configs, traduções, KubeJS ou adicionar/remover mods na sua pasta `GPR`:

1. Se adicionou um mod novo, coloque o caminho dele em `managed_paths` no `updater_config.json`.
   Se removeu um mod antigo (ex: `shortstacks-1.2.2.jar`), coloque `"mods/shortstacks-1.2.2.jar"` em `remove_files`.
2. Rode no terminal dentro desta pasta:
   ```bash
   python publicar_update.py --version 1.0.0 --notes "Progressao Apotheosis 12 bosses + RAS + Malum + Precise GUI Scale"
   ```
3. Vá no seu repositório no GitHub → **Releases → Draft a new release**:
   * **Tag:** `v1.0.0` (mesma versão do comando!)
   * Arraste todos os arquivos da pasta **`release_output/`** (`manifest.json`, `gpr-patch-v1.0.0.zip` e `GPR-Shaders-Addon-Client.zip`).
   * Clique em **Publish release**.

## 3. Como os jogadores usam

1. Abrem o **`GPR-Updater.exe`**.
2. Conferem se a pasta `.minecraft/versions/GPR` está certa (ele já detecta sozinho!).
3. Clicam em **`ATUALIZAR MODPACK`** (e opcionalmente marcam a caixinha de Shaders se quiserem Iris + ComplementaryUnbound).
4. Em segundos ele baixa só o que mudou, remove mods antigos e preserva saves/options.txt — depois é só abrir o launcher normal (Original ou Pirata) e jogar!
