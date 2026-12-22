# osu! Pattern Manager (Desktop Edition) — User Guide

**Documentation version:** `v0.1.0-beta` · **Language:** English · [Bản tiếng Việt](./USER_GUIDE_VI.md) · [Offline wiki (HTML)](./index.html)

> osu! Pattern Manager is a **100% offline** Windows desktop app that helps osu!standard mappers store, analyze, visually edit, play back, and inject patterns into `.osu` files. This guide is written from the actual behavior implemented in the application source code.

---

## Table of contents

1. [Overview](#1-overview)
2. [Quick start](#2-quick-start)
3. [Interface & workspaces](#3-interface--workspaces)
4. [Pattern library](#4-pattern-library)
5. [Canvas & editing](#5-canvas--editing)
6. [Transform & Raw](#6-transform--raw)
7. [Create, presets, import & export](#7-create-presets-import--export)
8. [Export / inject .osu at a timestamp](#8-export--inject-osu-at-a-timestamp)
9. [Import / Inject .osu & clipboard](#9-import--inject-osu--clipboard)
10. [Skin & settings](#10-skin--settings)
11. [Performance & Lite mode](#11-performance--lite-mode)
12. [Keyboard shortcuts](#12-keyboard-shortcuts)
13. [Troubleshooting & FAQ](#13-troubleshooting--faq)
14. [Data & safety](#14-data--safety)

---

## 1. Overview

- **Local pattern library:** stored in `data/patterns.json`, with folders, tags, type / BPM / screenshot filters, instant search, and 50-item pagination.
- **512×384 canvas:** beat-snapped drag and drop, marquee selection, pan/zoom, slider anchor handles, a Ghost Before layer, and undo/redo up to 100 steps.
- **Playback preview:** replays patterns with synthesized hitsounds (normal / whistle / finish / clap) through the Web Audio API, 0.5×–1.5× speed, looping, seeking, and volume control.
- **Analysis:** object totals, circle/slider/spinner breakdown, duration, density, spacing, angles, rhythm, and fingerprint.
- **Transform:** rotate, scale, mirror, translate, BPM/offset, resnap, combo, hitsound — with preview.
- **.osu injection:** inject at an osu! Editor timestamp (shifts the pattern, replaces the exact range, always creates `.osu.bak`, undoable), or inject at the pattern’s original timing using 3 modes.
- **osu! integration:** scan `osu!/Songs`, capture the osu! Editor clipboard (never overwrites automatically), and read `skin.ini` plus custom skins.
- **Performance:** Auto / Full / Lite modes; Dark/Light appearance with Pink / Cyan / custom HEX accents; Vietnamese / English UI.

---

## 2. Quick start

### 2.1 System requirements

- **Windows 10/11 (64-bit)** with **Microsoft Edge WebView2 Runtime** (included on Windows 11; Windows 10 may need it installed).
- **RAM:** 9 GB or more and more than 4 CPU threads to use Full mode; weaker machines are switched to **Lite** mode automatically (see [section 11](#11-performance--lite-mode)).
- **Disk space:** room for the `data/` folder (pattern JSON and attached screenshots).

### 2.2 Download and run the `v0.1.0-beta` release

1. Download the release package from the project’s **Releases** page and extract it if it is an archive. When building with PyInstaller yourself, the executable is at `dist\osu_pattern_manager\osu_pattern_manager.exe`.
2. Run `osu_pattern_manager.exe`. No installer, no registry changes, and no Administrator rights are required.

### 2.3 Get past Windows SmartScreen

`v0.1.0-beta` is an **unsigned** beta build, so Windows may show the blue *“Windows protected your PC”* dialog with *“Microsoft Defender SmartScreen prevented an unrecognized app from starting”*.

1. In the SmartScreen dialog, click **More info**.
2. Click **Run anyway** to launch the app.
3. If Windows locked the downloaded file: right-click it → **Properties** → tick **Unblock** → **OK**, then run it again.

> **Only bypass the warning when you downloaded the file from the official release source.** Do not disable Microsoft Defender entirely. If you are unsure where the file came from, stop and verify its hash or build it from source.

### 2.4 The `data/` folder is created automatically

On first launch (and when running from source), the app creates a `data/` folder **next to the `.exe`** (or next to the project root when running `python main.py`). It never lives in a temp folder and does not depend on the current working directory.

```text
osu_pattern_manager.exe
data/
  patterns.json     # every pattern in the library
  settings.json     # appearance, performance, skin, folders...
  images/           # attached screenshot files
  app.log           # UTF-8 log (rotates at 1 MB × 2)
  app.log.1
  app.log.2
```

| Item | Contents |
| --- | --- |
| `data/patterns.json` | All patterns: title, folder, BPM, CS, tags, notes, source beatmap, hit objects, “before” hit objects (Ghost), fingerprint, and screenshot filename. |
| `data/settings.json` | Appearance (theme, accent, language, scale), performance mode, canvas display toggles, auto clipboard, skin, Songs/Skins folders, and the latest timestamp / `.osu` path. |
| `data/images/` | Pattern screenshot attachments copied here under generated filenames. |
| `data/app.log` | UTF-8 application log; rotates automatically at 1 MB, keeping up to 2 backups (`app.log.1`, `app.log.2`). |

> **First run:** the packaged build seeds data from the bundled `data/` (sample patterns and default settings). Later runs read directly from `data/` next to the `.exe`. To back up or move to another PC, simply copy the whole `data/` folder and keep it next to the `.exe`.

### 2.5 Run from source (optional)

Requirements: **Python 3.10+** and **Node.js LTS** (only needed to build the frontend).

```powershell
# 1. Install Python dependencies
pip install -r requirements.txt

# 2. Build the frontend (once, or after frontend changes)
cd frontend
npm install
npm run build

# 3. Run the app
cd ..
python main.py
```

Frontend dev mode with HMR: run `npm run dev` inside `frontend/` (defaults to `http://localhost:5173`), then run `python main.py --dev http://localhost:5173`. When the frontend is opened directly in a regular browser (no Python bridge), it automatically switches to the mock backend stored in `localStorage`.

### 2.6 Up and running in 60 seconds

1. Click `+ New` (or press `Ctrl+N`) to create a pattern, or open `14 Presets` to load ready-made techniques.
2. Edit on the canvas: drag objects, adjust values in the `Transform` tab, or paste hit objects into the `Raw HitObjects` tab.
3. Click `Save` (or press `Ctrl+S`) to write the pattern to `data/patterns.json`.
4. Open the `Export / Inject .osu` tab, choose the target beatmap, enter a timestamp, and click `Export / Inject into .osu`.

---

## 3. Interface & workspaces

![Layout of the osu! Pattern Manager window: TopBar, library Sidebar, 512×384 Canvas with playback bar, and 5-tab Inspector](./assets/app_layout_overview.png)

*Figure 1. Window layout: TopBar (New, Save, Duplicate, Delete, 14 Presets, Import, Export, performance, language, theme, Settings) · library Sidebar · 512×384 Canvas · 5-tab Inspector · playback bar.*

### 3.1 TopBar — global actions

| Button / element | What it does |
| --- | --- |
| `+ New` | Opens the new-pattern dialog (suggested title `New Pattern`, BPM 180, CS from settings, default 2-note hit objects). |
| `Save` | Saves the selected pattern to `data/patterns.json` (same as `Ctrl+S`). |
| `Duplicate` | Clones the selected pattern and selects the copy. |
| `Delete` | Deletes the selected pattern after confirmation. |
| `14 Presets` | Opens the built-in mapping-technique library (see [section 7](#7-create-presets-import--export)). |
| `Import` / `Export` | Open the import / export dialogs (JSON, `.osupack`, `.osu`, clipboard, Offline HTML, TXT). |
| Performance select | `Performance: Auto` / `Full` / `Lite`; a `LITE` chip appears when Lite is active. |
| `VI` / `EN` | Instant interface language switch, persisted to `settings.json`. |
| Theme & `Settings` | Quick Dark/Light toggle and the Settings dialog (appearance, accent, performance, skin, language, scale). |
| Save status | `Ready` → `Saved at HH:MM`, or `● Unsaved` when there are unsaved changes. |

### 3.2 Sidebar, Canvas & Inspector

- **Sidebar:** search box, folder tree, filters, and pattern list — details in [section 4](#4-pattern-library).
- **Canvas & playback bar:** the 512×384 playfield with grid, flow, numbers, spacing, Ghost Before, and skin layers; the playback bar sits below — details in [section 5](#5-canvas--editing).
- **Inspector, 5 tabs:**
  - `Details` — metadata, suggested tags, analysis statistics, screenshot, Save / Delete buttons.
  - `Transform` — rotate, scale, mirror, translate, BPM/offset, resnap, combo, hitsound, and preview.
  - `Import / Inject` — load & extract `.osu`, clipboard watcher, Songs scan, overlap check, and inject.
  - `Export / Inject .osu` — inject the current pattern into a beatmap at a timestamp, preview, and undo.
  - `Raw HitObjects` — edit `[HitObjects]` text directly, validate syntax, copy.

> **Tip:** every change on the canvas, Transform tab, or Raw tab updates the open pattern immediately — but is only written to `patterns.json` when you click `Save` or press `Ctrl+S`.

### 3.3 Details tab

- **Metadata:** Title, Folder, BPM, CS, Source beatmap, Tags (comma-separated), Notes / Description.
- **Suggested tags:** chips derived from the pattern analysis; click one to add it quickly.
- **Analysis statistics:** total objects; Circle / Slider / Spinner; duration; density; spacing Avg / Min / Max; average angle; dominant rhythm / archetype; fingerprint. Statistics refresh automatically after you edit hit objects or BPM.
- **Attached screenshot:** `Choose file...` (PNG, JPG, JPEG, WEBP, BMP), `Paste clipboard` (image on the clipboard), `Zoom view` (lightbox), `Remove`. Images are copied into `data/images/`.
- **Save Changes (`Ctrl+S`)** and **Delete Pattern** (with confirmation).

---

## 4. Pattern library

### 4.1 Search

- The *“Search title, tag, description, BPM...”* box filters 120 ms after you stop typing across **title, folder name, tags, notes, source beatmap, and BPM**.
- Press `Ctrl+F` to focus the search box and select its current content.
- The `{shown}/{total} pattern` counter shows how many are displayed out of the total.

### 4.2 Folders (collections)

- Defaults: `All`, `Uncategorized`, and sample folders `Formations`, `Jumps`, `Streams & Rhythm`, `Sliders`, `Reference`.
- The `+` button next to the heading creates a new folder (duplicate names are rejected).
- Hover a folder to reveal `Rename` / `Delete`. **Deleting a folder never deletes patterns** — they are moved to `Uncategorized`.
- Each pattern card has a quick *“Move to folder”* selector so you can re-file it without opening the Inspector.

### 4.3 Filters

| Filter | Values |
| --- | --- |
| `Tag` | Only patterns containing the chosen tag. |
| `Type` | `All`, `Circle`, `Slider`, `Stream`, `Jump`, `Tech`, `Spinner`. |
| `BPM min` / `max` | Minimum / maximum BPM range. |
| `Has screenshot only` | Only patterns with an attached screenshot. |
| `Clear filters` | Resets every filter to its default. |

### 4.4 Pattern cards & pagination

- Each card shows a type-colored dot, title, BPM, folder, a screenshot icon when present, up to 4 tags with `+N`, and the quick folder selector.
- The list shows **50** items at a time; the `Show more (+N)` button loads the rest.
- Click a card to select it, or press `Tab` to the card and press `Enter` / `Space`.
- When nothing matches, the Sidebar shows *“No pattern matches the filter.”*

---

## 5. Canvas & editing

The canvas mirrors the real osu!standard playfield **512×384** (top-left origin). Drag hit objects, pull slider anchors, marquee-select, pan/zoom, preview motion, and audition hitsounds.

### 5.1 Canvas toolbar

| Control | What it does |
| --- | --- |
| `Grid` | Shows/hides the playfield grid. |
| `Flow` | Draws the connection line between consecutive hit objects. |
| `Numbers` | Shows the index number of each hit object. |
| `Spacing` | Shows distances between consecutive hit objects. |
| `Ghost Before` | Shows the “before” layer (`before_hit_objects`, presets, or the pre-transform state) for comparison. |
| `Snap` | `Off`, `1/4`, `1/8`, `1/12`, `1/16` — beat-based snapping while dragging. |
| `Undo` / `Redo` | Undo / Redo (up to 100 steps) for canvas edits. |
| `Duplicate obj` / `Delete obj` | Clone or delete the selected hit objects. |
| `Reset View` | Returns zoom to 100% and re-centers the playfield. |
| `Quick skin` | Switches the active osu! skin directly from the canvas (once a Skins folder is configured). |

### 5.2 Mouse controls

| Action | Result |
| --- | --- |
| Click a hit object | Selects that object. |
| `Shift` / `Ctrl` / `Meta` + click | Additive selection (adds/removes objects from the selection). |
| Drag on empty space | Marquee-selects every object inside the rectangle. |
| Drag selected objects | Moves them; when Snap is not `Off`, coordinates are rounded to the matching timing grid. |
| Drag a selected slider’s anchor | Moves the slider’s control / end point. |
| Hold `Space` + left-drag, or middle / right-drag | Pans the view. |
| Mouse wheel | Zooms around the cursor (×1.12 per notch, clamped 35%–800%). |

### 5.3 Canvas keyboard

Canvas shortcuts are ignored while focus is inside an input, textarea, or select. The full table lives in [section 12](#12-keyboard-shortcuts).

| Key | Action |
| --- | --- |
| `Ctrl+Z` | Undo the latest canvas edit. |
| `Ctrl+Shift+Z` or `Ctrl+Y` | Redo the undone edit. |
| `Ctrl+D` | Duplicates the selected hit objects, shifted by `max(120 ms, 60000 / BPM)`. |
| `Ctrl+A` | Selects all hit objects (ignored while a transform preview is active). |
| `Delete` / `Backspace` | Deletes the selected hit objects. |
| `Esc` | Clears the selection. |

### 5.4 Playback bar

| Control | Description |
| --- | --- |
| `Play` / `Pause` | Starts / pauses playback from the current timeline position. |
| `Stop` | Stops and rewinds the timeline to the start of the pattern. |
| `Loop` | Repeats the pattern when playback reaches the end. |
| `Speed` | `0.5×`, `0.75×`, `1×`, `1.25×`, `1.5×`. |
| `SFX` | Toggles synthesized hitsounds (normal, whistle, finish, clap) via the Web Audio API. |
| Volume slider + timeline | Adjusts volume and seeks anywhere; the readout shows `{cur} / {total} ms`. |

The preview preempt window is `clamp(beatLength × 1.5, 450 ms, 1400 ms)` at the current BPM.

### 5.5 Status bar

- **Selected:** number of selected hit objects.
- **Selected pair:** `Δ dist px · angle ° · dt ms` between two consecutive hit objects.
- **Mouse coordinates** in 512×384 space and the current **zoom %**.
- Empty pattern: *“No valid HitObjects. Select a pattern or paste data in the Raw tab.”*

---

## 6. Transform & Raw

### 6.1 Quick actions

Four one-click buttons: `Flip X`, `Flip Y`, `Rot +90°`, `Rot -90°` — applied immediately to the pattern (undoable via canvas Undo).

### 6.2 Transform options

| Field | Meaning | Default |
| --- | --- | --- |
| `Rotate (deg)` | Rotation around the playfield center. | `0` |
| `Scale factor` | Zoom in/out around the center. | `1` |
| `Translate X (px)` / `Translate Y (px)` | Shift along the X / Y axis. | `0` |
| `Mirror Horizontal (X)` / `Mirror Vertical (Y)` | Mirror across the vertical / horizontal axis. | Off |
| `Source BPM` / `Target BPM` | Time-stretch by source BPM / target BPM. | Empty |
| `Target Offset (ms)` | Shifts the whole pattern so the first hit object starts at this time. | Empty |
| `Resnap Divisor` | `Keep original`, 1, 2, 3, 4, 6, 8, 12, 16 — rounds times to the beat grid. | Keep original |
| `Keep inside 512×384 playfield` | Clamps transformed coordinates into the playfield. | On |
| `Preserve slider shape` | Keeps slider geometry intact through transforms. | On |
| `Combo Mode` | `Keep original`, `Clear New Combo`, `NC on first note`, `NC every other`. | Keep original |
| `Hitsound Mode` | `Keep original`, `Strip custom samples`, `Strip all hitsounds`. | Keep original |

### 6.3 Preview & apply

- `Preview`: draws the pending result on the canvas (with the Ghost Before layer for comparison) without committing; a badge reads *“Transform preview active (click Apply to commit)”*.
- `Cancel Preview`: discards the preview and returns to the current state.
- `Apply (Undoable)`: commits the result to the open pattern; the previous state becomes Ghost Before and can be rolled back with canvas Undo.

### 6.4 Raw HitObjects tab

| Button | What it does |
| --- | --- |
| `Sync → Canvas` | Parses the current text and loads it onto the canvas (reports how many objects were synced). |
| `← Load from Canvas` | Copies the canvas’s current hit objects into the text area. |
| `Validate Lines` | Runs the parser: reports *“Valid: N object(s), 0 errors.”* or lists up to 20 errors. |
| `Copy Text` | Copies the whole text to the clipboard (with a toast). |

Line format: `x,y,time,type,hitSound,objectParams`. For sliders, `objectParams` begins with `curveType|points,slides,length,edgeSounds,edgeSets`; for spinners it is `endTime`. You can paste lines copied directly from osu! Editor.

---

## 7. Create, presets, import & export

### 7.1 Create a new pattern

Click `+ New` or press `Ctrl+N`:

| Field | Default / constraint |
| --- | --- |
| `Title` | Suggested `New Pattern`; an empty title also becomes `New Pattern`. |
| `Folder` | The Sidebar’s active folder if it is a custom folder, otherwise empty (Uncategorized). |
| `BPM` | Defaults to `180`; must be a positive number (or empty). |
| `CS` | Comes from `default_cs` in settings (default `4`), clamped to 0–10. |
| `Tags` | Comma-separated. |
| `HitObjects` | Two default notes: `192,192,1000,5,0,0:0:0:0:` and `320,192,1167,1,0,0:0:0:0:` — replace them with your own data. |

`Duplicate` clones the selected pattern; `Delete` asks for confirmation first. Duplicate fingerprints trigger a warning when duplicating, loading presets, or importing files.

### 7.2 14 Presets — osu! Wiki Mapping Techniques

The `14 Presets` dialog lists 14 techniques grouped by category, with descriptions and a live canvas preview. You can `Select All` / `Clear Selection`, toggle `Show Before (Ghost)` for before/after comparison, then `Load Selected` or `Load All 14`. Presets whose ID or fingerprint already exists are skipped automatically.

| Category | Presets |
| --- | --- |
| **Formations** | Blanket Combos · Flower Combos · Star Formations · Diamond / Square Formation |
| **Jumps** | Anti-Jumps · Endpoint Slider Jumps · Orbital Sliders |
| **Streams & Rhythm** | Accelerated Spacing · 15 Degree Patterns · Zig-Zag Streams |
| **Sliders** | Wave Sliders · Parallel Sliders |
| **Spinners** | Pre/Post-Spinner Note |
| **Unrankable** | Stack Zero / Unrankable Ref |

> Presets are technique references only; double-check them against the current osu! ranking criteria before using them in a real beatmap.

### 7.3 Import

| Source | Format / behavior |
| --- | --- |
| `Import JSON (.json)` | Loads a pattern list from the app’s JSON export. |
| `Import .osupack (.zip)` | Loads a ZIP archive including screenshots. |
| `Extract from .osu file` | Pulls osu!standard hit objects from a beatmap. |
| `Paste osu! Editor Clipboard` | Reads the current clipboard content (hit objects or a timestamp). |

`Automatically skip duplicate fingerprints` (on by default) prevents duplicates on repeated imports; the toast reports how many patterns were added and skipped.

### 7.4 Export

| Format | Contents |
| --- | --- |
| `Offline HTML (Base64 embedded images & SVG)` | A single self-contained HTML report with inline Base64 images — opens without network. Includes an `HTML Report Title` field (default `osu! Pattern Library Export`). |
| `JSON (.json)` | Full library data for backup or re-import. |
| `.osupack Archive (ZIP with images)` | ZIP archive with patterns and attached screenshots. |
| `Raw HitObjects (.txt)` | Plain hit-object text for pasting into osu! Editor or other tools. |

Export scope: `Selected pattern only`, `Filtered list (N)`, or `Entire library (N)`.

---

## 8. Export / inject .osu at a timestamp

This is the main workflow for getting the open pattern into a beatmap: pick the target `.osu`, enter the timestamp from osu! Editor, preview the replaced range, inject, and reload the map. Every injection always creates an `.osu.bak` and can be undone.

![4-step Export / Inject .osu at timestamp workflow and timestamp formats](./assets/export_inject_workflow.png)

*Figure 2. The 4-step flow: pick the target `.osu` → enter a timestamp → preview the replaced range → inject & reload the map. Includes the timestamp format table and the `.osu.bak` reminder.*

### 8.1 Steps

1. **Pick the target `.osu`** — click `Choose .osu file...`, or scan the `osu!/Songs` folder, filter beatmaps / difficulties, then click `Use this beatmap`. The target is remembered; if the saved file no longer exists, the app warns you.
2. **Enter the timestamp** — type it, or copy a timestamp in osu! Editor to let the app fill it in (the `Use this timestamp` toast action, or the field receiving the clipboard value).
3. **Choose options** — `Force New Combo (NC) on first note` (on by default, persisted).
4. **Preview** — the preview box updates after ~150 ms and shows start / end times, how many objects will be injected, and how many existing objects will be replaced.
5. **Inject** — click `Export / Inject into .osu`. If any existing objects are replaced, the `Inject & replace` confirmation appears.
6. **Reload in osu! Editor** — press `Ctrl+Shift+L` or close without saving and reopen (**do not press `Ctrl+S` before reloading**).

> **`Ctrl+Shift+L` is an osu! Editor shortcut, not an app shortcut.** If the beatmap is open in osu! Editor and you press `Ctrl+S` after injecting, the editor may overwrite the file you just edited. Reload the map before saving anything.

### 8.2 Accepted timestamp formats

| Format | Example | Result |
| --- | --- | --- |
| `MM:SS:mmm` | `00:42:050` | 42 seconds 50 ms = 42,050 ms |
| With combo group and dash | `00:42:050 (1,2,3) - ` | Still 42,050 ms (the `(1,2,3) -` suffix is ignored) |
| Short form, 2 fractional digits | `0:42:05` | 0:42 + 5 × 10 ms = 42,050 ms |
| Dot decimal form | `0:42.050` · `1:05.5` | 42,050 ms · 65,500 ms |
| Plain milliseconds | `42050` | 42,050 ms (manual entry only) |

- Fractional digits scale ×100 for 1 digit, ×10 for 2 digits, and are milliseconds for 3 digits; seconds greater than 59 are rejected.
- The timestamp must be on a single line; a trailing `(1,2,3) -` is ignored.
- Auto clipboard detection only recognizes timestamps containing `:` (so `42050` is not auto-filled). The same repeated timestamp does not re-trigger the toast.
- If the clipboard holds hit objects (`x,y,time,...`), they take priority over timestamp detection.

### 8.3 What happens on inject?

- **Shift:** the first hit object is moved to exactly `target_ms`; relative gaps are preserved (a spinner’s end time shifts too). Negative times raise an error.
- **Replaced range:** from `target_ms` to the latest start time in the shifted pattern; **every** existing hit object inside that closed range is removed and replaced by the pattern. Comments and non-hitobject lines are preserved; hit objects are sorted ascending by time.
- **New Combo:** when enabled, only the first hit object gets the New Combo bit (any existing New Combo bits on the other notes are cleared).
- **Backup:** `<filename>.osu.bak` is always created by copying the original file first; then the result is written to a temp file and swapped in atomically. The original CRLF/LF line endings are preserved.
- **Undo:** `Undo last injection` is enabled only when a `.osu.bak` file exists next to the target; clicking it restores the target from `.osu.bak` byte-for-byte. Each new injection overwrites `.osu.bak`, so only the latest injection can be undone.

---

## 9. Import / Inject .osu & clipboard

The `Import / Inject` tab gathers two-way beatmap tools.

### 9.1 Load & extract from a .osu file

- `Choose .osu file...` loads a beatmap; the app reads BPM, CS, source beatmap, and file content.
- Fill `Start (ms)` / `End (ms)` to limit the time range (leave empty for the whole map).
- `Extract into current`: replaces the open pattern’s hit objects with the extracted range and updates BPM / CS / source beatmap metadata. If no pattern exists yet, a new one is created.
- `Extract as new pattern`: always creates a new pattern from the selected range.

### 9.2 osu! Editor clipboard capture

- The clipboard watcher runs in the background using the Windows API (no console window) and polls roughly every 250 ms.
- `Auto-watch Clipboard (Ctrl+C in Editor)`: when enabled, copying hit objects or a timestamp in osu! Editor shows a toast / banner suggestion — it **never overwrites a pattern by itself**. You must click `Load into Pattern` (hit objects) or `Use this timestamp` (timestamp) before anything changes.
- `Import from Clipboard`: manually loads the current clipboard. Hit objects go into the open pattern (or create a new one if none exists); a timestamp can only be used after loading the matching `.osu` file — the app then extracts the hit objects in the same combo group at that time.
- The clipboard banner offers `Load into Pattern` and `Dismiss`; when the clipboard holds only a timestamp, the app explains that you need to copy hit objects directly or open the matching `.osu` file.

### 9.3 Scan the osu!/Songs folder

- `Auto-detect` looks for the Songs folder in common locations (for example `%LOCALAPPDATA%\osu!\Songs`, `C:\osu!\Songs`, `D:\osu!\Songs`, `X:\Games\osu!\Songs`, `~/osu!\Songs`...); `Browse...` lets you choose it manually.
- `Scan` only reads the `[General]` / `[Metadata]` headers of `.osu` files and keeps only osu!standard beatmaps, so it stays fast even on large libraries.
- The `Filter beatmap / difficulty...` box narrows the list; select a row and click `Open selected`.

### 9.4 Overlap check & inject

`Check Overlaps` compares the current pattern with the loaded beatmap and marks overlapping / colliding timestamps directly on the canvas.

| Inject mode | Behavior |
| --- | --- |
| `Replace within overlapping time range` (default) | Removes existing hit objects inside the injected pattern’s time range (widened by 2 ms on each side), then inserts the pattern. |
| `Append (keep existing hit objects)` | Keeps every existing hit object and adds the pattern on top. |
| `Replace entire [HitObjects] section` | Replaces the whole `[HitObjects]` section with the pattern. |

- `Inject directly (auto .osu.bak)`: writes straight into the loaded `.osu` file (or opens a file picker if none is loaded), always creating `.osu.bak` first, then reloads the file so follow-up actions use the new content.
- `Save injected copy...`: saves the result to a new file (suggested name `<map-name>_patched.osu`). If the output file already exists, it is backed up to `.osu.bak` before being overwritten; a brand-new file needs no backup.
- After injecting, the canvas clears overlap markers; if overlaps are found, the app adds an extra warning.

> **Unlike the Export / Inject .osu tab:** that tab shifts the pattern to a specific timestamp and replaces exactly `[timestamp → pattern end]`, with preview and undo. The `Import / Inject` tab injects at the pattern’s **original timing** using 3 modes and has no dedicated undo button — restore manually from `.osu.bak` if needed.

---

## 10. Skin & settings

The `Settings` dialog (TopBar button) manages appearance, language, interface scale, performance mode, and custom osu! skins. Every change is saved immediately to `data/settings.json`.

### 10.1 Appearance

| Option | Details |
| --- | --- |
| `Appearance` | `Dark` (default) or `Light`; also available as a quick theme button on the TopBar. |
| `Smooth color transitions (~150ms)` | Toggles color transitions. In Lite mode the option is locked and shows a `· LITE` tag. |
| `Accent color` | `Pink` (default), `Cyan`, or `Custom color`: color picker + `#RGB` / `#RRGGBB` input + quick swatches `#22C55E`, `#F59E0B`, `#FFFFFF`, `#A78BFA`, `#F97316`. Malformed HEX codes are rejected with a message. |
| `Language` | `Tiếng Việt` / `English` — relabels the whole UI instantly; also available as the quick `VI`/`EN` switch on the TopBar. |
| `Interface Scale` | `Auto`, `90%`, `100%`, `110%`, `125%`. |

### 10.2 Custom Skin (osu!)

1. **Skins folder** — click `Choose Skins folder...`, or let the app auto-detect `%LOCALAPPDATA%\osu!\Skins`. The `Auto-detected` tag shows when the path was found automatically.
2. **Pick a skin** — click `Rescan skins`, then choose from the `Active skin` list; `Reset to default` returns to the built-in app skin. Every subfolder is listed; skins without `hitcircle.png` / `hitcircle@2x.png` are marked `(no hitcircle)`.
3. **Combo colors** — enable `Use Combo colors from skin.ini` to use the `Combo1..8` entries under `[Colours]`; when off or missing, the app’s default osu! palette is used. The status line reads `skin.ini provides N combo colors`.
4. **Preview** — a 128×56 canvas shows the hitcircle, combo digits, and applied colors, with `HD`/`1x` and `LITE`/`NORMAL` chips.

Once configured, the canvas toolbar gains a `Quick skin` selector so you can switch skins without opening Settings.

The app recognizes `hitcircle`, `hitcircleoverlay`, `approachcircle`, `cursor`, `sliderb` / `sliderslide` / `sliderfollowcircle`... plus combo digit sets via `[Fonts] HitCirclePrefix`, and respects `HitCircleOverlayAboveNumber`. In Full mode it prefers `@2x` (HD) images; in Lite mode it prefers `1x` and downscales oversized images (see [section 11](#11-performance--lite-mode)). Skins missing some elements still work: missing pieces fall back to the app’s default drawing.

---

## 11. Performance & Lite mode

The performance mode tunes canvas sharpness, playback rate, UI effects, and skin loading. Choose it from the TopBar’s `Performance` select or in `Settings`; when Lite is active a `LITE` chip appears in the TopBar.

![Full vs Lite comparison and the HitCircleOverlap formula for combo digits](./assets/lite_vs_normal_and_skin.png)

*Figure 3. Left: Full vs Lite comparison (DPR, FPS, effects, skin, asset limits). Right: combo digit alignment with positive (tighter) and negative (wider) `HitCircleOverlap`.*

### 11.1 Three modes

| Mode | When to use | Behavior |
| --- | --- | --- |
| `Auto` (default) | The app decides from your hardware. | Turns on Lite when the machine has **≤ 4 CPU threads** or **< 9 GB RAM**; otherwise uses Full. |
| `Full` (`NORMAL`) | Capable machines that want crisp visuals and smooth transitions. | DPR up to `2`, playback up to 60 FPS, full CSS effects, prefers `@2x` skin assets. |
| `Lite` | Weak machines / saving resources. | Locks DPR to `1`, ~30 FPS playback, no blur/shadow/rounded corners, prefers `1x` skin assets. |

In Settings, the performance section shows the hardware line `{cpu} CPU threads · {ram} GB RAM` and a `LITE` / `NORMAL` chip so you know which mode is in effect. Every mode change shows a confirmation toast.

### 11.2 What does Lite change?

- **Canvas:** DPR is fixed at `1` instead of up to `2` — far fewer pixels to paint per frame.
- **Playback:** the update interval is `31 ms` (~32 FPS; the UI says ~30 FPS) instead of 60 FPS `requestAnimationFrame`.
- **Interface:** CSS transitions/animations are disabled, `backdrop-filter`, `box-shadow`, and `text-shadow` are removed, corner radius drops to `2px`, and the smooth-transitions option is locked (shown as `· LITE`).
- **Skins:** prefers `1x` files; any image above the limits is downscaled with Pillow LANCZOS (hitcircle 128 px, hitcircleoverlay 128 px, approachcircle 256 px, each combo digit 96 px).

### 11.3 Combo digit sets & HitCircleOverlap

When a skin provides combo digits (via `[Fonts] HitCirclePrefix`, default `default`), the app draws the combo number centered on the hitcircle and applies `HitCircleOverlap` from `skin.ini` in the skin’s own units:

```text
unitScale   = circleDiameter / 128
overlapPx   = HitCircleOverlap × unitScale
totalWidth  = Σ digitWidth − (n − 1) × overlapPx
startX      = cx − totalWidth / 2
```

- A positive `HitCircleOverlap` pulls digits closer together; a negative value spreads them apart.
- The signed value is used as-is (never clamped); `circleDiameter` depends on the current CS.
- Layering between the number and the overlay follows `HitCircleOverlayAboveNumber` in `skin.ini`.

> **Tip:** if skin graphics look blurry or choppy on a weak PC, pick `Lite`. Conversely, if your machine is strong but the skin looks jagged, make sure you are on `Full` to use `@2x` assets and DPR up to 2.

---

## 12. Keyboard shortcuts

The table below lists only the shortcuts **actually handled in the application source code**. On Windows, `Ctrl` and `Meta` (the Windows key) are treated equivalently; combinations containing `Alt` are not used for global shortcuts.

| Key | Action | Scope |
| --- | --- | --- |
| `Ctrl+S` | Save the selected pattern to `data/patterns.json`. | Global |
| `Ctrl+N` | Open the new-pattern dialog (if no other dialog is open). | Global |
| `Ctrl+F` | Focus the Sidebar search box and select its current text. | Global |
| `Ctrl+Z` | Undo the latest canvas edit. | Canvas |
| `Ctrl+Shift+Z` | Redo the undone edit. | Canvas |
| `Ctrl+Y` | Redo — equivalent to `Ctrl+Shift+Z`. | Canvas |
| `Ctrl+D` | Duplicate selected hit objects, shifted later by `max(120 ms, 60000 / BPM)`. | Canvas |
| `Ctrl+A` | Select every hit object (ignored while a transform preview is active). | Canvas |
| `Delete` | Delete the selected hit objects. | Canvas |
| `Backspace` | Delete the selected hit objects (same as `Delete`). | Canvas |
| `Esc` | Clear the canvas selection. | Canvas |
| `Esc` | Close the open dialog (Settings, Presets, Import/Export, confirm, prompt...) or the zoomed screenshot lightbox. | Dialogs |
| `Enter` | Select the focused pattern card in the Sidebar. | Sidebar |
| `Space` | Select the focused pattern card in the Sidebar (hold `Space` and drag on the canvas to pan). | Sidebar |

Canvas shortcuts are ignored while focus is inside an input, textarea, or select. There are **no** keyboard shortcuts for play/pause or previous/next pattern — use the playback bar buttons and the Sidebar list.

### 12.1 Mouse controls on the canvas

| Action | Result |
| --- | --- |
| `Shift` / `Ctrl` / `Meta` + click | Additive selection. |
| Drag on empty space | Marquee selection. |
| Hold `Space` + left-drag, or middle / right-drag | Pan the view. |
| Mouse wheel | Zoom around the cursor (35%–800%). |

> **`Ctrl+Shift+L` is not an app shortcut.** It is the osu! Editor shortcut that *reloads the beatmap*, mentioned in the post-inject reminder.

---

## 13. Troubleshooting & FAQ

![Troubleshooting chart: SmartScreen, undo injection from .osu.bak, and error triage with app.log](./assets/troubleshooting_guide.png)

*Figure 4. Quick triage chart: (1) SmartScreen → More info → Run anyway; (2) wrong injection → Undo last injection (restores from `.osu.bak`); (3) anything else → check `data/app.log`.*

### 13.1 Quick triage

| Situation | What to do |
| --- | --- |
| SmartScreen blocks the file | Click **More info** → **Run anyway**. If still locked, right-click the file → Properties → Unblock. |
| osu! doesn’t show the change | In osu! Editor press `Ctrl+Shift+L` or close without saving and reopen. Do not press `Ctrl+S` before reloading. |
| Wrong injection | Open the `Export / Inject .osu` tab and click `Undo last injection` to restore the file from `.osu.bak`. |
| Any other error | Open `data/app.log` next to the `.exe` and read the last error line. |

### 13.2 FAQ

**Windows shows “Windows protected your PC” when I open the .exe — what should I do?**
`v0.1.0-beta` is unsigned, so Microsoft Defender SmartScreen may warn you. In the blue dialog click **More info**, then **Run anyway**. If the file is still blocked, right-click it → **Properties** → tick **Unblock** → **OK**. Only do this for files downloaded from the official release page; do not disable Microsoft Defender as a whole.

**The app won’t start or shows a blank window?**
The app uses the **Microsoft Edge WebView2 Runtime** to render its UI. Windows 11 ships with it; on Windows 10, install the WebView2 Runtime from Microsoft’s official page if it is missing, then relaunch. If it still fails, open `data/app.log` next to the `.exe` — the last error line usually reveals the cause (missing runtime, a read-only `data/` folder, locked files...). Make sure the install folder is writable (avoid `Program Files` without write access).

**Where is my data? How do I move it to another PC?**
Everything lives in the `data/` folder **next to the `.exe`**: `patterns.json` (patterns), `settings.json` (settings), `images/` (screenshots), `app.log` (log). The app writes nothing to the registry or system folders. To back up or migrate: close the app, copy the whole `data/` folder, and place it next to `osu_pattern_manager.exe` on the new PC. Do not hand-edit the JSON files while the app is running.

**Why did the app switch to LITE, and why does the UI look flatter?**
In `Auto`, the app enables Lite when the machine has **≤ 4 CPU threads** or **< 9 GB RAM**. Lite locks DPR = 1, plays back at ~30 FPS, disables transitions/blur/shadow/rounded corners, and prefers `1x` skin assets to cut GPU/CPU load. If your machine can handle it, pick `Performance: Full` on the TopBar or in `Settings → Performance mode`. The `LITE` chip disappears once Full is active.

**The injection succeeded but osu! Editor doesn’t show the new pattern?**
osu! Editor keeps the beatmap in memory. Press `Ctrl+Shift+L` to reload the map, or close the editor **without saving** and reopen the beatmap from the song select screen. Important: **do not press `Ctrl+S` in osu! Editor before reloading**, or the editor’s in-memory copy may overwrite the file you just injected.

**The “Undo last injection” button is disabled or won’t undo?**
The button is enabled only when a `.osu.bak` file exists next to the target `.osu`. If you last injected into a different `.osu` file, or the `.osu.bak` was deleted or moved, it stays disabled. Every new injection overwrites `.osu.bak` with the original file from just before that injection, so only the **latest injection** can be undone. You can also restore manually: rename `<filename>.osu.bak` to `<filename>.osu` (with the app and osu! closed).

**The timestamp says “invalid” even though I copied it from osu! Editor?**
Check that the string is on **one line**, uses `MM:SS:mmm` or `MM:SS.fff` / the short form `0:42:05`, and that seconds are ≤ 59. The trailing `(1,2,3) -` suffix is accepted and ignored. Plain milliseconds like `42050` are manual-entry only (4+ digits) — auto clipboard detection skips them because there is no `:`. If you copied several lines at once, copy the timestamp line alone, or copy the raw hit object lines (`x,y,time,type,...`) to load them into a pattern instead.

**I copy hit objects in osu! Editor but the app doesn’t load them automatically?**
This is intentional: the app **never overwrites a pattern on its own**. With `Auto-watch Clipboard (Ctrl+C in Editor)` enabled in the `Import / Inject` tab, a banner/toast suggests the action — click `Load into Pattern` (or `Use this timestamp` for timestamps) to apply it. If nothing appears, enable that option or click `Import from Clipboard`. For a bare timestamp, load the matching `.osu` file first so the app can extract the hit objects in that combo group.

**“Could not auto-detect the osu!/Songs folder” or the scan finds no beatmaps?**
The app checks common paths such as `%LOCALAPPDATA%\osu!\Songs`, `C:\osu!\Songs`, `D:\osu!\Songs`... If your osu! lives elsewhere, click `Browse...` and point it at the actual `Songs` folder (the one containing beatmap folders). The scanner keeps only **osu!standard** beatmaps; other modes (taiko, catch, mania) are hidden. You can still open any single file directly with `Choose .osu file...`.

**My skin shows no hitcircle or no combo colors?**
Make sure the Skins folder points to `%LOCALAPPDATA%\osu!\Skins` and click `Rescan skins`. A skin is marked `(no hitcircle)` when both `hitcircle.png` and `hitcircle@2x.png` are missing — pick another skin or add the files. Combo colors come from `skin.ini` only when `Use Combo colors from skin.ini` is enabled and the file has a `[Colours]` section with `Combo1..8`. Otherwise the app uses its default osu! palette. Combo digits need the digit files matching `[Fonts] HitCirclePrefix`.

**I accidentally deleted a pattern or folder — can I recover it?**
Deleting a pattern is permanent in `data/patterns.json` (the app has no internal recycle bin). Close the app right away and restore `data/patterns.json` from your latest backup (a manual copy or a previously exported `.osupack` / JSON file). Deleting a **folder** is safe: its patterns are not deleted, they move to `Uncategorized`. To stay safe, export a `.osupack` regularly.

**I see “Error: … — see data/app.log for details” — where do I look?**
Open the `data/` folder next to the `.exe` and read `app.log` (UTF-8). The log rotates at 1 MB and keeps up to 2 backups (`app.log.1`, `app.log.2`); the newest error is usually at the end of `app.log`. Common causes: the `.osu` file is locked by osu! (PermissionError) → close osu! or use `Save injected copy...`; read-only files; a full disk; missing skin images. If the UI is too small/large, change `Settings → Interface Scale` (90%–125%).

---

## 14. Data & safety

| Path | Purpose | Safety notes |
| --- | --- | --- |
| `data/patterns.json` | The whole pattern library (metadata, hit objects, Ghost Before data, fingerprints). | Written atomically via a temp file + `os.replace`; compatible with older data files. |
| `data/settings.json` | Appearance, performance, language, skin, folders, auto clipboard, latest timestamp. | Written atomically; new keys are merged with defaults on upgrade; invalid accent/HEX values are normalized safely. |
| `data/images/` | Attached pattern screenshots. | Filenames are generated by the app; `.osupack` export/import carries the images along. |
| `data/app.log` | Activity and error log (UTF-8). | Rotates at 1 MB, keeping 2 backups (`app.log.1`, `app.log.2`). |

- **Manual backup:** close the app and copy the entire `data/` folder somewhere safe. To restore, close the app and copy `data/` back next to the `.exe`.
- **Beatmap backup:** before every direct injection from either the `Export / Inject .osu` or `Import / Inject` tab, the app creates `<filename>.osu.bak` next to the target `.osu` file (an existing `.bak` is overwritten).
- **Export the library:** use `Export` → `.osupack` (ZIP with images) or `JSON` / `Offline HTML` for an independent, shareable copy.
- **Safe writes:** `patterns.json` and `settings.json` are always written to a temp file and atomically replaced. When injecting into `.osu`: `.osu.bak` is created with `shutil.copy2` first, then the result is written to a temp file and moved into place with `os.replace`; if the backup cannot be created, the app stops and reports an error instead of writing. Undoing the latest injection restores `.osu.bak` over the target file byte-for-byte (atomically). The original CRLF/LF line endings are preserved by timestamp injection.
- **Do not edit `patterns.json` or `settings.json` while the app is running.** For beatmaps, keep the `.osu.bak` file until you have verified the result in osu! Editor.

---

## Links

- [Offline wiki (HTML, bilingual, search & quick copy)](./index.html)
- [Hướng dẫn sử dụng (Tiếng Việt)](./USER_GUIDE_VI.md)
- [Project README](../README.md)
