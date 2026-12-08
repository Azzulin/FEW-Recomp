# Fire Emblem Warriors — fatos medidos no dump

Fonte de verdade sobre o jogo. Tudo aqui foi medido no dump do próprio dono (`Game Files/`, ignorado pelo git) com
`tools/inspect_dump.py` e `tools/module_census.py`. Nada de chave, código ou asset do jogo entra neste arquivo.

## Alvo

| Item | Valor |
|---|---|
| Jogo | Fire Emblem Warriors (US) |
| Base | `0100F15003E64000` v0, SDK 1.6.0, keygen 3 |
| Update | `0100F15003E64800` v327680 = **1.5.0**, SDK **3.7.0**, keygen 4 |
| DLC (AddOnContent, tipo `publicdata`) | `…65001` Lucina's Bridal Costume v0 · `…65002` Fates Pack v131072 · `…65003` Shadow Dragon Pack v65536 · `…65004` Awakening Pack v65536 · `…65005` Japanese-Voice Pack v0 |
| Engine | Koei Tecmo **KTGL** sobre NVN (mesma família do Hyrule Warriors DE) |
| Projeto interno do `main` | `c:\Troop\Program\Output\NX64\Release\Troop.nss` (HWDE: `Swim.nss`) |
| Idiomas (NACP) | en-US, en-GB, fr, de, es-419, es, it, fr-CA |
| Save (NACP) | `user_account_save_size` 0x400000 |

## Por que o código vem do update

O update 1.5.0 foi recompilado num SDK novo e **troca o conjunto de módulos inteiro**:

| | Base v0 | Update 1.5.0 | HWDE (referência, já roda no HWDER) |
|---|---|---|---|
| SDK | 1.6.0 | 3.7.0 | 3.5.1 |
| Módulos | rtld, main, subsdk0 `glslc`, subsdk1 `libcurl`, subsdk2 `multimedia`, subsdk3 `nvn`, subsdk4 `nnDisplay`, sdk | rtld, main, subsdk0 `glslc`, subsdk1 `multimedia`, sdk (`nnSdk` com NVN e libz dentro) | igual ao update |
| Texto (código) | 24,8 MB | 27,4 MB (6,84 M instruções) | 21,1 MB |
| SVCs distintos | 104 | 106 | 106 (mesmo conjunto) |
| Fim dos módulos | 0x1003800000 | 0x1003600000 | — |

Consequência: recompilamos **só o ExeFS do update**; a base entra apenas com o RomFS, corrigido pelo patch BKTR do
update. `tools/game_update.py` desempacota o ExeFS inteiro do update e o runtime (`fs/nsp.cpp read_exefs`) não cai
para módulos da base quando há update.

### Módulos do update 1.5.0

| Módulo | Base | Texto | Build ID (16 bytes) | SHA-256 |
|---|---|---|---|---|
| rtld | 0xFFFE00000 | 6 048 | ca0198cc95cefec5f60e539d9926a79a | e6e39e21…af76091 |
| main | 0x1000000000 | 12 612 928 | 1953770037acc52a4e28bf7aa5968c03 | 735833f0…2dab1ea4ad |
| subsdk0 (glslc) | 0x1001400000 | 7 603 892 | 30fe832b279d4b7c7b63023c995db787 | de261338…f512ce87 |
| subsdk1 (multimedia) | 0x1002200000 | 3 098 036 | 434bc9467960230aee33c2fad7940cc1 | 7935ed35…7a244737 |
| sdk (nnSdk) | 0x1002A00000 | 4 058 360 | 4fea41dd7345eca3a4ce829c398227a4 | 4d269e54…551b5bd4 |

Hashes completos em `tools/supported_games.json`.

Imports do `main` (1.5.0) por namespace: nn::audio 85, nn::os 51, nn::fs 22, nn::hid 18, nn::util 14, nn::nfp 14,
nn::vi 8, nn::mem 7, nn::oe 6, movie 15, nn::time 4, nn::crypto 3, nn::web 3, nn::account 3, nn::aoc 2,
nn::settings 2, nn::ec 1, `nv::InitializeGraphics`, `nv::SetGraphicsAllocator`.

## RomFS

- Base: 6 440 arquivos, 13,02 GiB. Maiores pastas: `nx/movie/eng` (36 `.mp4` H.264, 2,8 GiB), `nx/stage/model`
  (2,5 GiB), `nx/action/model`, `nx/voice/eng`, `nx/sound/bgm` (um `.g1l` de 1 GiB), `nx/shader` (81 `.spkg`).
  Formatos: `.gz` (4 683), `.bin`, `.g1l` (áudio), `.g1t` (textura), `.arc`, `.spkg` (shaders).
- Update: RomFS final de 14 115 004 508 bytes por tabela indireta (565 trechos), patch de 280 MB.
- DLCs: cada uma é um RomFS próprio (`nx/action/model`, `nx/voice/eng` + `jpn`, `nx/sound/bgm`, `common/talkEvent` …).
  O Japanese-Voice Pack traz `nx/voice/jpn` (1,5 GiB) e um BGM próprio.

## Vídeos

`nx/movie/eng/*.mp4` (`tools/movie_info.py`): H.264 High@4.1, 1920×1088, 30 fps, POC tipo 0
(`log2_max_poc_lsb_minus4` 1), `log2_max_frame_num_minus4` 0, `max_num_ref_frames` 2, quadros B
(`max_num_reorder_frames` 1), CABAC, predição ponderada (`weighted_pred` 1, `weighted_bipred_idc` 2),
`num_ref_idx_l0/l1` 2/1, transform 8×8, `chroma_qp_index_offset` −4, **um único IDR por vídeo**.
O bloco de parâmetros do NVDEC traz `num_ref_idx_*_default_active_minus1` (1 e 0 aqui).

## Execução (medido)

- Entrada extra necessária: `glslc+0x6c3ff4` (`0x1001ac3ff4`), a mesma do HWDE no mesmo `glslc`.
- **O jogo compila shaders em execução:** o `main` importa `glslcCompile` (GLSLC 13.0.0 build 2, o `subsdk0`) e traz 7 textos
  GLSL simples da KTGL (2D colorido/texturizado) no `.rodata`: o vértice em +0x11913f0 e os fragmentos em +0xda61ac,
  +0x11915e3, +0x1191652, +0x1191786, +0x11918c0 e +0x11919a7. O código Maxwell deles não está em nenhum arquivo do
  dump (2026-12-02; 6 dos 7 vistos na batalha longa, ver [estudo-shaders.md](estudo-shaders.md)).
- O jogo monta as cinco DLCs no boot com `fsp-srv OpenDataStorageByDataId(storage 0, data id = título da DLC)`.
- Save: `save/0100F15003E64000/<usuário>/system` (496 bytes) logo após "Creating new save data".
- Batalha do prólogo: 1.000–1.300 draws por quadro, 2 dispatches, 30 fps pedidos pelo jogo.
- O pós-processamento lê profundidade/G-buffer com `TLDS` (sem ele, a cena inteira vira neblina).
- Batalha: o jogo pede 30 Hz (`limiter` ~32,6 ms por quadro) com a thread da GPU ocupada 6–7 ms por quadro.
- Primeira sessão com cache frio: compilações síncronas de pipeline de 100–330 ms quando surgem efeitos novos;
  `skipped_draws` 486 em ~30 s de batalha.
- **Partículas da batalha por draw indireto**: shaders de cálculo de culling e "append" (`LDG`/`STG`/`RED`/`ATOM`,
  `ATOMS` com `S2R SR_LTMASK`) escrevem os argumentos; o NVN chama a **macro 3D 25** (`topologia 7 = quads,
  contagem, instâncias, primeiro vértice, instância base`) e entrega os 4 últimos parâmetros por uma entrada do
  GPFIFO que aponta para o buffer de argumentos (a entrada anterior termina no cabeçalho do método `0xe33`).
  Detalhes e correção em [handover.md](handover.md#travamento-na-batalha-resolvido).
- **Storage buffers em compute**: descritores no `c0` a partir de **0x310**, 16 bytes cada (`endereço baixo,
  endereço alto, tamanho, 0`). Ex.: descritor 1 (`c0[0x320]`) é um contador de 4 bytes; o 0 chega a 0x403f80 bytes.
- Batalha com partículas: **~450–800 despachos de compute por quadro**, com um `WaitForIdle` do 3D entre eles.
- Shaders da batalha do prólogo (dump de 2026-11-14): 170 programas (98 de fragmento, 57 de vértice, 15 de
  cálculo). Os três de cálculo grandes das partículas têm 389–588 blocos (pilha CRS resolvida), 4–30 laços.
- Há shaders com `SUST` (escrita em imagem, ainda no-op). Em 2x a composição cobre só o quadrante superior
  esquerdo, a forma típica de compute com grade em tamanho nativo (diagnóstico provável, não confirmado).

## Modos de exibição e taxa de quadros

Lido no código do `main` 1.5.0 com `tools/gxref.py` (2026-11-14); nomes em `tools/recomp/symbols.txt`. O FEW tem
na própria opção do jogo os modos **Qualidade** (1080p, 30 fps na batalha) e **Desempenho** (60 fps).

- `Display_SetMode` (`0x10008b7f1c`, `sys, modo`): grava o modo 0–5 em `sys+0x9cb4` e um id de configuração em
  `sys+0x44` (modo 0→0, 1→3, 2→5, 3→7, 4→8, 5→9). Chamada **todo quadro** pela escolha do modo (portátil → 2; na
  TV → 0 ou 1 conforme a opção Desempenho) e, nas cutscenes em tempo real (byte `sys+0xa6b2` ligado), o próprio
  jogo volta o modo 1 para 0 (30 Hz) no meio do quadro.
- `Display_GetSize`: saída 1920×1080 nos modos 0, 1, 3, 4; 1280×720 nos modos 2 e 5.
- `Display_GetPresentInterval`: modos 1 e 4 → intervalo 1 (60 Hz) sempre; os outros → 2 (30 Hz) quando a cena tem
  conteúdo (batalha), 1 nos menus. Duas flags globais forçam 2 na função por quadro (`0x10009e45b4`): uma é cópia do
  byte `sys+0xa6b2` (cutscene em tempo real), a outra fica em `0x100137f9d3`. Todo quadro o jogo grava o intervalo
  (`g_PresentInterval`) e `60/intervalo` (`g_FrameRate`). **Correção de 06/12:** nada no `main` lê o `g_FrameRate` de
  volta (único acesso ao slot da GOT `0x10013074a8` é a própria escrita); o passo da lógica vem de `g_TargetFps`
  (seção abaixo).
- O intervalo chega ao NVN por `Display_Apply` → `GfxDevice_SetPresentInterval` (`dev+0x2adc`) →
  `GfxWindow_Present` → `nvnWindowSetPresentInterval` (ponteiro no GOT `0x1001309980`).
- Resolução dinâmica (`DynRes_Update`): passeia o id de configuração dentro do grupo do modo (ids 0–2: 1080p e
  degraus menores; 3–4: 1280×720 e 1120×630; 5–6 portátil; 7–9 fixos), pelo "tempo de GPU" que lê em relatórios de
  timestamp. Tabelas: grupo `0x1000dae718` = `[0,0,0,3,3,5,5,7,8,9]`, degraus `0x1000dae740` (pares baixo/cima).
  No recomp esses timestamps saem quando a thread de comandos chega a eles, então o "tempo de GPU" inclui a latência
  dela e a imagem cai para o menor degrau com a GPU ociosa.
- `Display_ModelDrawDistance`: 1500 unidades no modo 1, 2000 nos outros (distância de desenho de personagens).
- `Display_IsQualityMode` (modos 0, 2, 3, 5): só muda limiares da resolução dinâmica (média de 30 ou 60 quadros).
- O runtime se apresenta como console na TV (`service/applet.cpp`), então um save novo roda no modo 0.

## Relógio da lógica (lido em 06/12)

Lido no `main` 1.5.0 com `tools/gxref.py` e uma busca de cargas pela GOT que tolera instruções intercaladas (o
`gxref addr` não acha nem a escrita do `g_FrameRate`). Nomes em `tools/recomp/symbols.txt`.

- **Passo da lógica.** No laço principal (`0x10009e4f38`), a cada volta: `passo = (1 / g_TargetFps) × escala`,
  gravado em `sys+0x9cb0`, e logo depois `0x10009e42d0` → `Display_SetMode` (chamada **uma vez por passo**, só desse
  lugar). `g_TargetFps` (`0x10012bbcc0`) é f32 60,0, gravado uma vez no boot (`0x10009e3540`); a escala
  (`0x10012bbcc8`) é 1,0 e nada a escreve. A função por quadro soma o passo do lado da lógica no do desenho
  (`0x10009e453c`), e zera depois de desenhar (`0x10008ba334`).
- **Quem mais usa `g_TargetFps`:** a espera por quadro (`1000/g_TargetFps` ms, `0x10009e45d4`), uma conversão de taxa
  por segundo para por quadro (`0x10008c12fc`) e o limitador do próprio jogo. **Não serve para mudar a taxa:** com
  `g_TargetFps = 40` (primeira versão do modo 40, 06/12) o passo seguiu, mas no Deck o dono viu o jogo inteiro em
  câmera lenta: boa parte da lógica anda por passo, não pelo tempo do passo.
- **A lógica roda sempre 60 passos por segundo; o desenho pula passos no intervalo 2.** Medido no PC (06/12): no modo
  Qualidade, batalha a 30 fps (33,3 ms) com 59,9 passos/s; e com o apresentador liberando os quadros de intervalo 2 a
  cada 25 ms (`HWDER_FPS=80`), 25,0 ms por quadro com os mesmos 59,9 passos/s. No intervalo 1 o jogo desenha todo
  passo e espera a tela (limitador da Steam a 30 → metade da velocidade, 18/11). O modo 40 usa isso: intervalo 2 em
  tudo (gancho em `Display_GetPresentInterval`) e quadros a cada 25 ms.
- **`Game_FrameLimiter` (`0x1000a5755c`)**, no fim de cada passo (`0x10009e4580`): `GetSystemTick` e
  `nn::os::YieldThread` em laço até passar `60/(int)g_TargetFps` períodos de 1/59,94 s (constante f64 em
  `0x1000d16d10`) desde a última volta (16,68 ms a 60; com 40, a divisão inteira dá 1 e continua 16,68 ms). Globais:
  último tick `0x100137f9c8`, frequência `0x100137f9b8`. No runtime o `YieldThread` volta na hora: o laço ocupava um
  núcleo pelo resto de cada passo. O gancho (`few_frame_clock.cpp`) dorme até perto do prazo.
- **Cutscene em tempo real:** o byte `sys+0xa6b2` liga e desliga a cada passo, e a contagem de passos lê ~120 por
  segundo (2x), também com as configurações do próprio jogo: o laço roda dois passos por quadro ali.

## Comparação com a versão japonesa v0 (dump descartado)

O primeiro dump era o japonês `0100EAE003A5A000` v0: mesmos 8 módulos da base US, SDK 1.6.0, RomFS só com pastas
`jpn`. Foi trocado pelo US + update + DLC; nada derivado dele ficou no disco.

**Versão japonesa aceita desde 2026-11-26 (issue #1), sem teste.** IDs informados na issue: base `0100EAE003A5A000`,
update `0100EAE003A5A800` v327680 (o mesmo 1.5.0), DLCs `0100EAE003A5B001`…`B005`. A região sai do ticket do
update (`game_update.py`, `region` no `update.json`); o `gen_main.py` grava `HW_GAME_REGION` no
`generated/sources.cmake` e o CMake define `HW_GAME_REGION_JP` só no executável (`game_profile.h`: IDs e idioma
`ja`). O `game_update.py` compara os módulos com `supported_games.json` e imprime `update: code identical…` ou
`…differs…`.

**O `main` do update japonês é outro build** (capturas do testador na issue #1, 2026-11-27): os outros quatro
módulos têm as mesmas faixas de texto do US, mas o `main` tem 20585 funções contra 20587 do US, 20268 FDEs contra
20270, e o texto termina em `0x1000c06fe8`, não em `…c07540` (0x558 bytes a menos). O build parava em
`symbols.txt: Display_SetMode 0x10008b7f1c is not a recompiled function start`. Desde então o `gen_main` acha cada
símbolo nomeado pela assinatura em `tools/recomp/symbols.sig` (`symbol_sigs.py`: só hashes e tamanhos) e deixa de
fora, com aviso, o que não achar, inclusive o gancho. Os globais `g_PresentInterval`/`g_FrameRate` são achados
pela referência a `…12bbcd0` (deslocamentos −4 e −0xc), que vem de uma função de corpo único.
