"""The Vietnamese for everything the server says. See i18n.py.

The interface has its own list (frontend/src/vi.ts). A text that is in both has the same Vietnamese in both; a test
checks that.
"""

VI = {
    # the boxes and details of a project and a quotation (autofill.py also recognises the fields of a template by them)
    "Name": "Tên",
    "Description": "Mô tả",
    "Status": "Trạng thái",
    "Project": "Dự án",
    "Projects": "Dự án",
    "Project name": "Tên dự án",
    "Service type": "Loại dịch vụ",
    "Day started": "Ngày bắt đầu",
    "Day ended": "Ngày kết thúc",
    "Contract value": "Giá trị hợp đồng",
    "Contract value in words": "Giá trị hợp đồng bằng chữ",
    "Invoice number": "Số hóa đơn",
    "1st payment amount": "Số tiền đợt 1",
    "1st payment amount in words": "Số tiền đợt 1 bằng chữ",
    "1st payment date": "Ngày thanh toán đợt 1",
    "2nd payment amount": "Số tiền đợt 2",
    "2nd payment amount in words": "Số tiền đợt 2 bằng chữ",
    "2nd payment date": "Ngày thanh toán đợt 2",
    "Still owed": "Còn nợ",
    "Still owed in words": "Còn nợ bằng chữ",
    "Customer name": "Tên khách hàng",
    "Contact": "Liên hệ",
    "Customer ID": "Mã khách hàng",
    "Quote number": "Số báo giá",
    "Quote date": "Ngày báo giá",
    "Valid date": "Hiệu lực đến",
    "Estimated shooting time": "Thời gian chụp dự kiến",
    "Prepared by": "Người lập",
    "Important notes": "Ghi chú quan trọng",
    "Items": "Hạng mục",
    "Item": "Hạng mục",
    "Unit": "Đơn vị",
    "Quantity": "Số lượng",
    "Unit price": "Đơn giá",
    "VAT": "VAT",
    "Title": "Tiêu đề",
    "Type": "Loại",
    "Value": "Nội dung",
    "Today": "Hôm nay",
    # statuses
    "Started": "Bắt đầu",
    "1st payment": "Thanh toán đợt 1",
    "2nd payment": "Thanh toán đợt 2",
    "Service done": "Xong dịch vụ",
    "Ended": "Kết thúc",
    # what was typed can't be used
    "Give it a name.": "Hãy nhập tên.",
    "{box}: this can't be used.": "{box}: giá trị này không dùng được.",
    "{box}: this is too long, the most is {limit}.": "{box}: dài quá, tối đa {limit}.",
    "{box}: the most is {limit}.": "{box}: tối đa là {limit}.",
    "{box}: this must be at least {limit}.": "{box}: ít nhất phải là {limit}.",
    "Check the date {day}: the year must be between 2000 and 2100.": "Hãy kiểm tra ngày {day}: năm phải từ 2000 đến 2100.",
    "The end date can't be before the start date.": "Ngày kết thúc không thể trước ngày bắt đầu.",
    "The valid date can't be before the quote date.": "Ngày hết hiệu lực không thể trước ngày báo giá.",
    "The month must be between 1 and 12.": "Tháng phải từ 1 đến 12.",
    "The quarter must be between 1 and 4.": "Quý phải từ 1 đến 4.",
    # something is not there any more
    "Project not found": "Không tìm thấy dự án này. Có thể dự án đã bị xóa.",
    "Document not found": "Không tìm thấy tài liệu này. Có thể tài liệu đã bị xóa.",
    "Parameter not found": "Không tìm thấy thông tin này. Có thể nó đã bị xóa.",
    "Template not found": "Không tìm thấy mẫu này. Có thể mẫu đã bị xóa.",
    "Field not found": "Không tìm thấy ô này. Có thể ô đã bị xóa.",
    "Quotation not found": "Không tìm thấy báo giá này. Có thể báo giá đã bị xóa.",
    # when something does not work
    "Something went wrong in WiWiPhotography. Try again. If it keeps happening, close the app and open it again.": (
        "WiWiPhotography gặp sự cố. Hãy thử lại. Nếu vẫn bị, hãy đóng ứng dụng rồi mở lại."
    ),
    "This computer's disk is full. Free some space and try again.": "Ổ đĩa của máy đã đầy. Hãy dọn bớt rồi thử lại.",
    # documents
    "A project has places for {max} documents.": "Mỗi dự án có chỗ cho {max} tài liệu.",
    "That document belongs to another project": "Tài liệu này thuộc dự án khác.",
    "The stored file is missing": "File đã lưu không còn trên máy.",
    "This file is empty (0 KB). If it is kept in Google Drive or OneDrive, open it once so that it is downloaded, then add it again.": (
        "File này rỗng (0 KB). Nếu file nằm trong Google Drive hoặc OneDrive, hãy mở một lần để tải về máy rồi thêm lại."
    ),
    "This file is larger than {size} MB, the most that can be added. Save a smaller copy and add that one.": (
        "File này lớn hơn {size} MB, mức tối đa cho phép. Hãy lưu một bản nhỏ hơn rồi thêm bản đó."
    ),
    "{ext} files can't be read. Open the file in Word, choose Save As, pick Word document (.docx), and use that one.": (
        "Không đọc được file {ext}. Hãy mở file bằng Word, chọn Save As (Lưu dưới dạng), chọn loại Word Document (.docx), rồi dùng file mới đó."
    ),
    "{ext} files can't be read.": "Không đọc được file {ext}.",
    "This file's name has no ending such as .pdf, so its kind is unknown.": "Tên file không có đuôi (như .pdf) nên không biết là loại gì.",
    "Use a PDF, a Word file (.docx) or a picture (JPG, PNG, HEIC, TIFF, WebP, BMP).": (
        "Hãy dùng PDF, file Word (.docx) hoặc ảnh (JPG, PNG, HEIC, TIFF, WebP, BMP)."
    ),
    # reading a document
    "This file could not be opened. It may be damaged, or not really a PDF, Word or picture file.": (
        "Không mở được file này. File có thể bị hỏng, hoặc không đúng là PDF, Word hay ảnh."
    ),
    "This PDF is locked with a password. Save a copy without the password and upload that one.": (
        "PDF này có mật khẩu. Hãy lưu một bản không có mật khẩu rồi dùng bản đó."
    ),
    "Part of this picture is missing: copying it was probably interrupted. Copy it to this computer again, then use Replace file.": (
        "Ảnh này bị thiếu một phần, có lẽ do chép dở dang. Hãy chép lại ảnh vào máy rồi bấm Thay file."
    ),
    "This picture is too large to read. Save a smaller copy and upload that one.": "Ảnh này quá lớn để đọc. Hãy lưu một bản nhỏ hơn rồi dùng bản đó.",
    "There was not enough memory to read this document. Close other programs, then press Scan again.": (
        "Máy không đủ bộ nhớ để đọc tài liệu này. Hãy đóng bớt chương trình khác rồi bấm Đọc lại."
    ),
    "The stored file is missing. Choose the file again with Replace file.": "File đã lưu không còn trên máy. Hãy bấm Thay file để chọn lại.",
    "Reading this document was interrupted twice (the app closed or stopped). Press Scan again to retry.": (
        "Việc đọc tài liệu này bị ngắt hai lần (ứng dụng đã đóng hoặc dừng). Bấm Đọc lại để thử lần nữa."
    ),
    "Reading this document did not work ({error}). Press Scan again, or add it once more as a PDF or a photo.": (
        "Đọc tài liệu này không thành công ({error}). Hãy bấm Đọc lại, hoặc thêm lại dưới dạng PDF hay ảnh."
    ),
    "Nothing could be read from this document.": "Không đọc được chữ nào trong tài liệu này.",
    # templates
    "This template's Word file is missing. Delete the template and create it again.": "File Word của mẫu này không còn. Hãy xóa mẫu rồi tạo lại.",
    "That does not look like a valid Word (.docx) file.": "File này không phải file Word (.docx) hợp lệ.",
    "Give the template a name to continue.": "Hãy đặt tên cho mẫu.",
    "Give the field a name.": "Hãy đặt tên cho ô.",
    'Another field is already called "{name}".': 'Đã có ô khác tên "{name}".',
    "Select some text first.": "Hãy bôi đen chữ trước.",
    "That paragraph does not exist.": "Không tìm thấy đoạn văn này.",
    "That text is already part of a field.": "Đoạn chữ này đã thuộc một ô khác.",
    # quotations
    "Quotation {number}": "Báo giá {number}",
    "From quotation {number}": "Từ báo giá {number}",
    "Total with {rate}% VAT: {amount} VND": "Tổng cộng gồm {rate}% VAT: {amount} VND",
    # backup and restore
    "A backup or restore is already running.": "Đang sao lưu hoặc khôi phục rồi.",
    "Not enough free disk space: about {size} MB is needed.": "Ổ đĩa không đủ chỗ trống: cần khoảng {size} MB.",
    "That backup is no longer here. Make a new one.": "Bản sao lưu này không còn nữa. Hãy tạo bản mới.",
    "That file is not a WiWiPhotography backup.": "Đây không phải file sao lưu của WiWiPhotography.",
    "It may be damaged or incomplete.": "File có thể bị hỏng hoặc chưa chép đủ.",
    "This backup was made by a newer version of WiWiPhotography. Update the app first.": (
        "Bản sao lưu này được tạo bởi phiên bản WiWiPhotography mới hơn. Hãy cập nhật ứng dụng trước."
    ),
    "The data in this backup is damaged, so it can't be restored.": "Dữ liệu trong bản sao lưu này bị hỏng nên không khôi phục được.",
    "A document is still being read. Try again when it has finished.": "Đang có tài liệu được đọc. Hãy thử lại khi đọc xong.",
    "The restore did not work, so nothing was changed. ({error})": "Khôi phục không thành công, dữ liệu vẫn giữ nguyên. ({error})",
    "The file could not be read: {error}": "Không đọc được file: {error}",
    "Choose the backup file again.": "Hãy chọn lại file sao lưu.",
    "There is no earlier data to bring back.": "Không có dữ liệu trước đó để lấy lại.",
    # the statistics in Excel
    "Summary": "Tổng hợp",
    "WiWiPhotography statistics": "Thống kê WiWiPhotography",
    "In this period": "Trong kỳ này",
    "Projects started": "Dự án bắt đầu",
    "1st payments received": "Thanh toán đợt 1 đã nhận",
    "2nd payments received": "Thanh toán đợt 2 đã nhận",
    "Projects ended": "Dự án kết thúc",
    "Money in this period": "Tiền trong kỳ này",
    "VND": "VND",
    "Received from 1st payments": "Đã thu từ đợt 1",
    "Received from 2nd payments": "Đã thu từ đợt 2",
    "Total received": "Tổng đã thu",
    "Contract value of projects started": "Giá trị hợp đồng của dự án bắt đầu trong kỳ",
    "As of today (all projects)": "Tính đến hôm nay (mọi dự án)",
    "Still owed by customers": "Khách còn nợ",
    "Projects started in this period, by their status now": "Dự án bắt đầu trong kỳ, theo trạng thái hiện tại",
    "By service type": "Theo loại dịch vụ",
    "1st payments": "Thanh toán đợt 1",
    "2nd payments": "Thanh toán đợt 2",
    "Received (VND)": "Đã thu (VND)",
    "No service type": "Chưa có loại dịch vụ",
    "Nothing happened in this period.": "Không có hoạt động nào trong kỳ này.",
    "Invoice no.": "Số hóa đơn",
    "1st payment day": "Ngày thanh toán đợt 1",
    "2nd payment day": "Ngày thanh toán đợt 2",
    "What happened in this period": "Hoạt động trong kỳ",
    "Still owed today": "Còn nợ hôm nay",
    "Received": "Đã thu",
    "Total": "Tổng cộng",
    "Nothing is owed.": "Không ai còn nợ.",
}
