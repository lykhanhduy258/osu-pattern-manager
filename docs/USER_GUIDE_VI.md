# Hướng dẫn sử dụng osu! Pattern Manager (Desktop Edition)

**Phiên bản tài liệu:** `v0.1.0-beta` · **Ngôn ngữ:** Tiếng Việt · [English version](./USER_GUIDE_EN.md) · [Wiki offline (HTML)](./index.html)

> osu! Pattern Manager là ứng dụng desktop Windows hoạt động **100% offline** giúp mapper osu!standard lưu trữ, phân tích, chỉnh sửa trực quan, phát lại và tiêm (inject) pattern vào file `.osu`. Tài liệu này được viết dựa trên đúng hành vi trong mã nguồn ứng dụng.

---

## Mục lục

1. [Tổng quan](#1-tổng-quan)
2. [Bắt đầu nhanh](#2-bắt-đầu-nhanh)
3. [Giao diện & vùng làm việc](#3-giao-diện--vùng-làm-việc)
4. [Thư viện Pattern](#4-thư-viện-pattern)
5. [Canvas & chỉnh sửa](#5-canvas--chỉnh-sửa)
6. [Biến đổi & Raw](#6-biến-đổi--raw)
7. [Tạo, Preset, Nhập & Xuất](#7-tạo-preset-nhập--xuất)
8. [Xuất / Tiêm .osu theo timestamp](#8-xuất--tiêm-osu-theo-timestamp)
9. [Nhập / Tiêm .osu & Clipboard](#9-nhập--tiêm-osu--clipboard)
10. [Skin & Cài đặt](#10-skin--cài-đặt)
11. [Hiệu năng & chế độ Lite](#11-hiệu-năng--chế-độ-lite)
12. [Phím tắt](#12-phím-tắt)
13. [Xử lý sự cố & FAQ](#13-xử-lý-sự-cố--faq)
14. [Dữ liệu & an toàn](#14-dữ-liệu--an-toàn)

---

## 1. Tổng quan

- **Thư viện pattern cục bộ:** lưu trong `data/patterns.json`, có thư mục, tag, bộ lọc theo loại / BPM / ảnh, tìm kiếm tức thì và phân trang 50 mục.
- **Canvas 512×384:** kéo thả có snap theo beat, chọn vùng, pan/zoom, kéo anchor slider, lớp Ghost Before, undo/redo tới 100 bước.
- **Playback preview:** phát lại pattern kèm hitsound tổng hợp (normal / whistle / finish / clap) qua Web Audio API, tốc độ 0.5×–1.5×, lặp, seek, chỉnh âm lượng.
- **Phân tích:** thống kê object, circle/slider/spinner, thời lượng, mật độ, khoảng cách, góc, nhịp, fingerprint.
- **Biến đổi:** xoay, scale, lật, dịch, đổi BPM/offset, resnap, combo, hitsound — có xem trước.
- **Tiêm .osu:** tiêm theo timestamp lấy từ osu! Editor (tự dời pattern, thay thế đúng khoảng, tự tạo `.osu.bak`, hoàn tác được), hoặc tiêm theo thời gian gốc với 3 chế độ.
- **Tích hợp osu!:** quét `osu!/Songs`, bắt Clipboard từ osu! Editor (không tự động ghi đè), đọc `skin.ini` và skin tùy chỉnh.
- **Hiệu năng:** chế độ Tự động / Đầy đủ / Máy yếu (Lite); giao diện Dark/Light, accent Hồng / Xanh / HEX tùy chỉnh; song ngữ Việt / Anh.

---

## 2. Bắt đầu nhanh

### 2.1 Yêu cầu hệ thống

- **Windows 10/11 (64-bit)** với **Microsoft Edge WebView2 Runtime** (Windows 11 có sẵn; Windows 10 có thể cần cài nếu chưa có).
- **RAM:** từ 9 GB trở lên và trên 4 luồng CPU để dùng chế độ Đầy đủ; máy nhỏ hơn sẽ được tự động chuyển sang chế độ **Lite** (xem [mục 11](#11-hiệu-năng--chế-độ-lite)).
- **Dung lượng:** đủ chỗ cho thư mục `data/` (pattern JSON và ảnh screenshot đính kèm).

### 2.2 Tải và chạy bản phát hành `v0.1.0-beta`

1. Tải gói phát hành từ trang **Releases** của dự án và giải nén (nếu là file nén). Khi tự build bằng PyInstaller, file chạy nằm tại `dist\osu_pattern_manager\osu_pattern_manager.exe`.
2. Chạy `osu_pattern_manager.exe`. Không cần cài đặt, không ghi vào registry, không cần quyền Administrator.

### 2.3 Vượt Windows SmartScreen

Bản `v0.1.0-beta` là bản beta **chưa ký số (unsigned)**, nên Windows có thể hiện hộp thoại xanh *“Windows protected your PC”* với thông báo *“Microsoft Defender SmartScreen prevented an unrecognized app from starting”*.

1. Trong hộp thoại SmartScreen, bấm **More info**.
2. Bấm **Run anyway** để mở ứng dụng.
3. Nếu file vừa tải bị Windows khóa: chuột phải vào file → **Properties** → tích **Unblock** → **OK**, rồi chạy lại.

> **Chỉ bỏ qua cảnh báo khi bạn tải file từ nguồn phát hành chính thức.** Không tắt toàn bộ Microsoft Defender. Nếu không chắc chắn về nguồn gốc file, hãy dừng lại và kiểm tra mã băm hoặc tự build từ mã nguồn.

### 2.4 Thư mục `data/` được tạo tự động

Ngay lần chạy đầu tiên (và cả khi chạy từ mã nguồn), ứng dụng tự tạo thư mục `data/` **ngay cạnh file `.exe`** (hoặc cạnh thư mục gốc dự án khi chạy `python main.py`). Thư mục này không nằm trong thư mục tạm và không phụ thuộc vào thư mục làm việc hiện tại.

```text
osu_pattern_manager.exe
data/
  patterns.json     # toàn bộ pattern trong thư viện
  settings.json     # cài đặt giao diện, hiệu năng, skin, thư mục...
  images/           # ảnh screenshot đính kèm
  app.log           # log UTF-8 (tự xoay vòng 1 MB × 2)
  app.log.1
  app.log.2
```

| Mục | Nội dung |
| --- | --- |
| `data/patterns.json` | Toàn bộ pattern: tiêu đề, thư mục, BPM, CS, tags, ghi chú, nguồn beatmap, hit objects, hit objects “before” (Ghost), fingerprint và tên file screenshot. |
| `data/settings.json` | Cài đặt giao diện (theme, accent, ngôn ngữ, scale), hiệu năng, trạng thái bật/tắt hiển thị canvas, clipboard tự động, skin, thư mục Songs/Skins và timestamp / file `.osu` gần nhất. |
| `data/images/` | Ảnh screenshot đính kèm cho pattern, được sao chép vào đây với tên tự sinh. |
| `data/app.log` | Log UTF-8 của ứng dụng; khi đạt 1 MB sẽ tự xoay vòng, giữ tối đa 2 bản sao (`app.log.1`, `app.log.2`). |

> **Lần chạy đầu tiên:** bản đóng gói seed dữ liệu từ bản `data/` đi kèm (pattern mẫu, cài đặt mặc định). Các lần chạy sau đọc trực tiếp từ `data/` cạnh file `.exe`. Muốn sao lưu hoặc chuyển sang máy khác, chỉ cần sao chép cả thư mục `data/` và giữ nó cạnh file `.exe`.

### 2.5 Chạy từ mã nguồn (tùy chọn)

Yêu cầu: **Python 3.10+** và **Node.js LTS** (chỉ cần khi build frontend).

```powershell
# 1. Cài dependency Python
pip install -r requirements.txt

# 2. Build frontend (một lần, hoặc sau mỗi lần sửa frontend)
cd frontend
npm install
npm run build

# 3. Chạy ứng dụng
cd ..
python main.py
```

Chế độ phát triển giao diện với HMR: chạy `npm run dev` trong thư mục `frontend/` (mặc định `http://localhost:5173`), sau đó chạy `python main.py --dev http://localhost:5173`. Khi mở frontend trực tiếp trong trình duyệt thường (không có cầu nối Python), giao diện tự chuyển sang mock backend lưu trong `localStorage`.

### 2.6 Bắt đầu trong 60 giây

1. Bấm `+ Mới` (hoặc `Ctrl+N`) để tạo pattern, hoặc mở `14 Presets` để nạp sẵn kỹ thuật mẫu.
2. Chỉnh sửa trên canvas: kéo object, đổi thông số ở tab `Biến đổi`, hoặc dán hit object vào tab `Raw HitObjects`.
3. Bấm `Lưu` (hoặc `Ctrl+S`) để ghi pattern vào `data/patterns.json`.
4. Mở tab `Xuất / Tiêm .osu`, chọn beatmap đích, nhập timestamp và bấm `Xuất / Tiêm vào .osu`.

---

## 3. Giao diện & vùng làm việc

![Bố cục cửa sổ osu! Pattern Manager: TopBar, Sidebar thư viện, Canvas 512×384 với thanh phát lại và Inspector 5 tab](./assets/app_layout_overview.png)

*Hình 1. Bố cục cửa sổ: TopBar (Mới, Lưu, Nhân bản, Xóa, 14 Presets, Nhập, Xuất, hiệu năng, ngôn ngữ, theme, Cài đặt) · Sidebar thư viện · Canvas 512×384 · Inspector 5 tab · thanh phát lại.*

### 3.1 TopBar — thao tác toàn cục

| Nút / thành phần | Chức năng |
| --- | --- |
| `+ Mới` | Mở hộp thoại tạo pattern mới (tiêu đề gợi ý `New Pattern`, BPM 180, CS lấy từ cài đặt, hit objects mặc định 2 nốt). |
| `Lưu` | Lưu pattern đang chọn vào `data/patterns.json` (tương đương `Ctrl+S`). |
| `Nhân bản` | Sao chép pattern đang chọn thành bản mới và chọn ngay bản sao. |
| `Xóa` | Xóa pattern đang chọn sau khi xác nhận. |
| `14 Presets` | Mở thư viện kỹ thuật mapping mẫu (xem [mục 7](#7-tạo-preset-nhập--xuất)). |
| `Nhập` / `Xuất` | Mở hộp thoại nhập / xuất dữ liệu (JSON, `.osupack`, `.osu`, clipboard, HTML Offline, TXT). |
| Chọn hiệu năng | `Hiệu năng: Tự động` / `Đầy đủ` / `Máy yếu`; khi Lite bật sẽ hiện chip `LITE`. |
| `VI` / `EN` | Chuyển ngôn ngữ giao diện tức thì và lưu vào `settings.json`. |
| Theme & `Cài đặt` | Đổi nhanh Dark/Light và mở hộp thoại Cài đặt (giao diện, accent, hiệu năng, skin, ngôn ngữ, scale). |
| Trạng thái lưu | `Sẵn sàng` → `Đã lưu lúc HH:MM`, hoặc `● Chưa lưu` khi có thay đổi chưa ghi xuống đĩa. |

### 3.2 Sidebar, Canvas & Inspector

- **Sidebar:** ô tìm kiếm, cây thư mục, bộ lọc và danh sách pattern — chi tiết ở [mục 4](#4-thư-viện-pattern).
- **Canvas & thanh phát lại:** sân chơi 512×384 với lưới, flow, số thứ tự, khoảng cách, Ghost Before và skin; bên dưới là thanh phát lại — chi tiết ở [mục 5](#5-canvas--chỉnh-sửa).
- **Inspector 5 tab:**
  - `Chi tiết` — metadata, tag gợi ý, thống kê phân tích, ảnh screenshot, nút Lưu / Xóa.
  - `Biến đổi` — xoay, scale, lật, dịch, đổi BPM/offset, resnap, combo, hitsound và xem trước.
  - `Nhập / Tiêm .osu` — nạp & trích xuất `.osu`, bắt clipboard, quét Songs, kiểm tra trùng lặp và tiêm.
  - `Xuất / Tiêm .osu` — tiêm pattern hiện tại vào beatmap theo timestamp, xem trước và hoàn tác.
  - `Raw HitObjects` — soạn thảo văn bản `[HitObjects]` trực tiếp, kiểm tra lỗi cú pháp, copy.

> **Mẹo:** mọi thay đổi trên canvas, tab Biến đổi hay Raw đều cập nhật ngay vào pattern đang mở — nhưng chỉ được ghi vào `patterns.json` khi bạn bấm `Lưu` hoặc nhấn `Ctrl+S`.

### 3.3 Tab Chi tiết (Details)

- **Metadata:** Tiêu đề, Thư mục, BPM, CS, Nguồn beatmap, Tags (cách nhau dấu phẩy), Ghi chú / Mô tả.
- **Gợi ý tag:** các chip tag gợi ý theo phân tích pattern, bấm để thêm nhanh.
- **Thống kê phân tích:** tổng object; Circle / Slider / Spinner; thời lượng; mật độ; khoảng cách TB / Min / Max; góc TB; nhịp chính / loại archetype; fingerprint. Thống kê tự cập nhật sau khi bạn sửa hit objects hoặc BPM.
- **Ảnh screenshot đính kèm:** `Chọn file...` (PNG, JPG, JPEG, WEBP, BMP), `Dán clipboard` (ảnh trong Clipboard), `Phóng to` (mở lightbox), `Xóa ảnh`. Ảnh được sao chép vào `data/images/`.
- **Lưu thay đổi (`Ctrl+S`)** và **Xóa pattern** (có xác nhận).

---

## 4. Thư viện Pattern

### 4.1 Tìm kiếm

- Ô *“Tìm tiêu đề, tag, mô tả, BPM...”* lọc sau 120 ms gõ phím theo **tiêu đề, tên thư mục, tags, ghi chú, nguồn beatmap và BPM**.
- Nhấn `Ctrl+F` để đưa con trỏ vào ô tìm kiếm và bôi đen nội dung hiện có.
- Dòng `{shown}/{total} pattern` cho biết số pattern đang hiển thị trên tổng số.

### 4.2 Thư mục (Bộ sưu tập)

- Mặc định gồm `Tất cả`, `Chưa phân loại` và các thư mục mẫu: `Formations`, `Jumps`, `Streams & Rhythm`, `Sliders`, `Reference`.
- Nút `+` cạnh tiêu đề tạo thư mục mới (tên trùng sẽ bị từ chối).
- Di chuột vào thư mục để thấy nút `Đổi tên` / `Xóa`. **Xóa thư mục không xóa pattern** — các pattern bên trong được chuyển về `Chưa phân loại`.
- Mỗi thẻ pattern có ô chọn nhanh *“Chuyển vào thư mục”* để đổi thư mục mà không cần mở Inspector.

### 4.3 Bộ lọc

| Bộ lọc | Giá trị |
| --- | --- |
| `Tag` | Chỉ hiện pattern có chứa tag được chọn. |
| `Loại` | `Tất cả`, `Circle`, `Slider`, `Stream`, `Jump`, `Tech`, `Spinner`. |
| `BPM từ` / `đến` | Khoảng BPM tối thiểu / tối đa. |
| `Chỉ có screenshot` | Chỉ hiện pattern đã đính kèm ảnh. |
| `Xóa lọc` | Đặt lại toàn bộ bộ lọc về mặc định. |

### 4.4 Thẻ pattern & phân trang

- Mỗi thẻ hiển thị chấm màu theo loại pattern, tiêu đề, BPM, thư mục, biểu tượng ảnh (nếu có), tối đa 4 tag kèm `+N`, và ô chuyển thư mục nhanh.
- Danh sách phân trang **50** mục một lần; nút `Xem thêm (+N)` tải thêm phần còn lại.
- Chọn thẻ bằng chuột, hoặc dùng `Tab` tới thẻ rồi nhấn `Enter` / `Space`.
- Khi không có kết quả, sidebar hiện *“Không có pattern phù hợp bộ lọc.”*

---

## 5. Canvas & chỉnh sửa

Canvas mô phỏng đúng sân chơi osu!standard **512×384** (gốc tọa độ trên-trái). Bạn có thể kéo thả hit object, kéo anchor của slider, chọn vùng, pan/zoom, xem trước chuyển động và nghe thử hitsound.

### 5.1 Thanh công cụ canvas

| Điều khiển | Chức năng |
| --- | --- |
| `Lưới` | Bật/tắt lưới chia ô sân chơi. |
| `Flow` | Vẽ đường nối thứ tự các hit object. |
| `Số thứ tự` | Hiện số thứ tự từng hit object. |
| `Khoảng cách` | Hiện khoảng cách giữa các cặp hit object liên tiếp. |
| `Ghost Before` | Hiện lớp hit object “trước khi biến đổi” (`before_hit_objects`, preset, hoặc trạng thái trước khi áp dụng biến đổi) để so sánh. |
| `Snap` | `Tắt`, `1/4`, `1/8`, `1/12`, `1/16` — bước snap theo beat khi kéo object. |
| `Hoàn tác` / `Làm lại` | Undo / Redo (tối đa 100 bước) cho các thao tác trên canvas. |
| `Nhân bản obj` / `Xóa obj` | Sao chép hoặc xóa các hit object đang chọn. |
| `Đặt lại góc nhìn` | Đưa zoom về 100% và căn lại sân chơi. |
| `Skin nhanh` | Đổi nhanh skin osu! đang dùng ngay trên canvas (khi đã cấu hình thư mục Skins). |

### 5.2 Thao tác chuột

| Thao tác | Kết quả |
| --- | --- |
| Click hit object | Chọn một hit object. |
| `Shift` / `Ctrl` / `Meta` + click | Chọn cộng dồn (thêm/bớt hit object khỏi vùng chọn). |
| Kéo trên vùng trống | Chọn vùng (marquee) các hit object nằm trong khung. |
| Kéo hit object đang chọn | Di chuyển; nếu Snap khác `Tắt`, tọa độ được làm tròn về lưới thời gian tương ứng. |
| Kéo anchor của slider đang chọn | Di chuyển điểm điều khiển / điểm cuối của slider. |
| Giữ `Space` + kéo chuột trái, hoặc kéo chuột giữa / chuột phải | Pan (di chuyển góc nhìn). |
| Lăn con lăn | Zoom quanh vị trí con trỏ (mỗi nấc ×1.12, giới hạn 35%–800%). |

### 5.3 Bàn phím trên canvas

Phím tắt canvas chỉ hoạt động khi tiêu điểm không nằm trong ô nhập liệu / textarea / select. Bảng đầy đủ ở [mục 12](#12-phím-tắt).

| Phím | Hành động |
| --- | --- |
| `Ctrl+Z` | Hoàn tác thao tác canvas gần nhất. |
| `Ctrl+Shift+Z` hoặc `Ctrl+Y` | Làm lại thao tác vừa hoàn tác. |
| `Ctrl+D` | Nhân bản hit object đang chọn, dời về sau một khoảng `max(120 ms, 60000 / BPM)`. |
| `Ctrl+A` | Chọn toàn bộ hit object (bỏ qua khi đang xem trước biến đổi). |
| `Delete` / `Backspace` | Xóa hit object đang chọn. |
| `Esc` | Bỏ chọn toàn bộ. |

### 5.4 Thanh phát lại (Playback)

| Điều khiển | Mô tả |
| --- | --- |
| `Phát` / `Tạm dừng` | Bắt đầu / tạm dừng phát lại pattern từ vị trí timeline hiện tại. |
| `Dừng` | Dừng và đưa timeline về đầu pattern. |
| `Lặp` | Lặp lại pattern khi phát hết. |
| `Tốc độ` | `0.5×`, `0.75×`, `1×`, `1.25×`, `1.5×`. |
| `Âm` | Bật/tắt tiếng hitsound tổng hợp (normal, whistle, finish, clap) qua Web Audio API. |
| Thanh âm lượng + timeline | Chỉnh âm lượng và kéo tới thời điểm bất kỳ; thời gian hiện dạng `{cur} / {total} ms`. |

Thời lượng hiển thị trước (preempt) của hit object trong preview là `clamp(beatLength × 1.5, 450 ms, 1400 ms)` theo BPM hiện tại.

### 5.5 Thanh trạng thái

- **Đang chọn:** số lượng hit object được chọn.
- **Cặp đang chọn:** `Δ dist px · góc ° · dt ms` giữa hai hit object liên tiếp.
- **Tọa độ chuột** theo hệ 512×384 và **% zoom** hiện tại.
- Khi pattern trống: *“Chưa có HitObjects hợp lệ. Hãy chọn pattern hoặc dán dữ liệu ở tab Raw.”*

---

## 6. Biến đổi & Raw

### 6.1 Thao tác nhanh

Bốn nút một chạm: `Lật X`, `Lật Y`, `Xoay +90°`, `Xoay -90°` — áp dụng ngay cho pattern (có thể hoàn tác qua Undo của canvas).

### 6.2 Tùy chọn biến đổi

| Trường | Ý nghĩa | Mặc định |
| --- | --- | --- |
| `Xoay (độ)` | Xoay quanh tâm sân chơi. | `0` |
| `Tỷ lệ (Scale)` | Phóng to / thu nhỏ quanh tâm. | `1` |
| `Dịch X (px)` / `Dịch Y (px)` | Tịnh tiến theo trục X / Y. | `0` |
| `Lật ngang (Mirror X)` / `Lật dọc (Mirror Y)` | Lật gương qua trục tung / trục hoành. | Tắt |
| `BPM gốc` / `BPM đích` | Co giãn thời gian theo tỷ lệ BPM gốc / BPM đích. | Trống |
| `Offset đích (ms)` | Dời toàn bộ pattern để hit object đầu tiên bắt đầu tại mốc này. | Trống |
| `Resnap Divisor` | `Giữ nguyên`, 1, 2, 3, 4, 6, 8, 12, 16 — làm tròn thời gian theo lưới beat. | Giữ nguyên |
| `Giữ trong vùng 512×384` | Kẹp tọa độ sau biến đổi vào trong sân chơi. | Bật |
| `Giữ hình dáng slider` | Bảo toàn hình học slider khi biến đổi. | Bật |
| `Chế độ Combo` | `Giữ nguyên`, `Bỏ New Combo`, `NC ở note đầu`, `NC xen kẽ`. | Giữ nguyên |
| `Hitsound` | `Giữ nguyên`, `Bỏ custom sample`, `Xóa toàn bộ`. | Giữ nguyên |

### 6.3 Xem trước & áp dụng

- `Xem trước`: vẽ kết quả dự kiến lên canvas (kèm lớp Ghost Before để so sánh) mà chưa ghi vào pattern; hiện nhãn *“Đang xem trước biến đổi (bấm Áp dụng để lưu)”*.
- `Hủy xem trước`: bỏ bản xem trước, trở về trạng thái hiện tại.
- `Áp dụng (có Undo)`: ghi kết quả vào pattern đang mở; trạng thái trước đó được lưu làm Ghost Before và có thể hoàn tác bằng Undo của canvas.

### 6.4 Tab Raw HitObjects

| Nút | Chức năng |
| --- | --- |
| `Đồng bộ → Canvas` | Phân tích văn bản hiện tại và nạp vào canvas (báo số object đã đồng bộ). |
| `← Lấy từ Canvas` | Lấy nội dung hit object hiện tại từ canvas về ô văn bản. |
| `Kiểm tra lỗi` | Chạy phân tích cú pháp: báo *“Hợp lệ: N object, 0 lỗi.”* hoặc liệt kê tối đa 20 lỗi. |
| `Copy text` | Sao chép toàn bộ văn bản vào Clipboard (có thông báo). |

Định dạng mỗi dòng: `x,y,time,type,hitSound,objectParams`. Với slider, `objectParams` bắt đầu bằng `curveType|points,slides,length,edgeSounds,edgeSets`; với spinner là `endTime`. Bạn có thể dán trực tiếp các dòng copy từ osu! Editor.

---

## 7. Tạo, Preset, Nhập & Xuất

### 7.1 Tạo pattern mới

Bấm `+ Mới` hoặc nhấn `Ctrl+N`:

| Trường | Mặc định / ràng buộc |
| --- | --- |
| `Tiêu đề` | Gợi ý `New Pattern`; nếu để trống cũng dùng `New Pattern`. |
| `Thư mục` | Thư mục đang chọn trong Sidebar (nếu là thư mục tùy chỉnh), ngược lại để trống (Chưa phân loại). |
| `BPM` | Mặc định `180`; phải là số dương (hoặc để trống). |
| `CS` | Lấy theo `default_cs` trong cài đặt (mặc định `4`), kẹp trong khoảng 0–10. |
| `Tags` | Cách nhau bằng dấu phẩy. |
| `HitObjects` | Hai nốt mặc định: `192,192,1000,5,0,0:0:0:0:` và `320,192,1167,1,0,0:0:0:0:` — có thể thay bằng dữ liệu của bạn. |

`Nhân bản` tạo bản sao pattern đang chọn; `Xóa` hỏi xác nhận trước khi xóa. Pattern trùng fingerprint sẽ hiện cảnh báo khi nhân bản / nạp preset / nhập file.

### 7.2 14 Presets — osu! Wiki Mapping Techniques

Hộp thoại `14 Presets` liệt kê 14 kỹ thuật theo nhóm, kèm mô tả và ảnh xem trước canvas. Bạn có thể `Chọn tất cả` / `Bỏ chọn`, bật `Hiển thị Before (Ghost)` để so sánh trước–sau, rồi `Nạp mục đã chọn` hoặc `Nạp tất cả 14`. Preset trùng ID hoặc fingerprint với pattern đã có sẽ tự động được bỏ qua.

| Nhóm | Preset |
| --- | --- |
| **Formations** | Blanket Combos · Flower Combos · Star Formations · Diamond / Square Formation |
| **Jumps** | Anti-Jumps · Endpoint Slider Jumps · Orbital Sliders |
| **Streams & Rhythm** | Accelerated Spacing · 15 Degree Patterns · Zig-Zag Streams |
| **Sliders** | Wave Sliders · Parallel Sliders |
| **Spinners** | Pre/Post-Spinner Note |
| **Unrankable** | Stack Zero / Unrankable Ref |

> Preset chỉ mang tính tham khảo kỹ thuật; hãy kiểm tra lại theo tiêu chí ranking hiện hành của osu! trước khi dùng trong beatmap thật.

### 7.3 Nhập dữ liệu

| Nguồn | Định dạng / hành vi |
| --- | --- |
| `Nhập file JSON (.json)` | Nạp danh sách pattern từ file JSON của ứng dụng. |
| `Nhập gói .osupack (.zip)` | Nạp gói ZIP kèm ảnh screenshot. |
| `Trích xuất từ file .osu` | Lấy các hit object osu!standard từ beatmap. |
| `Dán từ osu! Editor Clipboard` | Đọc trực tiếp nội dung đang có trong Clipboard (hit object hoặc timestamp). |

Tùy chọn `Tự động bỏ qua pattern trùng fingerprint` (bật mặc định) giúp nhập nhiều lần không tạo bản trùng; thông báo cho biết số pattern đã nhập và số bị bỏ qua.

### 7.4 Xuất dữ liệu

| Định dạng | Nội dung |
| --- | --- |
| `HTML Offline (tự chứa ảnh & SVG Base64)` | Báo cáo HTML một file, ảnh nhúng Base64 — mở được không cần mạng. Có trường `Tiêu đề báo cáo HTML` (mặc định `osu! Pattern Library Export`). |
| `JSON (.json)` | Dữ liệu thư viện đầy đủ để sao lưu hoặc nhập lại. |
| `Gói .osupack (ZIP kèm ảnh)` | Gói ZIP chứa pattern và ảnh screenshot đính kèm. |
| `Raw HitObjects (.txt)` | Văn bản hit object thuần để dán vào osu! Editor hoặc công cụ khác. |

Phạm vi xuất: `Chỉ pattern đang chọn`, `Danh sách đang lọc (N)`, hoặc `Toàn bộ thư viện (N)`.

---

## 8. Xuất / Tiêm .osu theo timestamp

Đây là quy trình chính để đưa pattern đang mở vào beatmap: chọn file `.osu` đích, nhập timestamp lấy từ osu! Editor, xem trước vùng bị thay thế, tiêm và tải lại map. Mỗi lần tiêm luôn tạo `.osu.bak` và có thể hoàn tác.

![Quy trình 4 bước Xuất / Tiêm .osu theo timestamp và các định dạng timestamp](./assets/export_inject_workflow.png)

*Hình 2. Quy trình 4 bước: chọn file `.osu` đích → nhập timestamp → xem trước vùng thay thế → tiêm & tải lại map. Kèm bảng định dạng timestamp và nhắc `.osu.bak`.*

### 8.1 Các bước

1. **Chọn file `.osu` đích** — bấm `Chọn file .osu...`, hoặc quét thư mục `osu!/Songs`, tìm beatmap / difficulty rồi bấm `Dùng beatmap này`. File đích được ghi nhớ cho lần sau; nếu file đã lưu không còn tồn tại, ứng dụng cảnh báo.
2. **Nhập timestamp** — gõ trực tiếp, hoặc copy timestamp trong osu! Editor để ứng dụng tự điền (nút `Dùng timestamp này` trên toast hoặc ô timestamp tự nhận giá trị từ Clipboard).
3. **Chọn tùy chọn** — `Đặt New Combo (NC) ở note đầu tiên` (bật mặc định, được ghi nhớ).
4. **Xem trước** — khung xem trước cập nhật sau ~150 ms, hiển thị thời điểm bắt đầu / kết thúc, số hit object sẽ tiêm và số hit object hiện có sẽ bị thay thế.
5. **Tiêm** — bấm `Xuất / Tiêm vào .osu`. Nếu có hit object bị thay thế, hộp thoại xác nhận `Tiêm & thay thế` xuất hiện.
6. **Tải lại trong osu! Editor** — nhấn `Ctrl+Shift+L` hoặc đóng không lưu rồi mở lại (**đừng nhấn `Ctrl+S` trước khi tải lại**).

> **`Ctrl+Shift+L` là phím tắt của osu! Editor, không phải của ứng dụng.** Nếu bạn đang mở beatmap trong osu! Editor và nhấn `Ctrl+S` sau khi tiêm, editor có thể ghi đè lên file vừa sửa. Hãy tải lại bản đồ trước khi lưu bất cứ thứ gì.

### 8.2 Định dạng timestamp được chấp nhận

| Định dạng | Ví dụ | Kết quả |
| --- | --- | --- |
| `MM:SS:mmm` | `00:42:050` | 42 giây 50 ms = 42.050 ms |
| Kèm nhóm combo và dấu gạch | `00:42:050 (1,2,3) - ` | Vẫn hiểu là 42.050 ms (phần `(1,2,3) -` được bỏ qua) |
| Dạng ngắn 2 chữ số thập phân | `0:42:05` | 0:42 + 5 × 10 ms = 42.050 ms |
| Dạng chấm thập phân | `0:42.050` · `1:05.5` | 42.050 ms · 65.500 ms |
| Số mili giây thuần | `42050` | 42.050 ms (chỉ nhập thủ công) |

- Phần thập phân 1 chữ số ×100, 2 chữ số ×10, 3 chữ số là mili giây; số giây lớn hơn 59 bị từ chối.
- Chuỗi thời gian phải nằm trên một dòng; `(1,2,3) -` ở cuối được bỏ qua.
- Clipboard tự động chỉ nhận diện timestamp có dấu `:` (nên `42050` không tự động điền). Cùng một timestamp lặp lại sẽ không hiện lại toast.
- Nếu Clipboard chứa hit object (`x,y,time,...`), ứng dụng ưu tiên phân loại là hit object thay vì timestamp.

### 8.3 Điều gì xảy ra khi tiêm?

- **Dời pattern:** hit object đầu tiên được dời tới đúng `target_ms`; khoảng cách tương đối giữa các object được giữ nguyên (spinner được dời cả thời điểm kết thúc). Thời gian âm sẽ báo lỗi.
- **Vùng thay thế:** từ `target_ms` đến thời điểm bắt đầu muộn nhất của pattern sau khi dời; **mọi** hit object hiện có trong khoảng đóng này bị gỡ và thay bằng pattern. Comment và các dòng không phải hit object được giữ nguyên; danh sách hit object được sắp xếp tăng dần theo thời gian.
- **New Combo:** khi bật, chỉ hit object đầu tiên được đặt bit New Combo (các bit New Combo cũ trên những note còn lại được xóa).
- **Sao lưu:** luôn tạo `<tên-file>.osu.bak` bằng cách sao chép nguyên trạng file gốc trước khi ghi; sau đó ghi file tạm và thay thế atomic. Kiểu xuống dòng CRLF/LF của file gốc được giữ nguyên.
- **Hoàn tác:** nút `Hoàn tác lần tiêm gần nhất` chỉ bật khi tồn tại file `.osu.bak` cạnh file đích; bấm vào sẽ khôi phục file đích từ `.osu.bak` nguyên vẹn từng byte. Mỗi lần tiêm mới ghi đè file `.osu.bak`, nên chỉ hoàn tác được lần tiêm gần nhất.

---

## 9. Nhập / Tiêm .osu & Clipboard

Tab `Nhập / Tiêm .osu` gom các công cụ hai chiều với beatmap.

### 9.1 Nạp & trích xuất từ file .osu

- `Chọn file .osu...` để nạp beatmap; ứng dụng đọc BPM, CS, nguồn beatmap và nội dung file.
- Nhập `Từ (ms)` / `Đến (ms)` để giới hạn khoảng thời gian (để trống = toàn bộ).
- `Trích xuất vào pattern`: thay hit object của pattern đang mở bằng phần đã trích xuất và cập nhật metadata BPM / CS / nguồn beatmap. Nếu chưa có pattern nào, ứng dụng tạo pattern mới.
- `Trích xuất thành pattern mới`: luôn tạo pattern mới từ vùng đã chọn.

### 9.2 Bắt Clipboard từ osu! Editor

- Theo dõi Clipboard chạy nền bằng Windows API (không mở cửa sổ console), kiểm tra khoảng 250 ms một lần.
- `Tự động theo dõi Clipboard (Ctrl+C trong Editor)`: khi bật, mỗi lần bạn copy hit object hoặc timestamp trong osu! Editor, ứng dụng hiện toast / banner gợi ý — **không tự động ghi đè pattern**. Bạn phải bấm `Nạp vào Pattern` (hit object) hoặc `Dùng timestamp này` (timestamp) thì thay đổi mới được áp dụng.
- `Import từ Clipboard`: nạp thủ công nội dung Clipboard hiện tại. Hit object được nạp vào pattern đang mở (hoặc tạo mới nếu chưa có); timestamp chỉ dùng được khi đã nạp file `.osu` tương ứng — khi đó ứng dụng trích xuất các hit object trong cùng nhóm combo tại mốc đó.
- Banner Clipboard có nút `Nạp vào Pattern`, `Bỏ qua`; khi Clipboard chỉ có timestamp, ứng dụng giải thích rằng cần copy trực tiếp hit object hoặc mở file `.osu` tương ứng.

### 9.3 Quét thư mục osu!/Songs

- `Tự dò` tìm thư mục Songs theo các vị trí phổ biến (ví dụ `%LOCALAPPDATA%\osu!\Songs`, `C:\osu!\Songs`, `D:\osu!\Songs`, `X:\Games\osu!\Songs`, `~/osu!\Songs`...); `Chọn...` để chỉ định thủ công.
- `Quét` chỉ đọc phần đầu `[General]` / `[Metadata]` của các file `.osu` và chỉ giữ beatmap osu!standard, nên rất nhanh kể cả với thư viện lớn.
- Ô `Tìm beatmap / difficulty...` lọc danh sách; chọn một dòng rồi bấm `Mở file đã chọn`.

### 9.4 Kiểm tra trùng lặp & Tiêm

`Kiểm tra trùng lặp` so sánh pattern hiện tại với beatmap đã nạp và đánh dấu các mốc thời gian chồng lấn / trùng timestamp trực tiếp trên canvas.

| Chế độ inject | Hành vi |
| --- | --- |
| `Thay thế trong khoảng thời gian trùng` (mặc định) | Gỡ các hit object hiện có trong khoảng thời gian của pattern được tiêm (mở rộng thêm 2 ms mỗi phía) rồi chèn pattern. |
| `Nối thêm (giữ nguyên hit object cũ)` | Giữ toàn bộ hit object cũ và thêm pattern vào. |
| `Thay thế toàn bộ [HitObjects]` | Thay toàn bộ nội dung mục `[HitObjects]` bằng pattern. |

- `Inject trực tiếp (tự tạo .osu.bak)`: ghi thẳng vào file `.osu` đang nạp (hoặc mở hộp thoại chọn file nếu chưa nạp), luôn tạo `.osu.bak` trước khi ghi, rồi nạp lại file để lần thao tác sau dùng nội dung mới.
- `Xuất bản sao .osu...`: lưu kết quả ra file mới (gợi ý tên `<tên-map>_patched.osu`). Nếu file đầu ra đã tồn tại, ứng dụng sao lưu nó thành `.osu.bak` trước khi ghi đè; nếu là file mới thì không cần sao lưu.
- Sau khi tiêm, canvas xóa các đánh dấu trùng lặp; nếu phát hiện chồng lấn, ứng dụng cảnh báo thêm.

> **Khác với tab Xuất / Tiêm .osu:** tab đó dời pattern tới một timestamp cụ thể và thay thế đúng khoảng `[timestamp → hết pattern]`, kèm xem trước và hoàn tác. Tab `Nhập / Tiêm .osu` tiêm theo **thời gian gốc của pattern** với 3 chế độ và không có nút hoàn tác riêng — hãy dùng `.osu.bak` nếu cần khôi phục thủ công.

---

## 10. Skin & Cài đặt

Hộp thoại `Cài đặt` (nút trên TopBar) quản lý giao diện, ngôn ngữ, tỷ lệ hiển thị, chế độ hiệu năng và skin osu! tùy chỉnh. Mọi thay đổi được lưu ngay vào `data/settings.json`.

### 10.1 Giao diện

| Tùy chọn | Chi tiết |
| --- | --- |
| `Chế độ hiển thị` | `Tối` (mặc định) hoặc `Sáng`; cũng có thể đổi nhanh bằng nút theme trên TopBar. |
| `Hiệu ứng chuyển cảnh mượt (~150ms)` | Bật/tắt transition màu sắc. Trong chế độ Lite, tùy chọn này bị khóa và hiện nhãn `· LITE`. |
| `Màu chủ đạo (Accent)` | `Hồng` (mặc định), `Xanh`, hoặc `Màu tùy chỉnh`: bộ chọn màu + ô nhập `#RGB` / `#RRGGBB` + swatch nhanh `#22C55E`, `#F59E0B`, `#FFFFFF`, `#A78BFA`, `#F97316`. Mã HEX sai định dạng sẽ bị từ chối kèm thông báo. |
| `Ngôn ngữ` | `Tiếng Việt` / `English` — đổi ngay lập tức toàn bộ nhãn giao diện; cũng có nút `VI`/`EN` nhanh trên TopBar. |
| `Tỷ lệ giao diện (Scale)` | `Tự động`, `90%`, `100%`, `110%`, `125%`. |

### 10.2 Custom Skin (osu!)

1. **Thư mục Skins** — bấm `Chọn thư mục Skins...`, hoặc để ứng dụng tự dò `%LOCALAPPDATA%\osu!\Skins`. Nhãn `Tự dò` cho biết đường dẫn được phát hiện tự động.
2. **Chọn skin** — bấm `Quét lại danh sách Skin` rồi chọn trong danh sách `Skin đang dùng`; `Về mặc định` quay lại skin dựng sẵn của ứng dụng. Ứng dụng liệt kê mọi thư mục con; skin không có `hitcircle.png` / `hitcircle@2x.png` được ghi chú `(thiếu hitcircle)`.
3. **Màu Combo** — bật `Lấy màu Combo từ skin.ini` để dùng các màu `Combo1..8` trong mục `[Colours]`; nếu tắt hoặc `skin.ini` không có màu, ứng dụng dùng bảng màu osu! mặc định. Dòng trạng thái cho biết `skin.ini có N màu combo`.
4. **Xem trước** — khung preview 128×56 hiển thị hitcircle, số combo và màu đang áp dụng, kèm chip `HD`/`1x` và `LITE`/`NORMAL`.

Sau khi cấu hình, thanh công cụ canvas có thêm ô `Skin nhanh` để đổi skin mà không cần mở Cài đặt.

Ứng dụng nhận diện các file `hitcircle`, `hitcircleoverlay`, `approachcircle`, `cursor`, `sliderb` / `sliderslide` / `sliderfollowcircle`... cùng bộ chữ số combo theo `[Fonts] HitCirclePrefix`, và tôn trọng `HitCircleOverlayAboveNumber`. Ở chế độ Đầy đủ, ứng dụng ưu tiên ảnh `@2x` (HD); ở chế độ Lite, ứng dụng ưu tiên ảnh `1x` và thu nhỏ ảnh quá khổ (xem [mục 11](#11-hiệu-năng--chế-độ-lite)). Skin thiếu một số thành phần vẫn dùng được: phần thiếu sẽ fallback về cách vẽ mặc định của ứng dụng.

---

## 11. Hiệu năng & chế độ Lite

Chế độ hiệu năng điều chỉnh độ nét canvas, tốc độ phát lại, hiệu ứng giao diện và cách tải skin. Chọn ở ô `Hiệu năng` trên TopBar hoặc trong `Cài đặt`; khi Lite đang bật, TopBar hiện chip `LITE`.

![So sánh chế độ Đầy đủ và Lite, cùng sơ đồ công thức HitCircleOverlap cho bộ chữ số combo](./assets/lite_vs_normal_and_skin.png)

*Hình 3. Bên trái: bảng so sánh Đầy đủ vs Lite (DPR, FPS, hiệu ứng, skin, giới hạn ảnh). Bên phải: ví dụ căn chữ số combo với `HitCircleOverlap` dương (kéo gần) và âm (giãn ra).*

### 11.1 Ba chế độ

| Chế độ | Khi nào dùng | Hành vi |
| --- | --- | --- |
| `Tự động` (mặc định) | Ứng dụng tự quyết định theo phần cứng. | Bật Lite khi máy có **≤ 4 luồng CPU** hoặc **< 9 GB RAM**; ngược lại dùng Đầy đủ. |
| `Đầy đủ` (`NORMAL`) | Máy khỏe, muốn hình ảnh sắc nét và chuyển cảnh mượt. | DPR tối đa `2`, phát lại tối đa 60 FPS, hiệu ứng CSS đầy đủ, ưu tiên skin `@2x`. |
| `Máy yếu` (`LITE`) | Máy yếu / muốn tiết kiệm tài nguyên. | Khóa DPR `1`, phát lại ~30 FPS, tắt blur/shadow/bo góc, ưu tiên skin `1x`. |

Trong Cài đặt, dưới mục hiệu năng có dòng phần cứng `{cpu} luồng CPU · {ram} GB RAM` và chip `LITE` / `NORMAL` để bạn biết chế độ nào đang có hiệu lực. Mỗi lần đổi chế độ có toast xác nhận.

### 11.2 Lite thay đổi những gì?

- **Canvas:** DPR cố định `1` thay vì tối đa `2` — giảm mạnh số pixel phải tô mỗi khung hình.
- **Phát lại:** nhịp cập nhật `31 ms` (khoảng 32 FPS, UI ghi ~30 FPS) thay vì `requestAnimationFrame` 60 FPS.
- **Giao diện:** tắt transition/animation CSS, bỏ `backdrop-filter`, `box-shadow`, `text-shadow`; bo góc giảm còn `2px`; tùy chọn chuyển cảnh mượt bị khóa (hiện `· LITE`).
- **Skin:** ưu tiên file `1x`; ảnh nào vượt giới hạn sẽ được thu nhỏ bằng Pillow LANCZOS (hitcircle 128 px, hitcircleoverlay 128 px, approachcircle 256 px, mỗi chữ số combo 96 px).

### 11.3 Bộ chữ số Combo & HitCircleOverlap

Khi skin có bộ chữ số combo (theo `[Fonts] HitCirclePrefix`, mặc định `default`), ứng dụng vẽ số combo căn giữa hitcircle và áp dụng `HitCircleOverlap` trong `skin.ini` theo đúng đơn vị của skin:

```text
unitScale   = circleDiameter / 128
overlapPx   = HitCircleOverlap × unitScale
totalWidth  = Σ digitWidth − (n − 1) × overlapPx
startX      = cx − totalWidth / 2
```

- `HitCircleOverlap` dương kéo các chữ số lại gần nhau hơn; giá trị âm giãn chúng ra xa.
- Giá trị được dùng nguyên gốc (có dấu), không bị kẹp; `circleDiameter` phụ thuộc CS hiện tại.
- Thứ tự lớp giữa số và overlay tuân theo `HitCircleOverlayAboveNumber` trong `skin.ini`.

> **Mẹo:** nếu đồ họa skin hiển thị mờ hoặc giật trên máy yếu, hãy chọn `Máy yếu` (Lite). Ngược lại, nếu máy mạnh mà skin trông răng cưa, hãy chắc chắn đang ở `Đầy đủ` để dùng ảnh `@2x` và DPR tối đa 2.

---

## 12. Phím tắt

Bảng dưới đây chỉ gồm các phím tắt **thực sự được xử lý trong mã nguồn ứng dụng**. Trên Windows, `Ctrl` và `Meta` (phím Windows) được xử lý tương đương; tổ hợp có `Alt` không được dùng cho phím tắt toàn cục.

| Phím | Hành động | Phạm vi |
| --- | --- | --- |
| `Ctrl+S` | Lưu pattern đang chọn vào `data/patterns.json`. | Toàn cục |
| `Ctrl+N` | Mở hộp thoại tạo pattern mới (nếu chưa có hộp thoại nào đang mở). | Toàn cục |
| `Ctrl+F` | Đưa con trỏ vào ô tìm kiếm của Sidebar và bôi đen nội dung hiện có. | Toàn cục |
| `Ctrl+Z` | Hoàn tác (undo) thao tác canvas gần nhất. | Canvas |
| `Ctrl+Shift+Z` | Làm lại (redo) thao tác vừa hoàn tác. | Canvas |
| `Ctrl+Y` | Làm lại (redo) — tương đương `Ctrl+Shift+Z`. | Canvas |
| `Ctrl+D` | Nhân bản hit object đang chọn, dời về sau `max(120 ms, 60000 / BPM)`. | Canvas |
| `Ctrl+A` | Chọn toàn bộ hit object (không áp dụng khi đang xem trước biến đổi). | Canvas |
| `Delete` | Xóa các hit object đang chọn. | Canvas |
| `Backspace` | Xóa các hit object đang chọn (giống `Delete`). | Canvas |
| `Esc` | Bỏ chọn toàn bộ hit object trên canvas. | Canvas |
| `Esc` | Đóng hộp thoại đang mở (Cài đặt, Preset, Nhập/Xuất, xác nhận, nhập tên...) hoặc đóng ảnh đang phóng to (lightbox). | Hộp thoại |
| `Enter` | Chọn thẻ pattern đang được focus trong Sidebar. | Sidebar |
| `Space` | Chọn thẻ pattern đang được focus trong Sidebar (giữ `Space` rồi kéo chuột trên canvas để pan). | Sidebar |

Phím tắt canvas bị bỏ qua khi con trỏ đang ở trong ô nhập liệu, textarea hoặc select. **Không có** phím tắt phát/tạm dừng playback hay chuyển pattern trước/sau bằng bàn phím — hãy dùng các nút trên thanh phát lại và danh sách Sidebar.

### 12.1 Thao tác chuột trên canvas

| Thao tác | Kết quả |
| --- | --- |
| `Shift` / `Ctrl` / `Meta` + click | Chọn cộng dồn. |
| Kéo trên vùng trống | Chọn vùng (marquee). |
| Giữ `Space` + kéo chuột trái, hoặc kéo chuột giữa / phải | Pan góc nhìn. |
| Lăn con lăn | Zoom quanh con trỏ (35%–800%). |

> **`Ctrl+Shift+L` không phải phím tắt của ứng dụng.** Đó là phím tắt *tải lại beatmap trong osu! Editor* được nhắc trong thông báo sau khi tiêm.

---

## 13. Xử lý sự cố & FAQ

![Sơ đồ xử lý sự cố: vượt SmartScreen, hoàn tác tiêm .osu từ .osu.bak, và phân loại lỗi theo app.log](./assets/troubleshooting_guide.png)

*Hình 4. Sơ đồ chẩn đoán nhanh: (1) SmartScreen → More info → Run anyway; (2) tiêm nhầm → Hoàn tác lần tiêm gần nhất (khôi phục từ `.osu.bak`); (3) lỗi khác → xem `data/app.log`.*

### 13.1 Chẩn đoán nhanh

| Tình huống | Cách xử lý |
| --- | --- |
| SmartScreen chặn file | Bấm **More info** → **Run anyway**. Nếu vẫn bị khóa, chuột phải file → Properties → Unblock. |
| osu! chưa thấy thay đổi | Trong osu! Editor nhấn `Ctrl+Shift+L` hoặc đóng không lưu rồi mở lại. Đừng nhấn `Ctrl+S` trước khi tải lại. |
| Tiêm nhầm | Mở tab `Xuất / Tiêm .osu`, bấm `Hoàn tác lần tiêm gần nhất` để khôi phục file từ `.osu.bak`. |
| Lỗi khác | Mở `data/app.log` cạnh file `.exe`, xem dòng lỗi cuối cùng. |

### 13.2 FAQ

**Windows hiện “Windows protected your PC” khi mở file .exe — phải làm gì?**
Bản `v0.1.0-beta` chưa được ký số nên Microsoft Defender SmartScreen có thể cảnh báo. Trong hộp thoại xanh, bấm **More info** rồi **Run anyway**. Nếu file vẫn bị chặn, chuột phải file → **Properties** → tích **Unblock** → **OK**. Chỉ làm bước này với file tải từ trang phát hành chính thức; không tắt toàn bộ Microsoft Defender.

**Ứng dụng không mở hoặc chỉ hiện cửa sổ trắng?**
Ứng dụng dùng **Microsoft Edge WebView2 Runtime** để hiển thị giao diện. Windows 11 có sẵn; trên Windows 10 nếu thiếu, hãy cài WebView2 Runtime từ trang chính thức của Microsoft rồi mở lại. Nếu vẫn lỗi, mở `data/app.log` cạnh file `.exe` — dòng lỗi cuối cùng thường cho biết nguyên nhân (thiếu runtime, không ghi được thư mục `data/`, file bị khóa...). Đảm bảo thư mục cài đặt không nằm trong vùng chỉ đọc (ví dụ `Program Files`) mà không có quyền ghi.

**Dữ liệu của tôi nằm ở đâu? Làm sao chuyển sang máy khác?**
Mọi dữ liệu nằm trong thư mục `data/` **ngay cạnh file `.exe`**: `patterns.json` (pattern), `settings.json` (cài đặt), `images/` (ảnh screenshot), `app.log` (log). Ứng dụng không ghi vào registry hay thư mục hệ thống. Để sao lưu / chuyển máy: đóng ứng dụng, sao chép cả thư mục `data/` và đặt nó cạnh `osu_pattern_manager.exe` trên máy mới. Không sửa trực tiếp các file JSON khi ứng dụng đang chạy.

**Vì sao ứng dụng tự chuyển sang LITE và giao diện trông “phẳng” hơn?**
Ở chế độ `Tự động`, ứng dụng bật Lite khi máy có **≤ 4 luồng CPU** hoặc **< 9 GB RAM**. Lite khóa DPR = 1, phát lại ~30 FPS, tắt transition/blur/shadow/bo góc và ưu tiên skin `1x` để giảm tải GPU/CPU. Nếu máy bạn đủ mạnh, chọn `Hiệu năng: Đầy đủ` trên TopBar hoặc trong `Cài đặt → Chế độ hiệu năng`. Chip `LITE` trên TopBar sẽ biến mất khi chuyển sang Đầy đủ.

**Đã tiêm thành công nhưng osu! Editor không hiện pattern mới?**
osu! Editor giữ bản beatmap trong bộ nhớ. Hãy nhấn `Ctrl+Shift+L` để tải lại map, hoặc đóng editor mà **không lưu** rồi mở lại beatmap từ menu chọn bài. Quan trọng: **đừng nhấn `Ctrl+S` trong osu! Editor trước khi tải lại**, nếu không bản trong bộ nhớ của editor có thể ghi đè lên file bạn vừa tiêm.

**Nút “Hoàn tác lần tiêm gần nhất” bị mờ hoặc không hoàn tác được?**
Nút này chỉ bật khi tồn tại file `.osu.bak` cạnh file `.osu` đích. Nếu bạn vừa tiêm vào một file `.osu` khác, hoặc đã xóa/di chuyển file `.osu.bak`, nút sẽ mờ. Mỗi lần tiêm mới đều ghi đè `.osu.bak` bằng bản gốc ngay trước lần tiêm đó, nên chỉ hoàn tác được **lần tiêm gần nhất**. Bạn cũng có thể khôi phục thủ công: đổi tên `<tên-file>.osu.bak` thành `<tên-file>.osu` (sau khi đóng ứng dụng và osu!).

**Timestamp báo “không hợp lệ” dù tôi copy từ osu! Editor?**
Hãy kiểm tra: chuỗi phải nằm trên **một dòng**, đúng dạng `MM:SS:mmm` hoặc `MM:SS.fff` / dạng ngắn `0:42:05`, phần giây ≤ 59. Hậu tố `(1,2,3) -` được chấp nhận và bỏ qua. Số mili giây thuần như `42050` chỉ nhập thủ công (từ 4 chữ số trở lên) — clipboard tự động không nhận vì thiếu dấu `:`. Nếu bạn copy nhiều dòng cùng lúc, hãy copy riêng dòng timestamp, hoặc copy trực tiếp các dòng hit object (`x,y,time,type,...`) để nạp vào pattern.

**Tôi copy hit object trong osu! Editor nhưng ứng dụng không tự nạp?**
Đây là hành vi có chủ đích: ứng dụng **không bao giờ tự ghi đè pattern**. Khi bật `Tự động theo dõi Clipboard (Ctrl+C trong Editor)` trong tab `Nhập / Tiêm .osu`, một banner/toast sẽ hiện lời gợi ý — bấm `Nạp vào Pattern` (hoặc `Dùng timestamp này` với timestamp) để áp dụng. Nếu không thấy gợi ý, hãy bật tùy chọn trên hoặc bấm `Import từ Clipboard`. Với timestamp đơn thuần, cần nạp file `.osu` tương ứng trước thì mới trích xuất được các hit object cùng nhóm combo.

**“Không tự dò được thư mục osu!/Songs” hoặc quét xong không có beatmap?**
Ứng dụng dò các vị trí quen thuộc như `%LOCALAPPDATA%\osu!\Songs`, `C:\osu!\Songs`, `D:\osu!\Songs`... Nếu osu! của bạn cài ở nơi khác, bấm `Chọn...` để trỏ đúng thư mục `Songs` (thư mục chứa các folder beatmap). Bộ quét chỉ giữ beatmap **osu!standard**; các mode khác (taiko, catch, mania) sẽ không xuất hiện. Bạn vẫn có thể dùng `Chọn file .osu...` để mở trực tiếp bất kỳ file nào.

**Skin không hiện hitcircle hoặc không có màu combo?**
Kiểm tra thư mục Skins đã trỏ đúng `%LOCALAPPDATA%\osu!\Skins` chưa và bấm `Quét lại danh sách Skin`. Skin được đánh dấu `(thiếu hitcircle)` khi thiếu cả `hitcircle.png` lẫn `hitcircle@2x.png` — hãy chọn skin khác hoặc bổ sung file. Màu combo chỉ được lấy từ `skin.ini` khi bật `Lấy màu Combo từ skin.ini` và file có mục `[Colours]` với `Combo1..8`. Nếu không, ứng dụng dùng bảng màu osu! mặc định. Chữ số combo cần bộ file theo `[Fonts] HitCirclePrefix`.

**Tôi lỡ xóa pattern hoặc thư mục — có khôi phục được không?**
Xóa pattern là thao tác vĩnh viễn trên `data/patterns.json` (ứng dụng không có thùng rác nội bộ). Hãy đóng ứng dụng ngay và khôi phục `data/patterns.json` từ bản sao lưu gần nhất (bản sao lưu thủ công hoặc file `.osupack` / JSON đã xuất trước đó). Xóa **thư mục** thì an toàn hơn: pattern bên trong không bị xóa mà được chuyển về `Chưa phân loại`. Để tránh mất dữ liệu, hãy xuất `.osupack` định kỳ.

**Gặp thông báo “Lỗi: … — Chi tiết xem data/app.log” thì xem ở đâu?**
Mở thư mục `data/` cạnh file `.exe` và xem file `app.log` (UTF-8). Log tự xoay vòng ở 1 MB và giữ tối đa 2 bản sao `app.log.1`, `app.log.2`; lỗi mới nhất thường nằm ở cuối `app.log`. Các lỗi thường gặp: file `.osu` đang bị osu! khóa (PermissionError) → đóng osu! hoặc dùng `Xuất bản sao .osu...`; file chỉ đọc; ổ đĩa đầy; thiếu ảnh skin. Nếu giao diện quá nhỏ/lớn, đổi `Cài đặt → Tỷ lệ giao diện` (90%–125%).

---

## 14. Dữ liệu & an toàn

| Đường dẫn | Vai trò | Ghi chú an toàn |
| --- | --- | --- |
| `data/patterns.json` | Toàn bộ thư viện pattern (metadata, hit objects, Ghost Before, fingerprint). | Ghi atomic qua file tạm + `os.replace`; giữ tương thích với dữ liệu bản cũ. |
| `data/settings.json` | Cài đặt giao diện, hiệu năng, ngôn ngữ, skin, thư mục, clipboard tự động, timestamp gần nhất. | Ghi atomic; khi nâng cấp, khóa mới được merge với mặc định; accent/HEX không hợp lệ được chuẩn hóa an toàn. |
| `data/images/` | Ảnh screenshot đính kèm pattern. | Tên file do ứng dụng sinh; xuất/nhập `.osupack` mang theo ảnh. |
| `data/app.log` | Log hoạt động và lỗi (UTF-8). | Xoay vòng ở 1 MB, giữ 2 bản sao (`app.log.1`, `app.log.2`). |

- **Sao lưu thủ công:** đóng ứng dụng, sao chép toàn bộ thư mục `data/` sang nơi khác. Để khôi phục, đóng ứng dụng rồi chép `data/` trở lại cạnh file `.exe`.
- **Sao lưu beatmap:** trước mỗi lần tiêm trực tiếp qua tab `Xuất / Tiêm .osu` hoặc `Nhập / Tiêm .osu`, ứng dụng luôn tạo `<tên-file>.osu.bak` cạnh file `.osu` đích (bản `.bak` cũ sẽ bị ghi đè).
- **Xuất thư viện:** dùng `Xuất` → `Gói .osupack` (ZIP kèm ảnh) hoặc `JSON` / `HTML Offline` để có bản sao độc lập, dễ chia sẻ.
- **Ghi file an toàn:** `patterns.json` và `settings.json` luôn được ghi vào file tạm rồi thay thế atomic. Khi tiêm vào `.osu`: tạo `.osu.bak` bằng `shutil.copy2` trước, sau đó ghi file tạm và `os.replace`; nếu không tạo được bản sao lưu, ứng dụng dừng lại và báo lỗi. Hoàn tác lần tiêm gần nhất khôi phục `.osu.bak` đè lên file đích theo từng byte (atomic). Kiểu xuống dòng gốc CRLF/LF được giữ nguyên khi tiêm theo timestamp.
- **Không sửa trực tiếp `patterns.json` hay `settings.json` khi ứng dụng đang chạy.** Với beatmap, luôn giữ lại file `.osu.bak` cho tới khi bạn đã kiểm tra kết quả trong osu! Editor.

---

## Liên kết

- [Wiki offline (HTML, song ngữ, tìm kiếm & copy nhanh)](./index.html)
- [User Guide (English)](./USER_GUIDE_EN.md)
- [README của dự án](../README.md)
