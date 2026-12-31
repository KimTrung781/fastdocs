"""Write the one-page install guides for the people who will use WiWiPhotography: Windows (docs/INSTALL-GUIDE.*) and Mac (docs/INSTALL-GUIDE-MAC.*).

    python build/make_install_guide.py

English first, Vietnamese second. The installer's file name is taken from package.json, so rerun this
whenever the version changes.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def guide(version: str) -> list[dict]:
    exe = f"WiWiPhotography-Setup-{version}.exe"
    return [
        {
            "title": "Installing WiWiPhotography",
            "need_h": "What you need",
            "need": [
                "A computer with Windows 10 or Windows 11 (64-bit).",
                "At least 5 GB of free space on the disk, and 8 GB of memory (RAM) is recommended.",
                "No internet connection and no administrator password are needed.",
            ],
            "steps_h": "How to install (5 steps)",
            "steps": [
                f"Copy the file {exe} to the computer (USB stick, shared folder or download link).",
                "Double-click the file.",
                "If Windows shows a blue window saying \"Windows protected your PC\": click \"More info\", then \"Run anyway\". "
                "This is normal for programs from a small publisher.",
                "Wait a few minutes while it installs. Do not close the window.",
                "WiWiPhotography opens by itself. Next time, double-click the WiWiPhotography icon on the Desktop or in the Start menu.",
            ],
            "drive_h": "If you download the installer from Google Drive",
            "drive": [
                "The file is large (around 1 GB), so the download can take a while.",
                "Drive may say \"Google Drive can't scan this file for viruses\". Click \"Download anyway\".",
                "Your browser (Edge or Chrome) may say the file \"isn't commonly downloaded\" or \"can harm your device\". "
                "Open the browser's list of downloads, find WiWiPhotography-Setup, click the \"...\" menu, then \"Keep\" and \"Keep anyway\" "
                "(you may need to click \"Show more\" first). Only do this if the link came from the person who gave you WiWiPhotography.",
                "Then continue with step 2 above.",
            ],
            "good_h": "Good to know",
            "good": [
                "Updating: close WiWiPhotography, then run the newer installer the same way. Your projects are kept. The version is shown at the bottom left of the app.",
                "Uninstalling: Settings > Apps > WiWiPhotography > Uninstall. Your projects stay on the computer in the folder "
                "%APPDATA%\\WiWiPhotography (delete that folder too if you want them gone).",
                "Language: WiWiPhotography starts in Vietnamese. Click \"English\" at the bottom left to change it.",
                "Back up regularly: in WiWiPhotography open Backup, click \"Back up now\" and save the file on a USB drive or in Google Drive.",
                "Moving to another computer: make a backup on the old one, install WiWiPhotography on the new one, then open Backup and choose "
                "\"Restore from a backup file\". This replaces any projects already on the new computer.",
                "If something goes wrong: take a photo or screenshot of the message and send it together with the file backend.log "
                "from the folder %APPDATA%\\WiWiPhotography\\logs.",
            ],
        },
        {
            "title": "Cài đặt WiWiPhotography",
            "need_h": "Bạn cần",
            "need": [
                "Máy tính chạy Windows 10 hoặc Windows 11 (64-bit).",
                "Ổ đĩa còn trống ít nhất 5 GB; nên có RAM 8 GB.",
                "Không cần Internet và không cần mật khẩu quản trị.",
            ],
            "steps_h": "Cách cài đặt (5 bước)",
            "steps": [
                f"Chép tệp {exe} vào máy tính (bằng USB, thư mục chia sẻ hoặc đường dẫn tải về).",
                "Nhấp đúp (double-click) vào tệp đó.",
                "Nếu Windows hiện cửa sổ màu xanh \"Windows protected your PC\" (Windows đã bảo vệ PC của bạn): bấm \"More info\" "
                "(Thông tin thêm), rồi bấm \"Run anyway\" (Vẫn chạy). Điều này là bình thường với phần mềm của đơn vị nhỏ.",
                "Chờ vài phút để cài đặt. Đừng tắt cửa sổ.",
                "WiWiPhotography tự mở. Lần sau, nhấp đúp biểu tượng WiWiPhotography trên màn hình nền (Desktop) hoặc trong menu Start.",
            ],
            "drive_h": "Nếu bạn tải bộ cài từ Google Drive",
            "drive": [
                "Tệp khá lớn (khoảng 1 GB) nên việc tải có thể mất một lúc.",
                "Drive có thể báo \"Google Drive can't scan this file for viruses\" (không thể quét virus). Bấm \"Download anyway\" (Vẫn tải xuống).",
                "Trình duyệt (Edge hoặc Chrome) có thể báo tệp \"không phổ biến\" hoặc \"có thể gây hại cho thiết bị\". "
                "Mở danh sách tải xuống của trình duyệt, tìm WiWiPhotography-Setup, bấm menu \"...\", rồi chọn \"Keep\" (Giữ) và \"Keep anyway\" (Vẫn giữ) "
                "(có thể phải bấm \"Show more\" trước). Chỉ làm vậy nếu đường dẫn do chính người đưa bạn WiWiPhotography gửi.",
                "Sau đó làm tiếp từ bước 2 ở trên.",
            ],
            "good_h": "Lưu ý",
            "good": [
                "Cập nhật: đóng WiWiPhotography, rồi chạy tệp cài đặt phiên bản mới giống như trên. Các dự án của bạn được giữ nguyên. Số phiên bản hiện ở góc dưới bên trái của ứng dụng.",
                "Gỡ cài đặt: Settings (Cài đặt) > Apps (Ứng dụng) > WiWiPhotography > Uninstall (Gỡ cài đặt). Các dự án vẫn còn trên máy, trong thư mục "
                "%APPDATA%\\WiWiPhotography (xóa thư mục này nếu muốn xóa hẳn).",
                "Ngôn ngữ: ứng dụng mở bằng tiếng Việt. Muốn dùng tiếng Anh, bấm \"English\" ở góc dưới bên trái.",
                "Sao lưu thường xuyên: trong WiWiPhotography mở mục Sao lưu, bấm \"Sao lưu ngay\" và lưu tệp vào USB hoặc Google Drive.",
                "Chuyển sang máy khác: sao lưu trên máy cũ, cài WiWiPhotography trên máy mới, rồi mở mục Sao lưu và chọn "
                "\"Khôi phục từ file sao lưu\". Việc này sẽ thay thế các dự án đang có trên máy mới.",
                "Khi gặp sự cố: chụp ảnh hoặc chụp màn hình thông báo và gửi kèm tệp backend.log trong thư mục %APPDATA%\\WiWiPhotography\\logs.",
            ],
        },
    ]


def mac_guide(version: str) -> list[dict]:
    dmg = f"WiWiPhotography-{version}-arm64.dmg"
    return [
        {
            "title": "Installing WiWiPhotography on a Mac",
            "need_h": "What you need",
            "need": [
                "A Mac with an Apple chip (M1, M2, M3, M4 or newer). To check: Apple menu > About This Mac, and look for \"Chip: Apple M...\". "
                "Older Macs with an Intel processor are not supported.",
                "macOS 14 (Sonoma) or newer. At least 5 GB of free space, and 8 GB of memory is recommended.",
                "No internet connection and no administrator password are needed to use WiWiPhotography (the password is only asked once, in step 4).",
            ],
            "steps_h": "How to install (5 steps)",
            "steps": [
                f"Copy the file {dmg} to the Mac (USB stick, shared folder or download link).",
                "Double-click the file. A window opens with the WiWiPhotography icon and an Applications folder.",
                "Drag the WiWiPhotography icon onto the Applications folder. Then close the window.",
                "Open the Applications folder and double-click WiWiPhotography. macOS will say it cannot verify the app. This is normal. "
                "Click \"Done\" (not \"Move to Trash\"), then open Apple menu > System Settings > Privacy & Security, scroll down to the line "
                "saying WiWiPhotography was blocked, click \"Open Anyway\" and enter your Mac password. "
                "(On macOS 14 you can instead hold Control, click WiWiPhotography, choose Open, then Open.) You only do this once.",
                "WiWiPhotography opens. Next time, open it from Launchpad or the Applications folder.",
            ],
            "drive_h": "If you download the installer from Google Drive",
            "drive": [
                "The file is large (around 1 GB), so the download can take a while.",
                "Drive may say \"Google Drive can't scan this file for viruses\". Click \"Download anyway\".",
                "Your browser may ask whether to keep the file. Choose Keep, but only if the link came from the person who gave you WiWiPhotography.",
                "Then continue with step 2 above.",
            ],
            "good_h": "Good to know",
            "good": [
                "If macOS says WiWiPhotography is \"damaged and can't be opened\", do not delete it: ask the person who gave you WiWiPhotography for help.",
                "Updating: close WiWiPhotography, open the newer installer and drag WiWiPhotography onto Applications again, choosing Replace. Your projects are kept. The version is shown at the bottom left of the app.",
                "Uninstalling: drag WiWiPhotography from Applications to the Trash. Your projects stay on the Mac in the folder "
                "~/Library/Application Support/WiWiPhotography (in Finder: Go > Go to Folder, paste that path).",
                "Language: WiWiPhotography starts in Vietnamese. Click \"English\" at the bottom left to change it.",
                "Back up regularly: in WiWiPhotography open Backup, click \"Back up now\" and save the file on a USB drive or in Google Drive.",
                "Moving to another computer: make a backup on the old one, install WiWiPhotography on the new one, then open Backup and choose "
                "\"Restore from a backup file\". This replaces any projects already on the new computer. It works between Windows and Mac.",
                "If something goes wrong: take a screenshot of the message and send it together with the file backend.log from the folder "
                "~/Library/Logs/WiWiPhotography.",
            ],
        },
        {
            "title": "Cài đặt WiWiPhotography trên máy Mac",
            "need_h": "Bạn cần",
            "need": [
                "Máy Mac dùng chip Apple (M1, M2, M3, M4 hoặc mới hơn). Cách kiểm tra: menu Apple > Giới thiệu về máy Mac (About This Mac), xem dòng \"Chip: Apple M...\". "
                "Máy Mac đời cũ dùng bộ xử lý Intel không được hỗ trợ.",
                "macOS 14 (Sonoma) trở lên. Ổ đĩa còn trống ít nhất 5 GB; nên có RAM 8 GB.",
                "Không cần Internet để dùng WiWiPhotography, và chỉ cần nhập mật khẩu máy một lần ở bước 4.",
            ],
            "steps_h": "Cách cài đặt (5 bước)",
            "steps": [
                f"Chép tệp {dmg} vào máy Mac (bằng USB, thư mục chia sẻ hoặc đường dẫn tải về).",
                "Nhấp đúp vào tệp đó. Một cửa sổ mở ra với biểu tượng WiWiPhotography và thư mục Applications.",
                "Kéo biểu tượng WiWiPhotography thả vào thư mục Applications. Sau đó đóng cửa sổ.",
                "Mở thư mục Applications và nhấp đúp WiWiPhotography. macOS sẽ báo không thể xác minh ứng dụng. Điều này là bình thường. "
                "Bấm \"Done\" (Xong), không bấm \"Move to Trash\". Sau đó mở menu Apple > System Settings (Cài đặt hệ thống) > Privacy & Security "
                "(Quyền riêng tư & Bảo mật), cuộn xuống dòng báo WiWiPhotography bị chặn, bấm \"Open Anyway\" (Vẫn mở) và nhập mật khẩu máy. "
                "(Trên macOS 14 có thể giữ phím Control, bấm vào WiWiPhotography, chọn Open, rồi Open.) Chỉ cần làm một lần.",
                "WiWiPhotography tự mở. Lần sau, mở từ Launchpad hoặc thư mục Applications.",
            ],
            "drive_h": "Nếu bạn tải bộ cài từ Google Drive",
            "drive": [
                "Tệp khá lớn (khoảng 1 GB) nên việc tải có thể mất một lúc.",
                "Drive có thể báo \"Google Drive can't scan this file for viruses\" (không thể quét virus). Bấm \"Download anyway\" (Vẫn tải xuống).",
                "Trình duyệt có thể hỏi có giữ tệp không. Chọn Keep (Giữ), nhưng chỉ khi đường dẫn do chính người đưa bạn WiWiPhotography gửi.",
                "Sau đó làm tiếp từ bước 2 ở trên.",
            ],
            "good_h": "Lưu ý",
            "good": [
                "Nếu macOS báo WiWiPhotography \"bị hỏng và không thể mở\", đừng xóa: hãy hỏi người đã đưa WiWiPhotography cho bạn.",
                "Cập nhật: đóng WiWiPhotography, mở bộ cài phiên bản mới và kéo WiWiPhotography vào Applications lần nữa, chọn Replace (Thay thế). Các dự án của bạn được giữ nguyên. Số phiên bản hiện ở góc dưới bên trái của ứng dụng.",
                "Gỡ cài đặt: kéo WiWiPhotography từ Applications vào Thùng rác (Trash). Các dự án vẫn còn trên máy, trong thư mục "
                "~/Library/Application Support/WiWiPhotography (trong Finder: Go > Go to Folder, dán đường dẫn đó).",
                "Ngôn ngữ: ứng dụng mở bằng tiếng Việt. Muốn dùng tiếng Anh, bấm \"English\" ở góc dưới bên trái.",
                "Sao lưu thường xuyên: trong WiWiPhotography mở mục Sao lưu, bấm \"Sao lưu ngay\" và lưu tệp vào USB hoặc Google Drive.",
                "Chuyển sang máy khác: sao lưu trên máy cũ, cài WiWiPhotography trên máy mới, rồi mở mục Sao lưu và chọn "
                "\"Khôi phục từ file sao lưu\". Việc này sẽ thay thế các dự án đang có trên máy mới. Dùng được giữa Windows và Mac.",
                "Khi gặp sự cố: chụp màn hình thông báo và gửi kèm tệp backend.log trong thư mục ~/Library/Logs/WiWiPhotography.",
            ],
        },
    ]


def to_markdown(sections: list[dict]) -> str:
    out = []
    for s in sections:
        out += [f"# {s['title']}", "", f"## {s['need_h']}", *[f"- {x}" for x in s["need"]], "",
                f"## {s['steps_h']}", *[f"{i}. {x}" for i, x in enumerate(s["steps"], 1)], "",
                f"## {s['drive_h']}", *[f"- {x}" for x in s["drive"]], "",
                f"## {s['good_h']}", *[f"- {x}" for x in s["good"]], "", "---", ""]
    return "\n".join(out[:-2]) + "\n"


def to_docx(sections: list[dict], path: Path) -> None:
    from docx import Document
    from docx.shared import Cm, Pt

    doc = Document()
    doc.styles["Normal"].font.size = Pt(13)  # large print: this is for people who do not read manuals
    for n, s in enumerate(sections):
        if n:
            doc.add_page_break()
        doc.add_heading(s["title"], 0)
        doc.add_heading(s["need_h"], 1)
        for x in s["need"]:
            doc.add_paragraph(x, style="List Bullet")
        doc.add_heading(s["steps_h"], 1)
        for i, x in enumerate(s["steps"], 1):
            # The numbers are ordinary text: Word's own numbering would go on from the English part (6, 7, 8, ...).
            p = doc.add_paragraph(f"{i}.\t{x}")
            p.paragraph_format.left_indent, p.paragraph_format.first_line_indent = Cm(0.9), Cm(-0.9)
            p.paragraph_format.tab_stops.add_tab_stop(Cm(0.9))
        doc.add_heading(s["drive_h"], 1)
        for x in s["drive"]:
            doc.add_paragraph(x, style="List Bullet")
        doc.add_heading(s["good_h"], 1)
        for x in s["good"]:
            doc.add_paragraph(x, style="List Bullet")
    doc.save(path)


def main() -> None:
    version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
    (ROOT / "docs").mkdir(exist_ok=True)
    for name, sections in (("INSTALL-GUIDE", guide(version)), ("INSTALL-GUIDE-MAC", mac_guide(version))):
        (ROOT / "docs" / f"{name}.md").write_text(to_markdown(sections), encoding="utf-8")
        to_docx(sections, ROOT / "docs" / f"{name}.docx")
        print(f"wrote docs/{name}.md and .docx for version {version}")


if __name__ == "__main__":
    main()
