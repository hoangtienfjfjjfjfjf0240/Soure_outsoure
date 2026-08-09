import fs from 'node:fs/promises';
import path from 'node:path';
import { Presentation, PresentationFile } from '@oai/artifact-tool';

const ROOT = 'D:/QUet/tool_resize/slide_guide';
const ASSETS = path.join(ROOT, 'assets');
const OUTPUT = path.join(ROOT, 'output');
const FINAL_PPTX = 'C:/Users/Admin/Downloads/Huong_dan_AutoResizeTool_v19_20260809.pptx';

const C = {
  bg: '#F7F9FC', white: '#FFFFFF', ink: '#0F172A', text: '#334155',
  muted: '#64748B', faint: '#94A3B8', border: '#D8E0EA',
  blue: '#2563EB', blue2: '#1D4ED8', blueSoft: '#EAF2FF',
  green: '#059669', greenSoft: '#E8F7F1', amber: '#D97706',
  amberSoft: '#FFF4DD', red: '#DC2626', redSoft: '#FDECEC',
  slateSoft: '#EEF2F7',
};
const W = 1280;
const H = 720;
const M = 58;

async function writeBlob(filePath, blob) {
  await fs.mkdir(path.dirname(filePath), { recursive: true });
  await fs.writeFile(filePath, new Uint8Array(await blob.arrayBuffer()));
}

async function imageBytes(filePath) {
  const bytes = await fs.readFile(filePath);
  return bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
}

function rect(slide, x, y, w, h, fill, lineFill = 'none', radius = 'rounded-lg', name) {
  return slide.shapes.add({
    geometry: radius ? 'roundRect' : 'rect', name,
    position: { left: x, top: y, width: w, height: h }, fill,
    line: { style: 'solid', fill: lineFill, width: lineFill === 'none' ? 0 : 1 },
    ...(radius ? { borderRadius: radius } : {}),
  });
}

function ellipse(slide, x, y, w, h, fill, lineFill = 'none') {
  return slide.shapes.add({
    geometry: 'ellipse', position: { left: x, top: y, width: w, height: h }, fill,
    line: { style: 'solid', fill: lineFill, width: lineFill === 'none' ? 0 : 1 },
  });
}

function line(slide, x, y, w, h = 1, color = C.border, width = 1) {
  return slide.shapes.add({
    geometry: 'line', position: { left: x, top: y, width: w, height: h }, fill: 'none',
    line: { style: 'solid', fill: color, width },
  });
}

function text(slide, value, x, y, w, h, opts = {}) {
  const box = slide.shapes.add({
    geometry: 'textbox', name: opts.name,
    position: { left: x, top: y, width: w, height: h },
    fill: opts.fill ?? 'none',
    line: { style: 'solid', fill: opts.line ?? 'none', width: opts.line && opts.line !== 'none' ? 1 : 0 },
  });
  box.text = value;
  box.text.style = {
    typeface: opts.typeface ?? 'Aptos', fontSize: opts.size ?? 18,
    bold: opts.bold ?? false, color: opts.color ?? C.text,
    alignment: opts.align ?? 'left', verticalAlignment: opts.valign ?? 'top',
    autoFit: opts.autoFit ?? 'shrinkText', wrap: 'square',
    lineSpacing: opts.lineSpacing ?? 1.08,
    insets: opts.insets ?? { top: 2, right: 2, bottom: 2, left: 2 },
  };
  return box;
}

function addTop(slide, titleValue, section, page) {
  slide.background.fill = C.bg;
  text(slide, section.toUpperCase(), M, 20, 700, 22, { size: 14, bold: true, color: C.blue });
  text(slide, titleValue, M, 46, 1090, 54, { size: 38, bold: true, color: C.ink, name: `title-${page}` });
  line(slide, M, 105, W - M * 2, 1, C.border, 1);
  text(slide, String(page).padStart(2, '0'), W - 92, 24, 34, 22, { size: 14, bold: true, color: C.faint, align: 'right' });
}

function addFooter(slide, page) {
  line(slide, M, 681, W - M * 2, 1, C.border, 1);
  text(slide, 'Auto Resize Tool v19 • Video Drive + Folder ảnh local • 09/08/2026', M, 688, 680, 18, { size: 11, color: C.faint });
  text(slide, `${page}/10`, W - 110, 688, 52, 18, { size: 11, color: C.faint, align: 'right' });
}

function dotBullet(slide, titleValue, body, x, y, w, color = C.blue, bodyHeight = 46) {
  ellipse(slide, x, y + 7, 12, 12, color);
  text(slide, titleValue, x + 26, y, w - 26, 27, { size: 20, bold: true, color: C.ink });
  text(slide, body, x + 26, y + 30, w - 26, bodyHeight, { size: 16, color: C.muted, lineSpacing: 1.12 });
}

function stepCircle(slide, n, x, y, color = C.blue) {
  ellipse(slide, x, y, 36, 36, color);
  text(slide, String(n), x, y + 1, 36, 34, {
    size: 18, bold: true, color: C.white, align: 'center', valign: 'middle',
    insets: { top: 0, right: 0, bottom: 0, left: 0 },
  });
}

function arrow(slide, x, y, w = 42, color = C.faint) {
  text(slide, '→', x, y, w, 42, {
    size: 32, bold: true, color, align: 'center', valign: 'middle',
    insets: { top: 0, right: 0, bottom: 0, left: 0 },
  });
}

function pathText(slide, label, value, x, y, w, color = C.blue) {
  text(slide, label.toUpperCase(), x, y, w, 20, { size: 13, bold: true, color });
  text(slide, value, x, y + 24, w, 52, { size: 16, bold: true, color: C.ink, typeface: 'Consolas', lineSpacing: 1.05 });
}

function smallTag(slide, value, x, y, w, fill, color) {
  rect(slide, x, y, w, 30, fill, 'none', 'rounded-md');
  text(slide, value, x, y + 1, w, 28, {
    size: 14, bold: true, color, align: 'center', valign: 'middle',
    insets: { top: 0, right: 2, bottom: 0, left: 2 },
  });
}

const presentation = Presentation.create({ slideSize: { width: W, height: H } });

// 1. Cover
{
  const slide = presentation.slides.add();
  slide.background.fill = C.white;
  rect(slide, 0, 0, 16, H, C.blue, 'none', null);
  text(slide, 'TÀI LIỆU HƯỚNG DẪN NỘI BỘ', 64, 56, 520, 24, { size: 15, bold: true, color: C.blue });
  text(slide, 'Hướng dẫn\nAuto Resize Tool v19', 64, 132, 525, 150, { size: 54, bold: true, color: C.ink, lineSpacing: 0.92, name: 'cover-title' });
  text(slide, 'Video lấy từ Google Drive; ảnh lấy từ folder local và chép nguyên folder vào đúng app.', 64, 306, 505, 86, { size: 23, color: C.muted, lineSpacing: 1.15 });
  smallTag(slide, 'VIDEO 4 SIZE', 64, 426, 144, C.blueSoft, C.blue2);
  smallTag(slide, 'IMAGE VÀO INPUT', 220, 426, 178, C.greenSoft, C.green);
  smallTag(slide, 'OS • W2W • W2WOS', 410, 426, 172, C.slateSoft, C.text);
  rect(slide, 640, 80, 574, 370, C.white, C.border, 'rounded-lg');
  slide.images.add({
    blob: await imageBytes(path.join(ASSETS, 'app-main-v19-crop.png')),
    contentType: 'image/png', alt: 'Giao diện chính Auto Resize Tool v19', fit: 'contain',
    position: { left: 648, top: 88, width: 558, height: 354 },
  });
  rect(slide, 0, 520, W, 200, C.blueSoft, 'none', null);
  text(slide, 'Chọn hai nguồn', 64, 574, 210, 36, { size: 25, bold: true, color: C.ink });
  arrow(slide, 282, 568, 52, C.blue);
  text(slide, 'Xử lý Video / Image', 344, 574, 270, 36, { size: 25, bold: true, color: C.ink });
  arrow(slide, 622, 568, 52, C.blue);
  text(slide, 'Chép đúng app', 686, 574, 220, 36, { size: 25, bold: true, color: C.ink });
  arrow(slide, 914, 568, 52, C.blue);
  text(slide, 'Kiểm tra kết quả', 978, 574, 244, 36, { size: 25, bold: true, color: C.ink });
  text(slide, 'Bản đóng gói: AutoResizeTool_VideoDrive_ImageFolder_v19_20260809', 64, 648, 760, 22, { size: 14, color: C.muted });
}

// 2. Overall flow
{
  const slide = presentation.slides.add();
  addTop(slide, 'Một lần chạy xử lý cả video và ảnh', 'Luồng tổng thể', 2);
  const nodes = [
    { x: 58, title: 'Link video', body: 'Folder / file Google Drive', n: 1 },
    { x: 290, title: 'Folder ảnh', body: 'Folder local trên máy', n: 2 },
    { x: 522, title: 'Chọn app', body: 'Chọn đích Video và Image', n: 3 },
    { x: 754, title: 'Tool xử lý', body: 'Video resize • Ảnh giữ folder', n: 4 },
    { x: 986, title: 'Drive local', body: 'Chép vào đúng đích app', n: 5 },
  ];
  for (const node of nodes) {
    rect(slide, node.x, 164, 190, 142, C.white, C.border, 'rounded-lg');
    stepCircle(slide, node.n, node.x + 16, 144);
    text(slide, node.title, node.x + 18, 196, 154, 30, { size: 20, bold: true, color: C.ink, align: 'center' });
    text(slide, node.body, node.x + 18, 235, 154, 54, { size: 16, color: C.muted, align: 'center', lineSpacing: 1.1 });
  }
  for (const x of [248, 480, 712, 944]) arrow(slide, x, 205, 42, C.faint);
  line(slide, 148, 355, 984, 1, C.border, 2);
  text(slide, 'VIDEO', 74, 392, 90, 24, { size: 14, bold: true, color: C.blue });
  text(slide, 'Resize 4 kích thước', 74, 420, 250, 32, { size: 25, bold: true, color: C.ink });
  text(slide, '9:16 • 1:1 • 16:9 • 4:5', 74, 456, 250, 24, { size: 17, color: C.muted });
  arrow(slide, 338, 422, 60, C.blue);
  rect(slide, 410, 384, 316, 112, C.blueSoft, 'none', 'rounded-lg');
  text(slide, 'Đủ ≥ 5 video nguồn / theme', 432, 405, 272, 30, { size: 21, bold: true, color: C.blue2, align: 'center' });
  text(slide, 'Chép vào Creative Ads\\Video', 432, 447, 272, 26, { size: 16, color: C.text, align: 'center', typeface: 'Consolas' });
  text(slide, 'IMAGE', 788, 392, 90, 24, { size: 14, bold: true, color: C.green });
  text(slide, 'Giữ file gốc', 788, 420, 208, 32, { size: 25, bold: true, color: C.ink });
  text(slide, 'Không áp dụng mốc 5', 788, 456, 220, 24, { size: 17, color: C.muted });
  arrow(slide, 1002, 422, 52, C.green);
  rect(slide, 1064, 384, 158, 112, C.greenSoft, 'none', 'rounded-lg');
  text(slide, 'Image\\Input', 1076, 410, 134, 58, { size: 18, bold: true, color: C.green, align: 'center', typeface: 'Consolas', valign: 'middle' });
  rect(slide, 58, 548, 1164, 82, C.amberSoft, 'none', 'rounded-lg');
  text(slide, 'Lưu ý', 78, 570, 74, 24, { size: 18, bold: true, color: C.amber });
  text(slide, 'Video Drive chỉ lấy tầng hiện tại; folder ảnh local được chép nguyên cấu trúc vào Image\\Input.', 162, 566, 1024, 34, { size: 20, bold: true, color: C.ink, valign: 'middle' });
  addFooter(slide, 2);
}

// 3. OAuth
{
  const slide = presentation.slides.add();
  addTop(slide, 'Đăng nhập Google một lần trên mỗi máy', 'Bước 1 • Xác thực', 3);
  dotBullet(slide, 'Mở AutoResizeTool.exe', 'File oauth_client.json đã đi cùng bộ cài; không cần service account hoặc share email riêng.', 62, 142, 500, C.blue, 62);
  dotBullet(slide, 'Bấm “Đăng nhập Google”', 'Trình duyệt mở trang Google. Chọn đúng tài khoản có quyền đọc link Drive nguồn.', 62, 258, 500, C.blue, 60);
  dotBullet(slide, 'Cho phép truy cập Drive', 'Sau khi thành công, dòng trạng thái chuyển sang “Đã đăng nhập Google”.', 62, 372, 500, C.green, 52);
  rect(slide, 612, 132, 610, 390, C.white, C.border, 'rounded-lg');
  slide.images.add({
    blob: await imageBytes(path.join(ASSETS, 'app-main-v19-crop.png')),
    contentType: 'image/png', alt: 'Vị trí nút đăng nhập Google', fit: 'contain',
    position: { left: 620, top: 140, width: 594, height: 374 },
  });
  rect(slide, 685, 228, 306, 22, 'none', C.blue, 'rounded-md', 'oauth-highlight');
  rect(slide, 62, 548, 1160, 90, C.slateSoft, 'none', 'rounded-lg');
  text(slide, 'Token OAuth được lưu riêng trên từng máy', 84, 566, 480, 28, { size: 22, bold: true, color: C.ink });
  text(slide, '%LOCALAPPDATA%\\AutoResizeTool\\drive_oauth_token.json', 84, 600, 560, 24, { size: 15, color: C.muted, typeface: 'Consolas' });
  text(slide, 'Khi token hết hạn: Đăng xuất → Đăng nhập Google lại.', 700, 574, 482, 38, { size: 19, bold: true, color: C.blue2, valign: 'middle' });
  addFooter(slide, 3);
}

// 4. App destination
{
  const slide = presentation.slides.add();
  addTop(slide, 'Chọn đúng app trước khi chạy', 'Bước 2 • Đích Drive local', 4);
  dotBullet(slide, 'Chọn một hoặc nhiều app', 'Danh sách app nằm ở khu vực “App và đích drive local”. App được ghim sẽ nổi lên đầu.', 60, 145, 500, C.blue, 56);
  dotBullet(slide, 'Kiểm tra đường dẫn Video', 'Đích phải kết thúc ở Creative Ads\\Video.', 60, 255, 500, C.blue, 42);
  dotBullet(slide, 'Kiểm tra đường dẫn Image', 'Đích phải kết thúc ở Creative Ads\\Image\\Input.', 60, 350, 500, C.green, 42);
  dotBullet(slide, 'Mở Quản lý bằng nút hoặc F2', 'Dùng “Lưu / Cập nhật” sau khi thay đổi đường dẫn.', 60, 445, 500, C.amber, 42);
  rect(slide, 626, 138, 596, 310, C.white, C.border, 'rounded-lg');
  slide.images.add({
    blob: await imageBytes(path.join(ASSETS, 'app-manager-v17-crop.png')),
    contentType: 'image/png', alt: 'Quản lý app với hai đích Video và Image', fit: 'contain',
    position: { left: 638, top: 150, width: 572, height: 286 },
  });
  rect(slide, 626, 474, 596, 150, C.blueSoft, 'none', 'rounded-lg');
  pathText(slide, 'Ví dụ Video', 'G:\\Shared drives\\...\\iOS_HeartRate\\Creative Ads\\Video', 648, 492, 552, C.blue);
  pathText(slide, 'Ví dụ Image', 'G:\\Shared drives\\...\\iOS_HeartRate\\Creative Ads\\Image\\Input', 648, 556, 552, C.green);
  addFooter(slide, 4);
}

// 5. Naming modes
{
  const slide = presentation.slides.add();
  addTop(slide, 'Tên output được suy ra từ tên file input', 'Bước 3 • Chế độ đặt tên', 5);
  text(slide, 'Tool tách tên theo dấu gạch dưới (_). Hãy giữ đúng thứ tự token trước khi chạy.', M, 114, 1110, 30, { size: 18, color: C.muted });
  const x0 = 58;
  const widths = [170, 350, 610];
  const xs = [x0, x0 + widths[0], x0 + widths[0] + widths[1]];
  const headerY = 156;
  rect(slide, x0, headerY, 1130, 46, C.ink, 'none', 'rounded-md');
  text(slide, 'CHẾ ĐỘ', xs[0] + 14, headerY + 10, widths[0] - 20, 26, { size: 15, bold: true, color: C.white });
  text(slide, 'TÊN INPUT', xs[1] + 14, headerY + 10, widths[1] - 20, 26, { size: 15, bold: true, color: C.white });
  text(slide, 'TÊN OUTPUT', xs[2] + 14, headerY + 10, widths[2] - 20, 26, { size: 15, bold: true, color: C.white });
  const rows = [
    {
      y: 210, h: 126, mode: 'OS', accent: C.blue, fill: C.white,
      input: 'BP_HRI1_A1B2C1D1_EN.mp4',
      output: 'BP_HRI1_A1B2C1D1_EN_OS_916_22s_260809.mp4',
      note: 'Input có 4 phần bắt buộc: Theme • App • Label • Ngôn ngữ',
    },
    {
      y: 344, h: 126, mode: 'W2W', accent: C.green, fill: C.greenSoft,
      input: 'OSBP3D_FS1_A1B2C1D1_EN_Pmfml.mp4',
      output: 'OSBP3D_FS1_A1B2C1D1_EN_W2WPmfml_916_22s_260809.mp4',
      note: 'Token thứ 5 là tên luồng; tool tự thêm tiền tố W2W nếu chưa có',
    },
    {
      y: 478, h: 126, mode: 'W2W\nOutsource', accent: C.amber, fill: C.amberSoft,
      input: 'OSBP3D_FS1_A1B2C1D1_EN_Pmfml.mp4',
      output: 'OSBP3D_FS1_A1B2C1D1_EN_W2WPmfml_OS_916_22s_260809.mp4',
      note: 'Giống W2W nhưng tự chèn thêm OS sau tên luồng',
    },
  ];
  for (const row of rows) {
    rect(slide, x0, row.y, 1130, row.h, row.fill, C.border, 'rounded-md');
    rect(slide, x0, row.y, 8, row.h, row.accent, 'none', null);
    text(slide, row.mode, xs[0] + 22, row.y + 24, widths[0] - 32, 58, { size: 24, bold: true, color: row.accent, valign: 'middle' });
    text(slide, row.input, xs[1] + 14, row.y + 22, widths[1] - 28, 40, { size: 15, bold: true, color: C.ink, typeface: 'Consolas' });
    text(slide, row.note, xs[1] + 14, row.y + 66, widths[1] - 28, 45, { size: 15, color: C.muted });
    text(slide, row.output, xs[2] + 14, row.y + 34, widths[2] - 28, 56, { size: 16, bold: true, color: C.ink, typeface: 'Consolas', valign: 'middle' });
  }
  text(slide, 'Nếu chọn W2W hoặc W2W Outsource mà input không có token thứ 5, tool sẽ báo lỗi thay vì tạo W2Wuntitled.', 58, 622, 1130, 34, { size: 16, bold: true, color: C.red, align: 'center' });
  addFooter(slide, 5);
}

// 6. Video rules
{
  const slide = presentation.slides.add();
  addTop(slide, 'Video chỉ lên Drive khi theme có ít nhất 5 nguồn', 'Bước 4A • Video', 6);
  text(slide, 'Tool đếm video nguồn duy nhất, không đếm 4 file resize được sinh ra từ mỗi video.', M, 116, 900, 30, { size: 19, color: C.muted });
  text(slide, 'Theme có 4 video nguồn', 62, 170, 330, 30, { size: 23, bold: true, color: C.ink });
  for (let i = 0; i < 4; i++) {
    rect(slide, 62 + i * 92, 220, 70, 92, C.slateSoft, C.border, 'rounded-md');
    text(slide, '▶', 62 + i * 92, 236, 70, 34, { size: 23, bold: true, color: C.muted, align: 'center' });
    text(slide, `Nguồn ${i + 1}`, 62 + i * 92, 276, 70, 24, { size: 13, color: C.muted, align: 'center' });
  }
  arrow(slide, 446, 242, 60, C.amber);
  rect(slide, 520, 212, 220, 108, C.amberSoft, 'none', 'rounded-lg');
  text(slide, 'GIỮ Ở OUTPUT', 540, 232, 180, 26, { size: 18, bold: true, color: C.amber, align: 'center' });
  text(slide, 'Chưa chép lên Drive local', 540, 268, 180, 34, { size: 16, color: C.text, align: 'center' });
  text(slide, 'Theme có từ 5 video nguồn', 62, 366, 340, 30, { size: 23, bold: true, color: C.ink });
  for (let i = 0; i < 5; i++) {
    rect(slide, 62 + i * 76, 416, 58, 78, C.blueSoft, C.blue, 'rounded-md');
    text(slide, '▶', 62 + i * 76, 427, 58, 28, { size: 20, bold: true, color: C.blue, align: 'center' });
    text(slide, `${i + 1}`, 62 + i * 76, 461, 58, 22, { size: 13, bold: true, color: C.blue, align: 'center' });
  }
  arrow(slide, 446, 432, 60, C.green);
  rect(slide, 520, 408, 220, 100, C.greenSoft, 'none', 'rounded-lg');
  text(slide, 'CHÉP LÊN DRIVE', 540, 428, 180, 26, { size: 18, bold: true, color: C.green, align: 'center' });
  text(slide, 'Đúng thư mục theme', 540, 464, 180, 28, { size: 16, color: C.text, align: 'center' });
  rect(slide, 788, 162, 432, 366, C.white, C.border, 'rounded-lg');
  text(slide, '4 OUTPUT CHO MỖI VIDEO', 814, 188, 378, 26, { size: 16, bold: true, color: C.blue, align: 'center' });
  const sizes = [
    { code: '916', label: '9:16', w: 54, h: 94 },
    { code: '11', label: '1:1', w: 76, h: 76 },
    { code: '169', label: '16:9', w: 108, h: 62 },
    { code: '45', label: '4:5', w: 68, h: 84 },
  ];
  const sx = [830, 922, 1020, 1140];
  sizes.forEach((s, i) => {
    rect(slide, sx[i] + (76 - s.w) / 2, 244 + (96 - s.h) / 2, s.w, s.h, C.blueSoft, C.blue, 'rounded-md');
    text(slide, s.label, sx[i], 350, 76, 24, { size: 16, bold: true, color: C.ink, align: 'center' });
    text(slide, `_${s.code}`, sx[i], 380, 76, 22, { size: 14, color: C.muted, align: 'center', typeface: 'Consolas' });
  });
  pathText(slide, 'Thư mục Drive Video', 'Creative Ads\\Video\\YYMM\\YYMMDD\\Theme', 814, 438, 378, C.blue);
  rect(slide, 58, 554, 1164, 82, C.blueSoft, 'none', 'rounded-lg');
  text(slide, 'Ví dụ ngày 09/08/2026', 80, 574, 254, 24, { size: 17, bold: true, color: C.blue2 });
  text(slide, '...\\Video\\2608\\260809\\OSBP3D', 340, 570, 840, 34, { size: 20, bold: true, color: C.ink, typeface: 'Consolas', valign: 'middle' });
  addFooter(slide, 6);
}

// 7. Image rules
{
  const slide = presentation.slides.add();
  addTop(slide, 'Ảnh lấy từ folder local, không qua Google Drive', 'Bước 4B • Image', 7);
  text(slide, 'Tool chép nguyên folder ảnh vào Image\\Input; không resize, không đổi tên và không áp dụng điều kiện đủ 5 file.', M, 116, 1110, 30, { size: 20, color: C.muted });
  rect(slide, 64, 174, 270, 286, C.white, C.border, 'rounded-lg');
  text(slide, '1', 88, 196, 42, 42, { size: 32, bold: true, color: C.blue });
  text(slide, 'Chọn folder local', 88, 250, 220, 32, { size: 25, bold: true, color: C.ink });
  text(slide, 'Bấm “Chọn folder...” hoặc dán đường dẫn như D:\\241220_SK_apero.', 88, 300, 220, 76, { size: 18, color: C.muted, lineSpacing: 1.15 });
  text(slide, 'PNG • JPG • JPEG\nWEBP • GIF • BMP\nTIF • TIFF', 88, 384, 220, 60, { size: 16, bold: true, color: C.blue, typeface: 'Consolas' });
  arrow(slide, 348, 282, 60, C.faint);
  rect(slide, 420, 174, 270, 286, C.greenSoft, 'none', 'rounded-lg');
  text(slide, '2', 444, 196, 42, 42, { size: 32, bold: true, color: C.green });
  text(slide, 'Giữ nguyên folder', 444, 250, 220, 32, { size: 25, bold: true, color: C.ink });
  text(slide, 'Không đổi kích thước hoặc tên ảnh. Thư mục con bên trong folder nguồn vẫn được giữ.', 444, 300, 220, 100, { size: 18, color: C.muted, lineSpacing: 1.15 });
  text(slide, 'Không cần đăng nhập Drive', 444, 410, 220, 24, { size: 16, bold: true, color: C.green });
  arrow(slide, 704, 282, 60, C.faint);
  rect(slide, 776, 174, 442, 286, C.blueSoft, 'none', 'rounded-lg');
  text(slide, '3', 800, 196, 42, 42, { size: 32, bold: true, color: C.blue2 });
  text(slide, 'Chép vào folder Input', 800, 250, 370, 32, { size: 25, bold: true, color: C.ink });
  pathText(slide, 'Cấu trúc thư mục', 'Creative Ads\\Image\\Input\\<Tên folder>', 800, 310, 380, C.blue);
  text(slide, 'Ví dụ: Image\\Input\\241220_SK_apero', 800, 396, 380, 40, { size: 17, bold: true, color: C.blue2, typeface: 'Consolas' });
  rect(slide, 64, 510, 1154, 118, C.white, C.border, 'rounded-lg');
  text(slide, 'IMAGE KHÁC VIDEO Ở 3 ĐIỂM', 88, 532, 290, 24, { size: 15, bold: true, color: C.green });
  text(slide, 'Không qua Drive', 88, 572, 230, 28, { size: 22, bold: true, color: C.ink });
  line(slide, 326, 548, 1, 56, C.border, 1);
  text(slide, 'Không resize / đủ 5', 362, 572, 250, 28, { size: 22, bold: true, color: C.ink });
  line(slide, 640, 548, 1, 56, C.border, 1);
  text(slide, 'Giữ tên và cấu trúc', 678, 572, 300, 28, { size: 22, bold: true, color: C.ink });
  addFooter(slide, 7);
}

// 8. Click-by-click
{
  const slide = presentation.slides.add();
  addTop(slide, 'Chạy bằng nút “Tải video / chép ảnh”', 'Bước 5 • Thao tác', 8);
  rect(slide, 54, 120, 830, 532, C.white, C.border, 'rounded-lg');
  slide.images.add({
    blob: await imageBytes(path.join(ASSETS, 'app-main-v19-crop.png')),
    contentType: 'image/png', alt: 'Toàn bộ giao diện và các vùng thao tác', fit: 'contain',
    position: { left: 62, top: 128, width: 814, height: 516 },
  });
  rect(slide, 88, 226, 470, 30, 'none', C.blue, 'rounded-md');
  rect(slide, 88, 326, 470, 28, 'none', C.green, 'rounded-md');
  rect(slide, 76, 444, 450, 74, 'none', C.green, 'rounded-md');
  rect(slide, 76, 548, 430, 30, 'none', C.amber, 'rounded-md');
  rect(slide, 284, 355, 264, 28, 'none', C.blue, 'rounded-md');
  const steps = [
    ['1', 'Dán link video Drive', 'Bỏ trống nếu lần chạy chỉ có ảnh.'],
    ['2', 'Chọn folder ảnh local', 'Bỏ trống nếu lần chạy chỉ có video.'],
    ['3', 'Đăng nhập Google', 'Chỉ cần khi tải video và token chưa hợp lệ.'],
    ['4', 'Chọn app và kiểu tên', 'Xác nhận đích Video / Image của app.'],
    ['5', 'Bấm nút chạy màu xanh', 'Tool tự tải video, resize và chép folder ảnh.'],
  ];
  let sy = 128;
  for (const [n, titleValue, body] of steps) {
    stepCircle(slide, n, 914, sy, n === '5' ? C.green : C.blue);
    text(slide, titleValue, 962, sy - 2, 260, 28, { size: 19, bold: true, color: C.ink });
    text(slide, body, 962, sy + 30, 260, 44, { size: 15, color: C.muted });
    sy += 102;
  }
  addFooter(slide, 8);
}

// 9. Troubleshooting
{
  const slide = presentation.slides.add();
  addTop(slide, 'Bốn lỗi thường gặp đều có cách xử lý nhanh', 'Xử lý sự cố', 9);
  const items = [
    {
      x: 58, y: 138, w: 560, h: 212, color: C.blue, fill: C.blueSoft,
      error: 'Token has been expired or revoked',
      fix: 'Bấm Đăng xuất, sau đó Đăng nhập Google lại. Token mới được lưu riêng trên máy đó.',
    },
    {
      x: 662, y: 138, w: 560, h: 212, color: C.red, fill: C.redSoft,
      error: '403: access_denied',
      fix: 'OAuth app đang ở chế độ Testing: thêm email vào Test users hoặc cấu hình Internal/Publish theo chính sách công ty.',
    },
    {
      x: 58, y: 382, w: 560, h: 212, color: C.amber, fill: C.amberSoft,
      error: 'Không chạy được ffprobe / DLL load failed',
      fix: 'Dùng nguyên folder v19 đã giải nén. Không lấy riêng file EXE; thư mục _internal phải nằm cạnh EXE.',
    },
    {
      x: 662, y: 382, w: 560, h: 212, color: C.green, fill: C.greenSoft,
      error: 'Theme không xuất hiện trên Drive local',
      fix: 'Kiểm tra theme đã có ít nhất 5 video nguồn hay chưa và máy đã mount Shared Drive đúng ký tự G: hay chưa.',
    },
  ];
  items.forEach((item, index) => {
    rect(slide, item.x, item.y, item.w, item.h, item.fill, 'none', 'rounded-lg');
    ellipse(slide, item.x + 24, item.y + 24, 42, 42, item.color);
    text(slide, String(index + 1), item.x + 24, item.y + 25, 42, 40, {
      size: 20, bold: true, color: C.white, align: 'center', valign: 'middle',
      insets: { top: 0, right: 0, bottom: 0, left: 0 },
    });
    text(slide, item.error, item.x + 84, item.y + 22, item.w - 108, 56, { size: 21, bold: true, color: C.ink, typeface: 'Consolas', valign: 'middle' });
    line(slide, item.x + 24, item.y + 90, item.w - 48, 1, C.border, 1);
    text(slide, 'Cách xử lý', item.x + 24, item.y + 108, 120, 24, { size: 15, bold: true, color: item.color });
    text(slide, item.fix, item.x + 24, item.y + 140, item.w - 48, 56, { size: 17, color: C.text, lineSpacing: 1.12 });
  });
  addFooter(slide, 9);
}

// 10. Final checklist
{
  const slide = presentation.slides.add();
  addTop(slide, 'Kiểm tra đủ sáu điểm trước khi giao pack', 'Hoàn tất', 10);
  const checks = [
    'Nếu có video: tài khoản Google đọc được link nguồn',
    'Nếu có ảnh: đã chọn đúng folder ảnh local',
    'Đúng app, đúng đường dẫn Drive local Video và Image',
    'Đúng chế độ tên: OS, W2W hoặc W2W Outsource',
    'Theme video đủ 5 nguồn nếu cần chép lên Drive local',
    'Ô kết quả hiển thị đúng đường dẫn Video và Image',
  ];
  let y = 146;
  checks.forEach((value, i) => {
    ellipse(slide, 64, y, 34, 34, C.green);
    text(slide, '✓', 64, y, 34, 32, {
      size: 21, bold: true, color: C.white, align: 'center', valign: 'middle',
      insets: { top: 0, right: 0, bottom: 0, left: 0 },
    });
    text(slide, value, 116, y - 2, 560, 40, { size: 21, bold: i === 4, color: C.ink, valign: 'middle' });
    y += 78;
  });
  rect(slide, 734, 136, 488, 354, C.ink, 'none', 'rounded-lg');
  text(slide, 'CẤU TRÚC KẾT QUẢ', 762, 162, 420, 24, { size: 15, bold: true, color: '#93C5FD' });
  text(slide, 'Creative Ads', 762, 208, 400, 28, { size: 22, bold: true, color: C.white, typeface: 'Consolas' });
  text(slide, '├─ Video', 786, 246, 380, 26, { size: 19, color: C.white, typeface: 'Consolas' });
  text(slide, '│  └─ 2608\\260809\\Theme', 810, 280, 360, 26, { size: 18, color: '#BFDBFE', typeface: 'Consolas' });
  text(slide, '└─ Image', 786, 326, 380, 26, { size: 19, color: C.white, typeface: 'Consolas' });
  text(slide, '   └─ Input\\241220_SK_apero', 810, 360, 360, 26, { size: 18, color: '#A7F3D0', typeface: 'Consolas' });
  line(slide, 762, 410, 420, 1, '#334155', 1);
  text(slide, 'Theme dưới 5 video vẫn nằm trong Output local để bổ sung sau.', 762, 430, 420, 42, { size: 17, color: '#CBD5E1' });
  rect(slide, 734, 520, 488, 112, C.blueSoft, 'none', 'rounded-lg');
  text(slide, 'BẮT ĐẦU AN TOÀN', 760, 540, 200, 22, { size: 14, bold: true, color: C.blue });
  text(slide, 'Chạy thử 1 theme đủ 5 video trước khi xử lý pack lớn.', 760, 574, 430, 38, { size: 21, bold: true, color: C.ink });
  addFooter(slide, 10);
}

await fs.mkdir(OUTPUT, { recursive: true });
for (const [index, slide] of presentation.slides.items.entries()) {
  const stem = `slide-${String(index + 1).padStart(2, '0')}`;
  await writeBlob(path.join(OUTPUT, `${stem}.png`), await presentation.export({ slide, format: 'png', scale: 1 }));
  const layout = await slide.export({ format: 'layout' });
  await fs.writeFile(path.join(OUTPUT, `${stem}.layout.json`), await layout.text());
}
await writeBlob(path.join(OUTPUT, 'deck-montage.webp'), await presentation.export({ format: 'webp', montage: true, scale: 1 }));
const pptx = await PresentationFile.exportPptx(presentation);
await pptx.save(FINAL_PPTX);
console.log(FINAL_PPTX);
