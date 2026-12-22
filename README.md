# osu! Pattern Manager (Desktop Edition)

Ứng dụng desktop quản lý, phân tích, chỉnh sửa trực quan, phát lại (playback preview) và tiêm (inject) pattern osu! standard vào file `.osu`.

- **Backend:** Python + [pywebview](https://pywebview.flowrl.com/) (WebView2 trên Windows) — `app_backend/` (parser, presets, storage, songs scanner, exporter, clipboard watcher, i18n, system info).
- **Frontend:** React 18 + Vite + TypeScript + Tailwind CSS — `frontend/`.
- **Hitsound:** Web Audio API tổng hợp trực tiếp trong WebView2 (normal / whistle / finish / clap), không cần `pygame`.
- **Theme:** 100% CSS custom properties trên `:root`; Dark/Light đổi bằng `data-theme` (không mount/unmount React tree); accent Hồng / Xanh / Custom HEX với màu hover/soft/on-accent tính theo độ tương phản WCAG.
- **Tối ưu máy yếu (ThinkPad L570…):** tự phát hiện CPU/RAM qua `app_backend/system_info.py`; chế độ `Auto / Normal / Lite` (trong TopBar hoặc Cài đặt). Chế độ Lite tắt blur/shadow/transition, giảm bo góc, khóa DPR canvas = 1, playback 30 FPS, phân trang 50 pattern + "Xem thêm (+50)".
- **Song ngữ:** Tiếng Việt / English (`locales/vi.json`, `locales/en.json`).

## Documentation

| Tài liệu | Nội dung | Liên kết |
| --- | --- | --- |
| Hướng dẫn sử dụng (Tiếng Việt) | Quick Start, toàn bộ tính năng, phím tắt thực tế, xử lý sự cố & FAQ — bản Markdown | [docs/USER_GUIDE_VI.md](./docs/USER_GUIDE_VI.md) |
| User Guide (English) | Quick Start, full feature reference, verified shortcut table, troubleshooting & FAQ — Markdown | [docs/USER_GUIDE_EN.md](./docs/USER_GUIDE_EN.md) |
| Wiki offline (VI / EN) | Trang HTML tự chứa 100%: tìm kiếm trực tiếp, chuyển VI/EN tức thì, mục lục thông minh (scrollspy), nút copy nhanh và 4 sơ đồ minh họa | [docs/index.html](./docs/index.html) |

> Các hình minh họa trong `docs/assets/` được tạo lại bằng `python scripts/generate_docs_assets.py` (Pillow, siêu lấy mẫu 2× rồi thu bằng LANCZOS) và được nhúng Base64 vào `docs/index.html` — wiki không tải bất kỳ tài nguyên ngoài nào (không CDN, không Google Fonts, không ảnh từ mạng).

## Cài đặt & chạy

Yêu cầu: **Python 3.10+**, **Node.js LTS** (chỉ cần khi build frontend), Windows 10/11 có sẵn **WebView2 Runtime**.

```powershell
# 1. Cài dependency Python
pip install -r requirements.txt

# 2. Build frontend (một lần, hoặc sau mỗi lần sửa frontend)
cd frontend
npm install
npm run build

# 3. Chạy app (dùng frontend/dist/index.html đã build)
cd ..
python main.py
```

### Chế độ phát triển frontend (HMR)

```powershell
# Cửa sổ 1: Vite dev server
cd frontend
npm run dev            # http://localhost:5173

# Cửa sổ 2: trỏ PyWebView vào dev server
python main.py --dev http://localhost:5173
```

Khi mở trực tiếp trong trình duyệt thường (không có `window.pywebview.api`), `frontend/src/lib/api.ts` tự chuyển sang **mock backend** (lưu trong `localStorage`) để phát triển UI mà không cần Python.

## Build `.exe` (PyInstaller)

```bat
scripts\build.bat
```

Script sẽ: `npm install` (nếu thiếu `node_modules`) → `npm run typecheck` → `npm run build` → `pyinstaller build_exe.spec --noconfirm`.

- Cấu hình `build_exe.spec` dùng **onedir**, `console=False`, gom `frontend/dist`, `data`, `locales`, `templates` vào resource bundle (`sys._MEIPASS`); dữ liệu ghi được (`patterns.json`, `settings.json`, `images/`, `app.log`) nằm cạnh file `.exe` và được seed từ bản `data/` đi kèm ở lần chạy đầu.
- Kết quả: `dist\osu_pattern_manager\osu_pattern_manager.exe`.
- **Trade-off onedir vs onefile:** onedir mở nhanh hơn rõ rệt trên máy yếu (L570) vì không phải giải nén toàn bộ runtime ra `%TEMP%` mỗi lần chạy; đổi sang onefile chỉ cần bỏ `COLLECT` và truyền `a.binaries, a.datas` vào `EXE(...)`, nhưng thời gian khởi động sẽ tăng và tốn thêm dung lượng tạm.

## Cấu trúc dự án

```
osu_pattern_manager_desktop/
├── main.py                       # Entry point: pywebview (frameless=False), background_color theo theme đã lưu
├── app_backend/
│   ├── __init__.py
│   ├── api.py                    # Bridge class (js_api): mọi hàm trả {ok, data|error}
│   ├── osu_parser.py             # Parse/analyze hit objects, transform, inject theo timestamp, overlap, .osu parser
│   ├── presets.py                # 14 preset kỹ thuật từ osu! Wiki
│   ├── storage.py                # CRUD patterns/folders/settings, merge settings cũ, ghi atomic
│   ├── songs_scanner.py          # Dò & quét thư mục osu!/Songs
│   ├── skin_loader.py            # Đọc skin.ini, HitCircleOverlap, tải sprite @2x/1x, thu nhỏ cho Lite
│   ├── exporter.py               # Xuất/nhập HTML offline, JSON, .osupack (ZIP), TXT
│   ├── clipboard_watcher.py      # Đọc clipboard (hit object / timestamp osu! Editor) cho auto-watch
│   ├── i18n.py                   # Nạp locales/vi.json, en.json
│   └── system_info.py            # detect_low_spec_system() (CPU threads + RAM)
├── frontend/
│   ├── package.json / tsconfig.json / vite.config.ts / tailwind.config.js / index.html
│   └── src/
│       ├── main.tsx
│       ├── index.css             # CSS custom properties, theme tokens, Lite mode
│       ├── types/index.ts
│       ├── lib/{api,theme,audio,i18n,canvasDraw,osu}.ts
│       ├── components/
│       │   ├── TopBar.tsx
│       │   ├── Sidebar.tsx       # React.memo cards, phân trang 50, search debounce 120ms
│       │   ├── PatternCanvas.tsx # Canvas 2 lớp tĩnh/động, DPR cap, 60/30 FPS
│       │   ├── InspectorPanel.tsx
│       │   ├── inspector/{TransformTab,InjectTab,ExportInjectTab,RawTab}.tsx
│       │   ├── ClipboardBanner.tsx
│       │   ├── SettingsModal.tsx
│       │   ├── Dialogs.tsx       # New Pattern, Presets, Import, Export, Prompt/Confirm, Lightbox
│       │   └── Toast.tsx
│       └── App.tsx
├── data/                         # patterns.json, settings.json, images/, app.log (dữ liệu người dùng, giữ nguyên)
├── docs/                         # Wiki offline + hướng dẫn VI/EN
│   ├── index.html                # Wiki tự chứa 100% (CSS/JS inline, ảnh Base64)
│   ├── USER_GUIDE_VI.md
│   ├── USER_GUIDE_EN.md
│   └── assets/*.png              # 4 sơ đồ minh họa (Pillow)
├── locales/                      # vi.json, en.json
├── templates/export_template.html
├── tests/test_app_backend.py     # Headless tests (unittest, dùng thư mục tạm)
├── ui_legacy/                    # UI CustomTkinter cũ — chỉ giữ để đối chiếu (không còn chạy trong layout mới)
├── build_exe.spec
├── scripts/build.bat
├── scripts/generate_docs_assets.py  # Vẽ lại docs/assets/*.png và nhúng Base64 vào docs/index.html
└── requirements.txt
```

> `ui_legacy/` là mã tham chiếu của bản CustomTkinter cũ; các import `core.*` bên trong không còn tồn tại trong layout mới (`core/` đã được tái cấu trúc thành `app_backend/`). Ứng dụng hiện tại **không** import `ui_legacy/`, `customtkinter` hay `pygame`.

## Kiểm thử

```powershell
# Frontend
cd frontend
npx tsc --noEmit
npm run build

# Backend: syntax + headless tests (không mở GUI, không đụng data/ thật)
cd ..
python -m py_compile main.py (Get-ChildItem app_backend\*.py).FullName
python tests\test_app_backend.py
```

## Phím tắt nhanh

| Phím tắt | Chức năng |
| --- | --- |
| `Ctrl+N` | Mở hộp thoại tạo pattern mới |
| `Ctrl+S` | Lưu pattern đang chọn (Chi tiết + Canvas) |
| `Ctrl+F` | Focus và bôi đen ô tìm kiếm trong Sidebar |
| `Ctrl+Z` | Hoàn tác trên Canvas |
| `Ctrl+Shift+Z` / `Ctrl+Y` | Làm lại trên Canvas |
| `Ctrl+D` | Nhân bản hit object đang chọn trên Canvas (dời `max(120 ms, 60000 / BPM)`) |
| `Ctrl+A` | Chọn toàn bộ hit object trên Canvas |
| `Delete` / `Backspace` | Xóa hit object đang chọn trên Canvas |
| `Esc` | Đóng hộp thoại / đóng Lightbox; bỏ chọn trên Canvas |
| `Enter` / `Space` | Chọn thẻ pattern đang được focus trong Sidebar |

> Phím tắt canvas bị bỏ qua khi con trỏ đang ở trong ô nhập liệu / textarea / select. Ứng dụng **không** có phím tắt phát/tạm dừng playback hay chuyển pattern trước/sau bằng bàn phím — hãy dùng thanh phát lại và danh sách Sidebar. `Ctrl+Shift+L` là phím tắt của **osu! Editor** (tải lại beatmap) được nhắc sau khi tiêm, không phải phím tắt của ứng dụng. Thao tác chuột: giữ `Space` + kéo chuột trái (hoặc kéo chuột giữa / phải) để pan, lăn chuột để zoom. Bảng đầy đủ: [USER_GUIDE_VI.md](./docs/USER_GUIDE_VI.md) · [USER_GUIDE_EN.md](./docs/USER_GUIDE_EN.md) · [wiki offline](./docs/index.html).

## Ghi chú dữ liệu & an toàn

- `data/settings.json` tương thích ngược: khi load sẽ tự merge các key mới (`accent`, `accent_custom_hex`, `smooth_transitions`, `performance_mode`, …) với giá trị mặc định; giá trị accent/hex không hợp lệ được chuẩn hóa an toàn.
- Trước khi inject trực tiếp vào file `.osu` trên ổ đĩa, ứng dụng luôn tạo bản sao lưu `<tên-file>.osu.bak` bằng `shutil.copy2` cạnh file đích (bản `.bak` cũ bị ghi đè), rồi ghi file tạm và thay thế atomic; tab `Xuất / Tiêm .osu` có nút **Hoàn tác lần tiêm gần nhất** để khôi phục file đích nguyên trạng từng byte từ `.osu.bak`. Có thể chọn ghi ra file mới (`output_path`) để không sửa bản gốc; nếu file đầu ra đã tồn tại thì nó cũng được sao lưu thành `.osu.bak` trước khi ghi đè.
- Mọi thao tác ghi `data/patterns.json` và `data/settings.json` dùng ghi file tạm + atomic replace.
- Đọc trực tiếp `data/patterns.json` của bản v2 mà không mất trường dữ liệu cũ.
- Log ứng dụng nằm tại `data/app.log` (UTF-8, xoay vòng 1 MB, giữ tối đa 2 bản sao `app.log.1`, `app.log.2`).

---

*Disclaimer: This is an independent community tool and is not affiliated with, endorsed by, or associated with ppy Pty Ltd or osu!.*
