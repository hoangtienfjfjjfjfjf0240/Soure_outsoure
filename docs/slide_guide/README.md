# Source slide hướng dẫn v19

- `guide.mjs`: source chỉnh sửa nội dung và giao diện 10 slide.
- `assets/`: ảnh chụp giao diện được dùng trong slide.
- `Huong_dan_AutoResizeTool_v19_20260809.pptx`: file PowerPoint đã xuất.
- `source-notes.txt`: nguồn nội dung và hình ảnh sử dụng trong deck.

Source dùng package `@oai/artifact-tool` trong Codex presentation runtime. Không commit
`node_modules`, thư mục `output` hoặc các file render tạm.

Sau khi runtime đã được chuẩn bị, chạy:

```powershell
node .\guide.mjs
```

Mặc định source hiện ghi file PPTX vào thư mục Downloads theo đường dẫn khai báo
ở đầu `guide.mjs`; đổi `FINAL_PPTX` khi chạy trên máy khác.
