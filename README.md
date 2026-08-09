# Auto Resize Tool Source

Source của tool resize video dùng Tkinter và PyInstaller.

## Cấu trúc

- `Resize_Ver5_Comment.pyw`: giao diện và điều phối workflow.
- `autoresize_tool/naming.py`: phân tích và đặt tên asset OS/W2W/W2W Outsource.
- `autoresize_tool/media.py`: nhận folder ảnh local và chép nguyên cấu trúc vào `Image/Input`.
- `autoresize_tool/theme_rules.py`: quy tắc chỉ chép theme có đủ 5 video.
- `autoresize_tool/oauth.py`: đăng nhập Google Drive bằng OAuth.
- `autoresize_tool/storage.py`: đọc và lưu JSON an toàn.
- `AutoResizeTool.spec`: cấu hình build PyInstaller one-folder.
- `custom_links.json`: danh sách ứng dụng và đích Drive local.
- `docs/slide_guide/guide.mjs`: source chỉnh sửa slide hướng dẫn sử dụng v20.
- `docs/slide_guide/Huong_dan_AutoResizeTool_v20_20260810.pptx`: slide đã xuất.

Mỗi ứng dụng có hai đích riêng: `video_folder` cho video đã resize và
`image_folder` trỏ tới `Creative Ads/Image/Input`. Hai workflow chạy độc lập:
video dùng nút `Tải và resize video`; ảnh dùng nút `UPLOAD ẢNH` trong khối riêng.
Upload ảnh không cần link Drive, OAuth hoặc Output. Tool chép cả folder ảnh vào
`Image/Input`, giữ nguyên tên và thư mục con, không resize và không áp dụng điều
kiện tối thiểu 5 file.

Ví dụ folder nguồn `D:\241220_SK_apero` được chép thành
`Creative Ads\Image\Input\241220_SK_apero`.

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

Thư mục app sau build phải có `AutoResizeTool.exe`, `_internal`, `config.json`,
`custom_links.json`, `oauth_client.json` và `drive_downloads`. Bản đóng gói hiện
tại là `AutoResizeTool_Video_ImageUpload_v20_20260810`.
