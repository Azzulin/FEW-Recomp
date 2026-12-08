# Changelog

## Unreleased

## FEW Recomp v0.6.1 (2026-12-08)

- **Update in minutes instead of building again.** Extract a new version into a new folder and open FEW Recomp
  Setup: it finds your earlier version (v0.6.0 or later) next to it, or you pick its folder, and **Update the game**
  copies only the files that changed into that folder and recompiles only what they touch. Usually a few minutes
  instead of 20–45 (and much less than an hour on the Steam Deck). Saves, settings, shader caches and shortcuts stay;
  keep playing from the earlier folder. On Linux and the Deck: `bash build-linux.sh --upgrade <earlier folder>` from
  the new one; by hand on Windows: `gerar-few.ps1 -Upgrade <earlier folder>`. See *Updating* in the guide.
- **Extracting a new version over an old folder no longer leaves old code in the game.** Every file in a release has
  the same date, so a build in a folder built before could take changed files for old ones and skip them. The build
  now checks the runtime's files by content and recompiles the ones that changed. Updating as above is still faster.
- **The log is now `few.log`** (it was `hwder.log`, the name of the project this port is built on) and its first
  line says the version: `FEW Recomp v0.6.1 (…)`. A leftover `hwder.log` is removed when the game starts, so an old
  log is never attached to a report by mistake. The F1 menu shows the same version line.
- **Problem reports ask for the version.** Fixes go into the latest version from now on: if yours is older, update
  first (minutes, as above) and check whether the problem is still there.
- Rebuilding without changes skips the translation of the game's code when nothing it reads changed (about 2–3
  minutes less).
- **RecompLauncher: prod.keys is picked for this game** (#9, thanks Xarishark). The launcher is retiring its shared
  key file, so the setup screen now asks for `prod.keys` as a file of its own. The launcher also checks the base
  game's title ID (US or Japanese), so it refuses another game's NSP right away and shows the Verified Copies mark.
- **RecompLauncher: nothing is left outside the game's folders** (#10, thanks Xarishark). Under RecompLauncher, the
  Windows build tools now live in the game's folder and are removed when you uninstall it. They download once more
  on the next setup. You can delete the old `%LOCALAPPDATA%\HWDER` folder (about 1 GB) unless you also build by hand
  with `gerar-few.ps1`. If the game's folder is too deep for Windows' path limit, setup now says so before
  downloading anything. On Linux the launcher's mods folder is the game's own `recompdata/mods`.

## FEW Recomp v0.6.0 (2026-12-06)

- **Experimental 40 fps mode.** *Battle frame rate* in the F1 menu (Display tab, and on the startup screen) now
  offers 30, 40 or 60 fps. At 40 the whole game is drawn at 40 fps at 1280×720 while its logic keeps its usual 60
  steps a second, as in the 30 fps mode, so it runs at its normal speed. Meant for the Steam Deck with the screen at
  40 Hz: smoother than 30 and much lighter than 60. F2 still switches 60 fps on and off and goes back to 30 or 40.
- **Less heat on the Steam Deck and other handhelds.** The game waits for each of its logic steps by spinning on a
  CPU core; it now sleeps until just before the step is due, so that core is free most of the time (in menus and
  light scenes nearly all of it). On Linux the runtime's own short waits also end with a much shorter spin. The CPU
  and GPU share one power budget, so the GPU gets more of it. The log now shows the APU's temperature and power and
  the game's speed (`game clock`) every few seconds.
- **The F1 menu only shows options that work in this game.** Removed: 120 fps, internal and unlocked resolution,
  ultrawide, contrast, bloom, anti-aliasing (FXAA), sharpening, "Keep props in big battles" and the save file
  snapshot tool. They came from the project this port is built on and were tied to that game, so they did nothing
  here. The save file picker is off too: it only knew the other game's save files. On the Steam Deck the window
  and monitor options are hidden (Steam's Gaming Mode controls both), and "Use default" for the save folder no longer
  appears on Linux, where it pointed away from the game's own save folder.

## FEW Recomp v0.5.5 (2026-12-03)

- **Help grow the list of graphics prepared before the game starts** (Linux and Steam Deck, optional). The game
  folder now has `few-record.sh`. Set it as the game's launch option in Steam
  (`"/path/to/FireEmblemWarriors/few-record.sh" %command%`) and every session records which graphics the game
  prepared, into the `recordings/` folder. Recordings hold only references into your own game files, never game data.
  They let later versions prepare, on the loading screen, the graphics of chapters that still stutter the first
  time. While recording, new graphics are prepared when they first appear, so short stutters are expected; remove
  the launch option to play normally. Nothing changes for anyone who does not use it.
- Recordings made on the Steam Deck can now be added to the list used on every PC. The Deck's GPU stores the game's
  depth buffer in another format, so its recordings did not match other GPUs until converted.

## FEW Recomp v0.5.4 (2026-12-02)

- **The last large battle effect is ready before the game starts** (#4). One effect seen in longer battles used a
  graphics program big enough to freeze the picture for about 11 seconds on a laptop (about 7 on the Steam Deck) the
  first time it appeared. It is now on the list of graphics prepared on the loading screen, with the graphics that
  come with it: 135 graphics programs, 248 pipelines and 17 effect programs (from 134, 244 and 16). No known effect
  of the recorded battles is prepared in the middle of the fight any more; parts of the game not recorded yet still
  prepare their graphics the first time.

## FEW Recomp v0.5.3 (2026-12-02)

- **More graphics ready before the game starts.** Some graphics of the title screens, the menus and the battles are
  kept in the game's main program instead of its data files, so the list of graphics prepared on the loading screen
  could not include them, and they were prepared the first time they appeared (a short stutter). The game now finds
  them in your own copy too. The list grew from 125 to 134 graphics programs and from 215 to 244 pipelines; a few
  graphics that the game builds while it runs are still prepared the first time.
- **More battle effects ready before the game starts** (#4). Four more effect programs seen in longer battles are
  now prepared on the loading screen (16 instead of 12), so they no longer freeze the picture the first time they
  appear. One more large effect of the longer battles is still prepared the first time; it will join the list in a
  later version.

## FEW Recomp v0.5.2 (2026-12-01)

- **Fewer freezes the first time a battle effect appears** (#4). The battle effects use a few very large graphics
  programs that the PC version had to prepare in the middle of the fight, freezing the picture for one to several
  seconds (up to ten on the Steam Deck). They are not in the game's data files but in its main program, so the list
  of graphics prepared before the game starts never had them. Now it does: the game finds them in your own copy,
  checks them and prepares them on the loading screen ("Compiling the effect programs of your game..."). This covers
  the effects of the prologue battle; effects first seen later in the game still freeze once, as before, and the list
  will grow. The first start takes a few seconds longer (about 5 s on a laptop GPU); later starts take a fraction of
  a second.
- After a session that only prepared new effect programs, they were not saved, so the next session prepared them
  again. They are now saved like the other graphics.

## FEW Recomp v0.5.1 (2026-11-29)

- **Fixed the game freezing for good after 20–40 minutes of play** (#2, #4), on Windows and on the Steam Deck. The
  picture stopped and never came back, wherever you were. It was not shader compilation: the game starts a
  short-lived thread about every frame, and after about 32,000 of them the numbers the PC version gave those threads
  started using a bit that the game's locks reserve to mean "someone is waiting". From then on, the game could
  misread who held a lock, and its threads ended up waiting for each other forever. Thread numbers now stay in the
  same range as on the Switch.
- Fixed a rarer way to hit the same kind of freeze: waking a thread that waits for a condition took a lock in two
  steps instead of one, and another thread releasing that lock in between left it locked with no owner.
- The first time an effect appears it can still stop the picture for a few seconds while its graphics are prepared;
  that is a separate issue, being worked on.

## FEW Recomp v0.5.0 (2026-11-27)

- **FEW Recomp Setup for Windows.** The Windows download now has a setup program: open **FEW Recomp Setup.exe**, pick
  the folder with your files (it recognises the base game, update 1.5.0, the DLCs and your `prod.keys` by
  themselves, whatever the file names, and says what is missing or wrong), press **Build the game**, then **Play**
  or **Desktop shortcut**. It shows the steps, the progress and the time left, can cancel, and remembers your files
  for the next version. No command line, Git or Python needed, and no administrator rights; your files are read
  where they are, never copied.
- DLCs can be in another folder than the base game (`aoc_dir` in `hwder_settings.ini`, set by the setup, or
  `gerar-few.ps1 -DlcDir`).
- **Fewer hitches the first time you play.** The first time an effect appears, its graphics have to be prepared, and
  the game froze for a moment while that happened. The game now prepares the graphics of the opening and the prologue
  battle before its first frame, from a list that ships with it (`pipeline_catalog.bin` in the game folder). The list
  holds only references into your own game files (shader packages, stage terrains, post-effects), which the game
  checks before using them. In the prologue battle, with nothing prepared beforehand: 5 freezes down to none, and
  effects that popped in late from 561 to 24. The first start takes a few seconds longer; parts of the game not on
  the list still prepare their graphics the first time, as before, and the list will grow.

## FEW Recomp v0.4.0 (2026-11-27)

- **The build is about three times faster.** The game's code is now translated with its vector operations already
  spelled out, lane by lane, instead of as thousands of tiny loops the compiler had to unroll itself: in the game's
  biggest functions that was almost all of the compile time. The compiler still produces practically the same
  machine code (measured on the largest file: 0.4% smaller, the same number of vector instructions). The game
  code is also compiled without debug information, which only developers used. Measured on a 12-thread laptop
  (8 at a time): 44 min of compiling down to 15 min; the game file went from 652 MB to 202 MB. On Linux and the
  Steam Deck, whose compiler was hit harder, the biggest files take a third of the time they did.
- **Build window:** before compiling, a window opens next to the terminal with the steps, a progress bar, the files
  done and about how long is left, and a **Play** button at the end. It works with a mouse, a keyboard or a
  controller, and closing it does not stop the build. `gerar-few.ps1 -NoUi` / `build-linux.sh --no-ui` build without
  it; RecompLauncher's setup never opens it (the launcher shows its own progress).

## FEW Recomp v0.3.0 (2026-11-27)

- **Fixed a crash after about 9 minutes of play at 60 fps (18 at 30 fps)**, reported as "crashed going to Camp
  menu" (#2). The game starts a short-lived thread about every frame, and each one used up a slot of thread-local
  memory that was never given back; the log ended in `mem: commit failed` / `fatal: commit`. Slots, CPU contexts
  and host threads of finished threads are now released, and kernel handle numbers no longer collide after
  131,072 handles.
- **Steam Deck / Linux build without typing commands** (#3): double-click `build-linux.sh` in the file manager and
  choose *Execute*; it opens its own terminal window and keeps it open at the end so the result can be read.
- Tool downloads continue where they stopped after a dropped connection or a closed window, instead of starting
  over, and the progress line shows the speed and the time left.
- When the update cannot be unpacked, the build says why (not the US update 1.5.0, a key missing from `prod.keys`,
  a damaged NSP) instead of a Python error, and it refuses an update other than 1.5.0 up front.
- The Linux build saves everything it prints in `build-linux.log`, to attach to a problem report.
- **RecompLauncher support:** each release now has a Windows zip and a Linux / Steam Deck tarball that
  [RecompLauncher](https://recomplauncher.com) can install. Its setup step builds the game from the files you pick
  (base, update, DLCs, `prod.keys`), with progress, without Python or git on Windows, and says why when it stops.
  Listing in the launcher's catalog is requested. `gerar-few.ps1` and `build-linux.sh` also take the files by path
  now (`-BaseNsp`/`-UpdateNsp`, `--base`/`--update`), and `gerar-few.ps1` fetches the pinned Python itself when the
  PC has none.
- **The Japanese release is accepted** (#1; also the one sold in Asia): base `0100EAE003A5A000`, update 1.5.0
  `0100EAE003A5A800` and its DLCs. The build detects the release from the files and the game runs in Japanese. Not
  tested yet: the build says whether the update's code is identical to the tested US one.
- **The Japanese build no longer stops at `Display_SetMode … is not a recompiled function start`** (#1): its game
  code is the same as the US one but at other addresses, so the build now finds each function the PC version
  hooks (60 fps battles, 3D resolution) by its signature, and prints `symbols: … moved in this build`. A function
  it cannot find is left out with a warning, and the game keeps its own behaviour there.

## FEW Recomp v0.2.0 (2026-11-24)

- **Build natively on Linux and on the Steam Deck itself** with one command, `bash build-linux.sh`: no Windows PC,
  no `sudo`, nothing installed on the system. It checks the machine and your files, downloads pinned build tools
  once (SHA-256 checked) into `~/.local/share/FEW-Recomp`, unpacks the update, translates and compiles the game,
  builds `FireEmblemWarriors/` with the Deck's settings when it runs on a Deck, and adds the game to Steam (native or
  Flatpak). It keeps the machine awake while compiling and resumes after an interruption.
- [GUIDE.md](GUIDE.md) rewritten around four paths (Windows, Steam Deck on the Deck, Linux PC, Steam Deck built on
  Windows), with a Desktop Mode walkthrough for the Deck and a Linux troubleshooting table.
- Building the Deck version on Windows (`gerar-deck.ps1`) no longer needs the HWDER Linux tools installed by hand in
  WSL: they are downloaded the first time. The Deck package's readme, installer and launcher are now in English.

## FEW Recomp v0.1.0 (2026-11-24)

First public release of the *Fire Emblem Warriors* port (source only: you build it from your own dump).

- Builds from the US base game + update 1.5.0 (whole ExeFS recompiled) + DLCs with `gerar-few.ps1` on Windows,
  and for the Steam Deck with `gerar-deck.ps1` (WSL). Step-by-step instructions in [GUIDE.md](GUIDE.md).
- Windows: boot, videos, menus, saves, cutscenes and battles; 60 fps battles through the game's Performance mode.
- Steam Deck: 30 fps battles (the game's native pace) at 1280x720 with GPU particles and frame overlap.
- `gerar-deck.ps1` now runs the WSL build as root on any distro and finds the base NSP by title ID.

## HWDER history

Everything below is the changelog of [HWDER](https://github.com/blocker-3/HWDER), the runtime this port is built on.

### v0.3.5 (2026-11-01)

- **Linux Setup explains a damaged release instead of stopping at version.txt** (reported in #8). `version.txt` is the last file in the tarball and the last one Setup checks, so an unpack or download that did not finish, or a release unpacked over an older HWDER folder, failed there. When `release.json`'s version and commit reproduce the expected `version.txt`, Setup now rewrites it and continues. Otherwise the error names the file, the folder checked, what it found and the expected version, and says to unpack into a new, empty folder. README-LINUX now says to use a new folder for each version. `HWDER Setup.exe` is unchanged (Setup 1.0.0, the same file as in v0.3.4).

### v0.3.4 (2026-11-01)

- **GTX 10-series graphics cards can start the game** (reported in #7 and #2). HWDER asked the driver for a fixed list of Vulkan features, including 16-bit float shader support, which GTX 10-series (Pascal) drivers do not offer, so the game stopped at startup with "did not accept the features HWDER needs (error -8)". HWDER now asks the card what it supports, requires only what it really uses (timeline semaphores and dynamic rendering) and turns the rest on where available. If a card lacks a required feature, the message names it instead of claiming Vulkan 1.2 is missing.
- **Intel UHD 620 crash after Legend Mode's first movie worked around** (reported in #6). The Intel driver crashed in the renderer's fast colour clear on every driver version tried. HWDER now clears with the regular path on Intel GPUs (and on any GPU when the target's format cannot be drawn to). Other GPUs keep the fast clear.
- New debug switches for testing these: `HWDER_MASK_FEATURES` (treat named Vulkan features as missing) and `HWDER_NO_FAST_CLEAR` (use the regular clear on any GPU). See [docs/environment-variables.md](docs/environment-variables.md).
- **Fewer antivirus false positives for `HWDER Setup.exe`** (Microsoft Defender flagged v0.3.3 as `Trojan:Win32/Wacatac.B!ml`). Setup now has an icon, an application manifest and version information, ships without debug symbols (2.1 MB down to 1.2 MB), and no longer starts PowerShell hidden or suspended: its console is visible, minimized. Setup is now built reproducibly with its own version (1.0.0), so an unchanged Setup is the identical file in every release and keeps any antivirus reputation it has earned. Releases attach a `SHA256SUMS` file. [docs/antivirus.md](docs/antivirus.md) explains the detection and how to restore Setup.

### v0.3.3 (2026-10-30, pre-release)

- **Fix: Linux Setup's build stopped at "Could NOT find OpenSSL" on the Steam Deck** (issue #1). The build looked for the system's OpenSSL for two test programs although HWDER bundles its own; SteamOS has no OpenSSL headers. The release build now uses the bundled library throughout.
- **Linux Setup shows why a build failed.** It printed CMake's "CMake Error" line but hid the reason under it; it now shows the reason and the last build output.
- Linux Setup no longer says the build happens "the first time only": it runs again after each HWDER update.
- The Linux release build retries a failed download instead of stopping.

### v0.3.2 (2026-10-30, pre-release)

- **Japanese release recognised** (issue #3). Setup accepts the Japanese game (title 01002AB007FD2000). It builds if its code matches a version HWDER knows; otherwise Setup names the build so it can be reported. The game asks for Japanese text with it.
- **Try anyway (may crash).** A Setup option (Windows: under Advanced; Linux: next to Prepare) that builds a game version HWDER does not recognise with the closest known version's layout. It works only if the code is laid out the same; otherwise the build or the game fails.

### v0.3.1 (2026-10-30)

- **Fix: the game no longer fails to start on PCs with Microsoft's Vulkan compatibility layer** (issue #2). Windows' OpenCL/OpenGL/Vulkan Compatibility Pack adds a Vulkan-on-Direct3D 12 device that HWDER cannot use; it could be picked over the real GPU driver. HWDER now skips devices without the Vulkan extensions it needs and prefers native drivers, and the error message no longer says Vulkan is missing when a device was only unusable.
- **Fix: Linux Setup's build no longer fails at the final link** when the system has `ld.lld` on its PATH (issue #1).
- **Version in the menus.** The startup menu and the F1 menu header show the HWDER version.
- **Antivirus warnings.** Some players saw a virus warning when downloading v0.3.0. An audit of the v0.3.0 release found nothing malicious: both packages hold exactly the tagged source, `HWDER Setup.exe` is byte-identical to an independent build of that source except for its link timestamp, the tools Setup downloads match the official files, and Microsoft Defender reports no threats. Setup is still unsigned and starts PowerShell and downloads compilers, which heuristic scanners can dislike. [Antivirus warnings](docs/antivirus.md) explains what is flagged and why, and how to check your download against the SHA-256 GitHub lists next to each file. If your antivirus flags HWDER, please report the product and the detection name.

### v0.3.0

- **Linux release.** HWDER now runs natively on Linux (tested on a ROG Ally with Bazzite, Game Mode included). Download `HWDER-linux-x86_64-<version>.tar.gz`, extract it and run `hwder-setup`: a Setup window (or `hwder-setup --cli` in a terminal) picks your game, keys and update 1.0.1, downloads the pinned build tools and builds the game on your machine. No container or extra packages; it adds menu entries and a Steam shortcut. Saves live in `~/.local/share/HWDER/save`.
- **Mods.** A `mods` folder (LayeredFS) is laid over the game's files on Windows and Linux; see the README.
- **Setup offers Update.** When you open a newer Setup over an existing install, the main button says Update (the line above names the installed and the new version) instead of starting the old game.
- **Faster Setup.** The private build tools are checked once against their published SHA-256 when downloaded, then only by a quick stamp, and one copy is shared by every Setup you unpack, so an Update no longer installs or re-checks them. *Repair private tools* re-checks everything on request.
- **Linux fixes:** battles render on newer Mesa drivers (depth format fallback); steady audio on PipeWire; A/B follow the button-label setting.

### v0.2.2

- **Fix: Setup's Prepare builds the game again.** The new AVX2 startup check in v0.2.1 did not compile with the compiler Setup installs, so Prepare stopped with an error. Everything else is the same as v0.2.1.

### v0.2.1

- **Steady 120 fps in big battles.** On busy stages the GPU command thread was the limit: 120 fps mode fell to about 73 fps on a ~1500-draw battle. It now holds 120 there, and native mode holds an exact 60.
- **Performance cores first.** On hybrid CPUs (Intel P-cores and E-cores) the game prefers the performance cores. Set `HWDER_ALL_CORES=1` to let it use every core.
- **Game update 1.0.1.** Setup has a Game update field for the 1.0.1 update (`.nsp` or `.nsz`); the game is then built from the updated code and reads the update's data. The base game alone still works.
- **Game memory option.** Settings > Gameplay > Game memory offers the Switch's 3.2 GB, 4 GB or 6 GB (applies at the next start). The game is also told a Switch-like amount of used memory.
- **Setup: desktop shortcut and Add to Steam** on the main screen. Add to Steam closes and reopens Steam itself, names the entry *Hyrule Warriors: Definitive Edition* and downloads box art (the game's key art from Nintendo's store; with your own free SteamGridDB API key under Advanced, community art and a logo). No artwork ships with HWDER.
- **Save picker.** The save option now asks for the save file (`zmha.bin`) instead of a folder; a save from elsewhere is imported after a question, with a backup.
- **Clear startup errors.** Without an AVX2 CPU or a Vulkan 1.2 driver the game now says so in a message box instead of closing silently; Setup checks AVX2 too.
- **Ultrawide.** Menus and loading screens no longer spill stretched parchment into the side bands.
- **Fix: pressing + at startup no longer crashes.** + opens the game's electronic manual, which HWDER does not show; it now closes at once instead of crashing on the title screen.

### v0.2.0 (2026-10-23)

First release of this fork: guided Windows setup, local two-player co-op, the in-game HWDER menu, the optional 120 fps mode, controller and graphics options, and many rendering fixes. See the v0.2.0 release page for the full notes.
