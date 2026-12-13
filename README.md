<p align="center"><img src="gui/web/logo.png" alt="EmberTune" width="160"></p>

# EmberTune

Desktopová Windows aplikace na stahování a organizaci hudby z YouTube.

Stačí vložit odkaz na video nebo playlist — EmberTune skladbu stáhne, pozná ji
přes Shazam (víc pokusů + hlasování pro vyšší přesnost), doplní ID3 tagy
(interpret, název, album) a přejmenuje soubor podle šablony, kterou si
nastavíš. Než se cokoliv uloží, můžeš každý výsledek zkontrolovat a opravit.
Umí i opačný směr — opravit tagy a názvy MP3 souborů, které už máš stažené.

- **YouTube video i celý playlist**, s výběrem konkrétních skladeb
- **Rozpoznávání přes Shazam** s více pokusy a hlasováním o výsledku
- **Vlastní šablona pojmenování** — např. `Interpret - Název`, s albem nebo featuring interprety
- **Čeština i angličtina**
- **Vše v jednom instalátoru** — ffmpeg i Deno jsou přibalené, nic dalšího se neinstaluje
- **Automatické aktualizace** jedním kliknutím; nová verze vychází i sama, kdykoliv YouTube něco změní a vyjde opravený yt-dlp

## Instalace

1. Na stránce [**Releases**](../../releases/latest) stáhni `EmberTune-Setup-<verze>.exe`.
2. Spusť ho a projdi průvodce. Nepotřebuje administrátorská práva — instaluje
   se jen pro tvůj účet.
3. EmberTune pak najdeš ve Start nabídce.

> **Windows SmartScreen:** instalátor zatím není digitálně podepsaný, takže
> Windows může ukázat „Systém Windows ochránil váš počítač". Klikni na
> **Další informace → Přesto spustit**.

**Aktualizace:** při spuštění aplikace zkontroluje, jestli nevyšla nová verze.
Pokud ano, v menu se objeví **Aktualizovat** — nová verze se stáhne,
nainstaluje a aplikace se sama znovu spustí. Ručně jde kontrola spustit
v **Konfiguraci**.

**Odinstalace:** přes *Nastavení → Aplikace* ve Windows. Odinstalátor se zeptá,
jestli smazat i nastavení; hudba zůstane beze změny.

## Použití

- **Zpracování hudby** — vlož odkaz na video nebo playlist, vyber skladby,
  počkej na stažení a rozpoznání, zkontroluj interpreta a název a ulož.
- **Přeformátování** — vyber složku nebo konkrétní MP3 soubory; dál stejně
  jako u stahování.
- **Konfigurace** — výstupní složka, šablona pojmenování a jazyk. Ukládá se do
  `%APPDATA%\EmberTune\config.json`.

---

## Pro vývojáře

### Struktura

```
embertune/      jádro: stahování (yt-dlp), rozpoznávání (Shazam), tagy, konfigurace
  version.py     verze aplikace + GitHub repo pro aktualizace (jediný zdroj pravdy)
  updater.py     kontrola GitHub Releases, stažení a spuštění instalátoru
  tools.py       cesty k přibaleným nástrojům (ffmpeg, Deno) a jejich spouštění
gui/
  app.py         pywebview backend (třída Api volaná z JS)
  web/           frontend: index.html, src/ (Alpine komponenta + i18n), ikona a logo
packaging/      build.ps1 (lokální build), release.ps1 (vydání), common.ps1 (sdílené funkce),
                PyInstaller spec, Inno Setup skript
.github/workflows/
  release.yml       build + self-test + publikace Release pro tag vX.Y.Z
  update-ytdlp.yml  každý týden: nový yt-dlp -> zvýšení verze a automatické vydání
```

### Prostředí

Vyžaduje **Python 3.11** (`shazamio_core` nemá wheel pro novější verze;
Python 3.11 má podporu do října 2027, pak bude potřeba přejít výš),
**Node.js** (Tailwind CSS) a pro lokální build instalátoru
**Inno Setup 6** (`winget install JRSoftware.InnoSetup`).

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\packaging\build.ps1 -ToolsOnly                # ffmpeg + Deno do build\tools (jednou)
cd gui\web; npm ci; npm run build; cd ..\..     # CSS; při úpravách stylů: npm run watch

.\.venv\Scripts\python.exe gui\app.py            # spuštění GUI
```

`npm run build` vytvoří `gui/web/dist/` (Tailwind CSS a kopii Alpine.js) —
bez něj se GUI nenačte. Za běhu se nic nestahuje z CDN.

ffmpeg (převod do MP3, výřezy pro Shazam) a Deno (JavaScript runtime, který
yt-dlp potřebuje pro YouTube) se stahují v přesných verzích ověřených SHA-256
hashem — verze a hashe jsou v `build.ps1`. Z `build\tools` je bere jak
spuštění ze zdrojáků, tak PyInstaller build.

### Lokální build (testování)

```powershell
.\packaging\build.ps1               # -> build\dist\EmberTune\EmberTune.exe (+ self-test)
.\packaging\build.ps1 -Installer    # + build\installer\EmberTune-Setup-<verze>.exe
```

`EmberTune.exe` spouštěj přímo ze složky `build\dist\EmberTune\` — potřebuje
vedle sebe `_internal\`. Nic se tím nevydává; instalátor sestavuj lokálně jen
když chceš vyzkoušet průvodce instalací.

Po sestavení build spustí `EmberTune.exe --self-test` (ffmpeg, Deno, yt-dlp-ejs,
otisk Shazamu — bez sítě); když něco chybí, build selže. Výsledek je v
`build\self-test.txt`.

### Vydání nové verze

```powershell
.\packaging\release.ps1 1.2.0
```

Skript zkontroluje, že nemáš necommitnuté změny a že verze je vyšší než
současná, zvedne `__version__` v `embertune\version.py`, commitne, vytvoří tag
`v1.2.0` a pushne. GitHub Actions ([release.yml](.github/workflows/release.yml))
pak sestaví instalátor a vytvoří Release s přiloženým `EmberTune-Setup-1.2.0.exe`.
Nainstalované aplikace si ho samy najdou. Pokud tag nesouhlasí s verzí v
`version.py` (např. při ručním tagování), build na GitHubu selže.

### Automatické vydání při novém yt-dlp

YouTube občas změní něco, co rozbije stahování; opraví to nová verze yt-dlp.
[update-ytdlp.yml](.github/workflows/update-ytdlp.yml) každé pondělí zkontroluje
PyPI a když vyšel nový yt-dlp, zvedne v `requirements.txt` piny `yt-dlp` a
`yt-dlp-ejs`, zvýší patch verzi (např. 1.2.0 -> 1.2.1), commitne do `main`,
otaguje a spustí release. Ručně jde spustit v záložce *Actions*. Když se na
GitHubu něco nepovede (nové verze spolu nejdou nainstalovat, selže self-test),
přijde ti e-mail o selhaném workflow.

Aby to fungovalo, workflow musí smět pushovat do `main` — pokud `main`
ochráníš (ruleset / branch protection), přidej *GitHub Actions* do výjimek.

Na co nezapomenout:

- **`AppId` v `installer.iss` se nesmí nikdy změnit** — podle něj instalátor
  pozná existující instalaci, kterou má aktualizovat.
- Release nesmí být **draft** ani **pre-release** a repozitář musí být
  **veřejný** — jinak ho aplikace přes `/releases/latest` neuvidí.
- `installer.iss` musí zůstat v **UTF-8 s BOM**, jinak se rozbije čeština.
- Přibalené nástroje mají vlastní licence: ffmpeg je **GPL** (jeho `LICENSE` se
  instaluje vedle `ffmpeg.exe`), Deno je **MIT**.
- Ikona `gui/web/icon.ico` se generuje z `logo.png` (Pillow):
  `Image.open('gui/web/logo.png').save('gui/web/icon.ico', sizes=[(s,s) for s in (16,24,32,48,64,128,256)])`
