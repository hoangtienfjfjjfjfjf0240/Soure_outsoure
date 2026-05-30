# Auto Resize Tool Source

Source lưu trữ cho tool resize video Tkinter/PyInstaller.

## File chính

- `Resize_Ver5_Comment.pyw`: source app chính.
- `AutoResizeTool.spec`: cấu hình build PyInstaller.
- `pyi_rth_tk.py`: runtime hook Tk/Tcl nếu cần build.
- `config.json`: cấu hình mẫu/local hiện tại.
- `custom_links.json`: danh sách app/folder cấu hình sẵn.

## Không lưu trong repo

- `config222.json`: service account credential, không đẩy lên GitHub.
- `release/*.zip`, `*.exe`, video download/output: file nặng, build lại từ source hoặc lưu ngoài GitHub.

## Build

```powershell
python -m PyInstaller AutoResizeTool.spec --distpath release --workpath build_pyinstaller -y
```

Sau khi build, cần đảm bảo folder release có `bin/ffmpeg.exe` và `bin/ffprobe.exe` đi kèm app.
