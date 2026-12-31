// What the desktop shell says by itself (menus, questions, the start page), in Vietnamese or English. The page and the
// backend have their own lists of the same kind: frontend/src/vi.ts and backend/app/vi.py.
const { app } = require("electron");
const fs = require("node:fs");
const path = require("node:path");

const VI = {
  // the start page
  "Starting…": "Đang khởi động…",
  "Starting… The first time can take a few minutes.": "Đang khởi động… Lần đầu có thể mất vài phút.",
  "Preparing WiWiPhotography for the first time…": "Đang chuẩn bị WiWiPhotography cho lần dùng đầu tiên…",
  // before something is lost
  "Go back": "Quay lại",
  "Close without saving?": "Đóng mà không lưu?",
  "Something you typed has not been saved yet.": "Có nội dung bạn vừa nhập chưa được lưu.",
  "Close without saving": "Đóng, không lưu",
  "Close while a file is still being saved?": "File đang được lưu, vẫn đóng?",
  "The file will then be missing from the place you chose.": "Nếu đóng bây giờ, nơi bạn chọn sẽ không có file này.",
  "Close anyway": "Vẫn đóng",
  // menus
  "About WiWiPhotography": "Giới thiệu WiWiPhotography",
  "Services": "Dịch vụ",
  "Hide WiWiPhotography": "Ẩn WiWiPhotography",
  "Hide others": "Ẩn ứng dụng khác",
  "Show all": "Hiện tất cả",
  "Quit WiWiPhotography": "Thoát WiWiPhotography",
  "Edit": "Sửa",
  "Undo": "Hoàn tác",
  "Redo": "Làm lại",
  "Cut": "Cắt",
  "Copy": "Sao chép",
  "Paste": "Dán",
  "Select all": "Chọn tất cả",
  "View": "Xem",
  "Normal size": "Cỡ bình thường",
  "Larger": "Phóng to",
  "Smaller": "Thu nhỏ",
  "Full screen": "Toàn màn hình",
  "Window": "Cửa sổ",
  "Minimize": "Thu xuống",
  "Zoom": "Thu phóng",
  // files
  "That file is no longer there.": "File đó không còn ở chỗ cũ.",
  "No program on this computer can open this kind of file.": "Máy này không có chương trình nào mở được loại file này.",
  "The original could not be opened. {why}": "Không mở được file gốc. {why}",
  // when something goes wrong
  "WiWiPhotography could not start": "WiWiPhotography không khởi động được",
  "WiWiPhotography stopped": "WiWiPhotography đã dừng",
  "The window stopped working twice in a row. Open WiWiPhotography again; what you saved is safe.": "Cửa sổ bị dừng hai lần liên tiếp. Hãy mở lại WiWiPhotography; những gì đã lưu vẫn còn.",
  "Close other programs and open WiWiPhotography again.": "Hãy đóng bớt chương trình khác rồi mở lại WiWiPhotography.",
  "Python could not be started ({cmd}): {why}": "Không chạy được Python ({cmd}): {why}",
  "The WiWiPhotography service stopped ({code}).": "Dịch vụ của WiWiPhotography đã dừng ({code}).",
  "The WiWiPhotography service did not start within {seconds} seconds.": "Dịch vụ của WiWiPhotography không khởi động được trong {seconds} giây.",
  "This usually means the processor is too old for the OCR engine, which needs AVX instructions (almost every PC made since 2013 has them).": "Thường là do bộ xử lý quá cũ so với phần đọc chữ (OCR), vốn cần lệnh AVX (hầu hết máy tính từ năm 2013 đều có).",
  "This usually means the computer ran out of memory while reading a document. Close other programs and try again.": "Thường là do máy hết bộ nhớ khi đang đọc tài liệu. Hãy đóng bớt chương trình khác rồi thử lại.",
  "The end of the log:": "Phần cuối của nhật ký:",
  "Full log: {file}": "Toàn bộ nhật ký: {file}",
  "Your earlier projects could not be copied from {folder}. They are still there. {why}": "Không chép được các dự án cũ từ {folder}. Chúng vẫn còn ở đó. {why}",
};

/** The choice made in the app: backend/app/i18n.py writes it down. */
function language() {
  try {
    return JSON.parse(fs.readFileSync(path.join(app.getPath("userData"), "settings.json"), "utf8")).language === "en" ? "en" : "vi";
  } catch {
    return "vi"; // nobody has chosen yet
  }
}

/** This text in the chosen language, with the values put in where it says {name}. */
function tr(text, values = {}) {
  const found = (language() === "vi" && VI[text]) || text;
  return found.replace(/\{(\w+)\}/g, (_, name) => String(values[name]));
}

module.exports = { language, tr };
