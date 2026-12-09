# Zelda Ocarina of Time (Switch 2) no Switch 1: passagem de trabalho

Estado em 2026-12-08, build EVT51 (base estável). Branch local `zelda-support`
(só local, nunca enviada ao GitHub). Esta nota é para quem continua o trabalho
em outra máquina (WSL com acesso direto ao cartão SD).

## Onde está cada coisa (máquina gamehub, 192.168.0.200, usuário arthur)

- Código: worktree `~/.codex/worktrees/zelda/Ounce2NX` (branch `zelda-support`).
  Repositório principal (git dir): `~/Documents/Codex/2026-12-07/ssh-ed25519-aaaac3nzac1lzdi1nte5aaaaiclcok9-fcxh3jldxg2cfv3ddlazd-j3qr3kiuuyscvx/work/Ounce2NX`.
- Perfil do jogo: `games/oot-test` (profile.ini, patches/*.ini).
- Logs puxados do console (fora do git): `work/zelda-console-evt30` … `evt49`
  dentro do worktree (`last.log`, `last-summary.txt`, `atmo/` com relatórios de
  crash do Atmosphère em evt42 e evt43).
- NSP da EVT51: `~/Documents/Codex/2026-12-07/ssh-…/outputs/zelda-test/titles/Zelda-Teste-EVT51.nsp`.
- Build: `docker run --rm -u $(id -u):$(id -g) -v $PWD:/work -w /work devkitpro/devkita64 make -C app FRONT=game -j6`
  (antes, subir `display_version` em `games/oot-test/profile.ini`).
- NSP: `O2N_KEYS=<prod.keys> O2N_OUTPUT=<saída> python3 -I scripts/pack-game.py pack games/oot-test`.
- Logs do console: DBI FTP (porta 5000, IP do console por DHCP, último 192.168.0.14):
  `O2N_FTP_HOST=… O2N_FTP_PORT=5000 python3 -I work/dbi-sdftp.py pull-logs <pasta>`.
  Os logs ficam no cartão em `/switch/ounce2nx/logs/` (`last.log`, `last-summary.txt`).
- Símbolos: `aarch64-none-elf-addr2line -f -i -e build/o2n-game.elf 0xOFF` (offsets `o2n+0x…`).

## Estado do cartão SD

- `/switch/ounce2nx/install/Zelda-Teste-EVT50.nsp` (a instalada por último; trocar pela EVT51).
- `/switch/ounce2nx/games/oot-test/game.ini`: tem prioridade sobre o settings.ini.
  Tem `texture_size = 256` (aceito a partir da EVT42), `lazy_heap_mib 9728`,
  `lazy_chunk_kib 64`, os patches e `language = pt-BR`. Cópia anterior:
  scratchpad `game.ini.evt41` (texture_size 512).
- `/switch/ounce2nx/games/oot-test/settings.ini`: `log_level = info`, `ipc_trace = first`,
  `render 960x540`, `texture_size = 256`.
- A imagem RomFS do jogo (186.583 arquivos) está no cartão como `romfs.o2n-image/0..6`
  ao lado de uma pasta `romfs` vazia. Ela é refeita de um dump novo com
  `make romfs-tools` e `tools/romfs-prep/o2n_romfs_prep.py all --profile games/oot-test`
  (texturas, modelos, HeapDef, RSTB, imagem e conferência; ver `docs/romfs.md`).
  Só o `shaders.fix.pack` depende de dumps de shader feitos no console.
- `/switch/ounce2nx/install/Pokopia.nsp` foi movido pelo usuário (vai voltar).

## O que o runtime faz hoje com a memória (limite do processo: 3285 MiB)

1. Memória sob demanda (lazy, `src/common/commit.c`, `commit_asm.s`): o heap que o
   jogo vê (9728 MiB) é mapeado em blocos de 64 KiB na primeira falha. Estável.
2. Devolução (`src/common/giveback.c`, `reclaim.c`): páginas zeradas e pools só
   de GPU voltam ao sistema perto do limite. Estável.
3. Corte de texturas (`texture_size`, `nvn.c` tex_cut, `nvn_dk.c` cut_drop): os níveis
   acima do limite não são desenhados e a memória deles volta. Desde a EVT39,
   cada textura de pool lazy acessível pela CPU ganha um bloco de GPU próprio
   (64 KiB) em vez de janelas de 2 MiB (`range_get_tex`); isso liberou ~240 MiB no
   pool 129. Só texturas 2D (não arrays) são cortadas.
4. Compactação LZ4 de memória fria (`src/runtime/pack.c`, novo): blocos sem mudar
   há 5 s são compactados e desmapeados; um toque os traz de volta pelo
   tratador de exceção. Inclui a memória própria do jogo (MapPhysicalMemory).
   Desde a EVT51 é só freio de emergência (abaixo de 1 GiB livre, a cada 2 s).

## Lições caras (não repetir)

- Seções sem preempção do SDK (TLS+0x100 contador, +0x102 flag; o jogo chama
  svc 0x36 centenas de vezes): uma thread "fixada" pelo kernel só pode chamar
  GetInfo, SynchronizePreemptionState e ReturnFromException; qualquer outra SVC
  mata o processo como "Undefined System Call" (EVT39/40). Liberar (0x36) dentro
  do tratador tira dela o ReturnFromException (EVT43). Solução atual: trampolim
  `o2n_unpin_tramp` em `commit_asm.s` + contador zerado durante a restauração.
- "Travou sem log" pode ser processo morto: conferir `/atmosphere/crash_reports`.
- O jogo usa as 96 threads do processo: o runtime não pode criar threads novas
  (EVT47: uma thread de vigia tirou a vaga do decodificador de vídeo).
  Diagnóstico vai no supervisor (`sup_census` em `boot.c`, censo a cada 10 s).
- Código que roda em thread do jogo (gate, zero fill, restauração, giveback)
  precisa estar em `GAME_THREAD_OBJS` (`app/Makefile`, `-mgeneral-regs-only`):
  `pack.o` faltava (corrompia registradores FP/SIMD do jogo).
- Compactar no menu (EVT45 a EVT50) congela a lógica do jogo de formas que mudam
  conforme o que é compactado (lazy e própria). Causa raiz não fechada; por isso
  a decisão de tratar compactação só como emergência.
- Blocos de GPU por textura em pool só de GPU (pool 2043, ~600 de uma vez) travam
  o console (EVT39/40); só em pools lazy acessíveis pela CPU.
- `game.ini` do cartão tem prioridade sobre `settings.ini`.

## Para onde vai a memória no pico (EVT44, ao cair por falta de memória)

| Parte | MiB | Natureza |
|---|---|---|
| Texturas (pool 129) | ~400 | dados de arquivo |
| Código de shader do Switch 2 (pools 81/82/157) | 286 | nunca executado (o runtime usa shaders próprios) |
| Alvos de render só de GPU (pool 2043) | 232 | resolução do Switch 2 |
| Buffers de modelos (pools 2060, 2039) | 350 | dados de arquivo |
| Heaps do motor: som 183, ProbeHeap 149, CreateModelScene 164, ModuleSystem ~370 | ~870 | caches com tamanho do motor |
| Outros dados do jogo | ~1000 | variado |
| Runtime | ~300 | nosso |

A cena inicial pede uns 500 a 700 MiB a mais que o limite. A EVT44 chega à cena
bonita e fluida e cai por falta de memória no carregamento dela.

## Plano: o jogo pedir menos (em vez de o runtime esconder memória)

A. Dieta nos dados, no PC, na geração da imagem RomFS (determinística, sem truque
   em tempo real):
   1. Inventário da RomFS: formato das texturas (BNTX? dentro de pacotes zstd?),
      dos modelos, dos shaders, da tabela de heaps (`HeapSizeDB`) e da configuração
      de resolução. Ler o índice da imagem no cartão.
   2. Texturas reduzidas nos arquivos (256 a 512 px), mip chain recalculada, para o
      jogo carregar texturas pequenas como se fossem as originais. Incluir arrays
      (as duas maiores da cena: 1365x1365x90, 56 MiB cada).
   3. Código de shader do Switch 2: só se o runtime ainda conseguir identificar
      cada shader (ver como `nvn_dk.c` gera a chave: `c1_keep`, `shader_seen`).
B. Orçamentos do próprio motor:
   1. `HeapSizeDB`: reduzir caches (ProbeHeap, CreateModelScene, Movie, Sound,
      TextureDataMgr) para o motor descartar e recarregar por conta própria.
   2. Resolução: já existem `patches/50-output-720p.ini` (saída e cena em 720p) e
      `patches/60-engine-buffers.ini` (duas R32F 4096->2048, array 512->256).
      Conferir quanto o pool 2043 caiu com eles e o que mais segue a resolução.
C. Runtime enxuto: lazy + devolução + blocos por textura; compactação só como
   emergência. Medir cada passo de A e B contra a EVT51.

Cada passo: gerar, testar no console (menu 40 s, New Game, intro, cena), puxar o
log e comparar `process … of 3285 MiB`, os heaps do relatório final
(`memory: game heaps`) e `all pools`.
