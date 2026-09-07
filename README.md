# Auto Resize Tool Source

Source của tool resize video dùng Tkinter và PyInstaller.

## Cấu trúc

- `Resize_Ver5_Comment.pyw`: giao diện và điều phối workflow.
- `autoresize_tool/naming.py`: phân tích và đặt tên asset OS/W2W/W2W Outsource.
- `autoresize_tool/media.py`: nhận folder ảnh local và chép nguyên cấu trúc vào `Image/Input`.
- `autoresize_tool/app_discovery.py`: quét app trực tiếp từ `Creative Asset - MKT`.
- `autoresize_tool/theme_rules.py`: quy tắc chỉ chép theme có đủ 5 video.
- `autoresize_tool/oauth.py`: đăng nhập Google Drive bằng OAuth.
- `autoresize_tool/storage.py`: đọc và lưu JSON an toàn.
- `AutoResizeTool.spec`: cấu hình build PyInstaller one-folder.
- `custom_links.json`: danh sách ứng dụng và đích Drive local.
- `docs/slide_guide/guide.mjs`: source chỉnh sửa slide hướng dẫn sử dụng v20.
- `docs/slide_guide/Huong_dan_AutoResizeTool_v20_20260810.pptx`: slide đã xuất.

Mỗi ứng dụng có đích riêng cho video, ảnh và thumbnail. Ô link Google Drive nhận
cả link file hoặc folder video/Image Ads; folder được quét cả thư mục con. Nút
`Tải và xử lý` resize video, tự tạo thumbnail và upload ảnh Image Ads vào đúng
app đang chọn. Ảnh được chép vào `Image/Input/YYMM/YYMMDD`, giữ nguyên tên
folder nguồn và thư mục con, không resize và không áp dụng điều kiện tối thiểu
5 file. Nút `UPLOAD ẢNH` trong khối riêng vẫn dùng cho folder ảnh local.

Trước mỗi lượt resize/upload, tool hiển thị tên app cùng đường dẫn Video/Image
để xác nhận. Lựa chọn này được khóa thành một snapshot cho tới khi lượt chạy
hoàn tất; thay đổi giao diện hoặc cấu hình giữa chừng không thể đổi app đích.

Khu vực `UPLOAD ẢNH` chỉ dành cho Image Ads. Sau khi resize video, tool tự trích
frame đầu của từng video output thành JPG cùng tên và cùng kích thước, sau đó
chép trực tiếp vào `Creative Ads/Thumbnail` của đúng các app đang chọn. Đường
dẫn Thumbnail có thể chỉnh riêng trong Quản lý App và được tự suy ra từ folder
Video nếu cấu hình cũ chưa có trường `thumbnail_folder`.

Ví dụ upload ngày 25/08/2026, folder nguồn `D:\SK_apero` được chép thành
`Creative Ads\Image\Input\2608\260825\SK_apero`.
Folder nguồn phải là folder Theme, không phải folder `YYMM` hoặc `YYMMDD`.
Nếu nguồn chứa sẵn folder ngày, tool chặn upload để tránh lồng ngày; ngày/tháng
đích luôn được tool tự tạo theo thời điểm bắt đầu lượt upload.
Có thể kéo-thả nhiều folder Theme cùng lúc vào danh sách hoặc bấm `Thêm folder...`
nhiều lần. Mỗi Theme được giữ riêng trong cùng folder ngày; tool chặn folder cha/con
được chọn trùng nhau và chặn các Theme trùng tên để tránh trộn ảnh.

Danh sách app được quét nền khi mở tool và định kỳ mỗi 60 giây từ root
`G:\Shared drives\iKame Apps - Creative\Creative Asset - MKT`. App mới đã có
folder `Creative Ads` sẽ tự xuất hiện. Nút `Đồng bộ app` cho phép quét ngay mà không
phải tắt/mở lại tool. Quá trình quét chạy nền để không làm lag giao diện.

Upload ảnh local chỉ nhận JPG, JPEG, PNG và WEBP. Trước khi chép, tool hiển thị
số ảnh hợp lệ, số file bị bỏ qua, app và đường dẫn đích để xác nhận. File trùng
tên không bị ghi đè mà được thêm `_2`, `_3`. Lịch sử được lưu tại
`%LOCALAPPDATA%\AutoResizeTool\image_upload_history.jsonl`.

## Đồng bộ app

Khi cửa sổ đã hiển thị, tool quét nền các folder con trực tiếp của
`Creative Asset - MKT`. Chỉ folder có sẵn `Creative Ads` mới được nhận là app.
App mới được thêm tự động; đường dẫn đã sửa thủ công không bị ghi đè. Hai nút
`Đồng bộ app` và `Tạo thư mục thiếu` cho phép quét lại hoặc tạo đúng hai đích
chuẩn `Creative Ads/Video` và `Creative Ads/Image/Input`.

Trên bản đóng gói, `config.json` và `custom_links.json` là cache riêng của từng
người tại `%LOCALAPPDATA%\AutoResizeTool`. Vì vậy nhiều máy có thể mở cùng bản
tool trên Shared Drive mà không cùng ghi một file cấu hình. Nếu Drive chưa sẵn
sàng, tool tiếp tục dùng danh sách app đã cache gần nhất.

## OAuth trên nhiều máy

Đặt `oauth_client.json` cạnh `AutoResizeTool.exe`. Mỗi máy đăng nhập Google một lần;
token được lưu riêng tại `%LOCALAPPDATA%\AutoResizeTool\drive_oauth_token.json` và không
được đóng gói hoặc đưa lên GitHub.

## Không lưu trong repo

- `oauth_client.json` và token OAuth.
- `config222.json` hoặc service-account credential cũ.
- File build, ZIP và video tải xuống/output.

## Build

```powershell
python -m PyInstaller --noconfirm --clean AutoResizeTool.spec
```

File spec lấy source và FFmpeg trực tiếp từ thư mục repository, không phụ thuộc
đường dẫn cố định trên máy người build.

### macOS Apple Silicon (M1–M5)

Bản macOS phải được build trên macOS ARM64; PyInstaller không hỗ trợ build chéo
file `.app` từ Windows. Workflow `Build macOS Apple Silicon` dùng runner
`macos-15` ARM64 để tạo artifact:

`AutoResizeTool-macOS-Apple-Silicon.zip`

Build trực tiếp trên Mac:

```bash
brew install python ffmpeg
bash scripts/build_macos.sh
```

Config và token được lưu tại
`~/Library/Application Support/AutoResizeTool`. Đặt `oauth_client.json` cạnh
`AutoResizeTool.app` hoặc chọn file trong giao diện. Tool tự chuyển đường dẫn
`G:\Shared drives\...` sang Google Drive for Desktop tại
`~/Library/CloudStorage/GoogleDrive-*/Shared drives/...` khi ổ Drive đã mount.
Nếu macOS báo ứng dụng từ nhà phát triển chưa xác định, nhấp phải ứng dụng,
chọn **Open**, rồi xác nhận **Open** lần đầu.

## Test

```powershell
python -m unittest discover -v
```

Thư mục app sau build có `AutoResizeTool.exe` và `_internal`. Khi chạy lần đầu,
app tự chép `config.json` và `custom_links.json` mẫu vào thư mục dữ liệu local.
Đặt `oauth_client.json` cạnh EXE nếu dùng Google Drive;
`drive_downloads` sẽ được tạo tự động. Bản đóng gói hiện tại là
`AutoResizeTool_AutoSync_ImageStandard_v22_20260905`.
