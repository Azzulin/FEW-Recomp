# Atualizar sem gerar tudo de novo

Desde a v0.6.1, quem já gerou o jogo com a v0.6.0 ou mais nova atualiza em minutos: a versão nova é extraída numa
pasta nova e copia para a pasta antiga **só os arquivos que mudaram**; o build roda lá, com o `generated/`, o
`build/` e o `data/update` que ela já tem. Para o jogador: [GUIDE.md](../GUIDE.md), seção 7.

## Por que funciona

- O código do jogo é a biblioteca `hwder_game` (413 objetos, a maior parte do build); o runtime são ~77. O
  `gen_main.py` só regrava o arquivo `.c` cujo conteúdo mudou, e o Ninja só recompila o que é mais novo que o objeto.
- `tools/update_install.py` compara por conteúdo e copia só o diferente. O arquivo copiado ganha a data de agora
  (sem `copy2`), o igual fica com a dele: o Ninja refaz só o que a mudança toca.
- O `gen_main.py` grava em `generated/.gen-inputs` o SHA-256 de tudo que a tradução lê (o próprio gerador em
  `tools/recomp`, `nso.py`, `game_profile.py`, o ExeFS e o `update.json`, `extra_entries`, ganchos, símbolos e as
  opções). Igual e com os arquivos todos lá, a tradução é pulada (~2,5 min a menos no PC). `--force` traduz assim mesmo.
- `functable.c`, `module_info.c`, `funcs.h` e `sources.cmake` também só são regravados quando mudam (antes eram
  sempre, e o `functable.c` recompilava a cada build).

## O que a cópia faz (`tools/update_install.py`)

| Arquivo | Tratamento |
|---|---|
| da versão (tudo menos o que o build e o jogador fazem) | copiado se o conteúdo difere; o resto fica |
| `build/`, `generated/`, `data/`, `Jogar no PC/`, `FireEmblemWarriors/`, `Game Files/`, `recompdata/`, `dlc/`, `save/`, `*.log`, `prod.keys`, NSPs | nunca copiado, nunca apagado |
| `tools/recomp/extra_entries.txt` | as duas listas juntas (a pasta antiga pode ter achado mais entradas) |
| `third_party/<nome>` | trocado inteiro se qualquer arquivo difere (outro commit fixado), sem sobra do antigo |
| arquivo que a versão nova não tem mais | apagado só se a pasta já tem a lista `.release-files` (gravada a cada atualização); da v0.6.0 para a primeira, sobra, e é inofensivo (o CMake lista as fontes pelo nome) |

Recusa: a mesma pasta; pasta sem `generated/` ou `build/` (nada a reaproveitar); versão antiga mais nova que a nova;
pasta nova sem `RELEASE` (só uma release atualiza). Ao fim deixa `build/.sources-synced` para o `source_state.py`.

## Os três caminhos

- **FEW Recomp Setup** (`tools/build_ui/setup.cpp`): linha **Earlier version**. Ao abrir numa pasta sem jogo gerado,
  procura a pasta lembrada em `%LOCALAPPDATA%\FEW-Recomp\setup.ini` (`game_folder`, gravada a cada build ou
  atualização a partir da v0.6.1) ou a versão mais nova já gerada ao lado (pasta-mãe e avó, até 400 entradas). Com
  uma válida, o botão principal vira **Update the game** (`gerar-few.ps1 -Upgrade`); **Build here instead** volta ao
  build completo. Teste: `FEW_SETUP_UPGRADE=<pasta>` faz como se escolhida; com `FEW_SETUP_AUTOBUILD=1` já começa.
- **`gerar-few.ps1 -Upgrade <pasta>`**: lê base, chaves e DLCs do `Jogar no PC\hwder_settings.ini` de lá (ou
  `-BaseNsp`/`-Keys`/`-DlcDir`); sem `-UpdateNsp`, reaproveita o `data\update` de lá. Depois da cópia, o resto do
  script roda com `$root` na pasta antiga. Não roda sob o RecompLauncher.
- **`build-linux.sh --upgrade <pasta>`** (`tools/linux/few_build.py`): copia e chama o `few_build.py` da pasta
  antiga com `--out`, `--base`, `--keys` do último build (`build/last-build.json`, gravado a partir da v0.6.1; senão
  o `hwder_settings.ini` de `<pasta>/FireEmblemWarriors`), `--reuse-update` e `--no-steam` (o atalho já existe); as
  outras opções passam adiante.

## Extrair por cima (`tools/source_state.py`)

O zip da release grava todo arquivo com a mesma data (01/01/2026). Extraído por cima de uma pasta já gerada, a
fonte nova parece mais velha que o objeto antigo, e o Ninja **não** a recompilava (o GUIDE mandava fazer isso até a
v0.6.0). Agora o `build.py` (modo do jogo) grava em `<build>/source-state.json` o SHA-256 das fontes do runtime
(`runtime/`, `CMakeLists.txt`, `tools/version.cmake`) e, no build seguinte, dá a data de agora a quem mudou de
conteúdo sem ter data nova. Pasta de build sem esse registro (v0.6.0): recompila `runtime/src` uma vez (os headers
do código do jogo ficam, para não refazer a biblioteca), a não ser que o `update_install.py` tenha trazido as fontes
(`build/.sources-synced`).

## Versão e log

`RELEASE` (versão) e `COMMIT` (do `package.py`) entram no executável por `tools/version.cmake`; a primeira linha do
log é `FEW Recomp v0.6.1 (commit …, built …; runtime HWDER v0.3.5)`. O log se chama `few.log` (`HW_LOG_NAME` em
`game_profile.h`; `hwder.log` até a v0.6.0, apagado ao abrir para não ir num relato por engano).
