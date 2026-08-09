# Source slide hướng dẫn v17

- `guide.mjs`: source chỉnh sửa nội dung và giao diện 10 slide.
- `assets/`: ảnh chụp giao diện được dùng trong slide.
- `Huong_dan_AutoResizeTool_v17_20260809.pptx`: file PowerPoint đã xuất.

Source dùng package `@oai/artifact-tool` trong Codex presentation runtime. Không commit
`node_modules`, thư mục `output` hoặc các file render tạm.

Sau khi runtime đã được chuẩn bị, chạy:

```powershell
node .\guide.mjs
```

File PPTX mới sẽ được ghi ngay trong thư mục này.
