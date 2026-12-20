# USB Hidden Zone Manager

## Giới thiệu

USB Hidden Zone Manager là một ứng dụng desktop được phát triển bằng Python và Tkinter, cho phép người dùng tạo và quản lý các vùng ẩn trên ổ USB. Ứng dụng này giúp bảo mật dữ liệu bằng cách ẩn các file trong vùng không thể truy cập được từ hệ thống file thông thường.

### Tính năng chính
- Quét và kết nối ổ USB
- Hiển thị cấu trúc lưu trữ của ổ USB
- Tạo vùng ẩn từ vùng trống hoặc thu nhỏ phân vùng hiện có
- Ẩn file vào vùng ẩn
- Lấy file từ vùng ẩn
- Xóa vùng ẩn an toàn

## Cài đặt

### Yêu cầu hệ thống
- Windows (do sử dụng WMI và diskpart)
- Python 3.7 trở lên
- Quyền Administrator (để truy cập ổ đĩa vật lý)

### Cài đặt dependencies
```bash
pip install pywin32 wmi
```

### Chạy ứng dụng
1. Mở Command Prompt với quyền Administrator
2. Chạy lệnh:
```bash
python main.py
```

## Hướng dẫn sử dụng

### 1. Khởi động ứng dụng
- Chạy file `main.py` với quyền Administrator
- Giao diện chính sẽ xuất hiện với 3 panel chính

### 2. Quét và kết nối USB
- Nhấn nút "Quét lại" để tìm kiếm các ổ USB kết nối
- Chọn ổ USB từ dropdown
- Nhấn "Kết nối" để tải cấu trúc lưu trữ

### 3. Xem cấu trúc lưu trữ
Panel chính hiển thị:
- **VISIBLE**: Các phân vùng thông thường
- **HIDDEN**: Các vùng ẩn đã tạo
- **FREE**: Vùng trống có thể tạo vùng ẩn
- **FILE**: Các file ẩn trong vùng ẩn

### 4. Tạo vùng ẩn

#### Từ vùng trống (FREE)
- Chọn vùng FREE trong treeview
- Nhấn "Tạo vùng ẩn"
- Nhập tên vùng ẩn và dung lượng (MB)
- Ứng dụng sẽ tạo vùng ẩn trong vùng trống

#### Từ phân vùng hiện có (VISIBLE)
- Chọn phân vùng VISIBLE
- Nhấn "Shrink Volume"
- Nhập dung lượng muốn thu nhỏ (MB)
- Ứng dụng sẽ thu nhỏ phân vùng và tạo vùng ẩn từ không gian thu được

### 5. Ẩn file
- Chọn vùng ẩn (HIDDEN) trong treeview
- Nhấn "Giấu File"
- Chọn file từ dialog
- File sẽ được sao chép vào vùng ẩn

### 6. Lấy file
- Mở rộng vùng ẩn để xem các file
- Chọn file cần lấy
- Nhấn "Lấy File"
- Chọn vị trí lưu file

### 7. Xóa vùng ẩn
- Chọn vùng ẩn (HIDDEN)
- Nhấn "Xóa vùng ẩn"
- Ứng dụng sẽ xóa vùng ẩn và trả lại không gian cho hệ thống

## Cấu trúc dự án

```
/
├── main.py                 # File khởi chạy ứng dụng
├── core/
│   ├── Application.py      # Giao diện chính và logic UI
│   ├── USBEngine.py        # Tương tác với ổ USB qua WMI
│   ├── PhysicalDriveIO.py  # Đọc/ghi dữ liệu thô
│   ├── MetadataManager.py  # Quản lý metadata vùng ẩn
│   └── HiddenZoneFS.py     # File system cho vùng ẩn
└── README.md              # Tài liệu này
```

## Cơ chế hoạt động

### Vùng ẩn
- Vùng ẩn được tạo trong không gian chưa phân bổ của ổ USB
- Metadata lưu tại 1MB cuối ổ để tránh ghi đè bảng GPT backup
- Mỗi vùng ẩn có file system riêng với bảng FAT đơn giản

### Bảo mật
- Vùng ẩn không xuất hiện trong hệ thống file thông thường
- Dữ liệu được mã hóa vị trí (không mã hóa nội dung)
- Chỉ truy cập được qua ứng dụng này

## Lưu ý quan trọng

⚠️ **Cảnh báo**: Ứng dụng này thao tác trực tiếp với ổ đĩa vật lý. Việc sử dụng sai có thể dẫn đến mất dữ liệu.

- Luôn sao lưu dữ liệu quan trọng trước khi sử dụng
- Chạy với quyền Administrator
- Không ngắt kết nối USB trong khi thao tác
- Kiểm tra kỹ trước khi xóa vùng ẩn

### Giới hạn
- Chỉ hỗ trợ Windows
- Dung lượng vùng ẩn tối đa phụ thuộc vào không gian trống
- Số file tối đa trong một vùng ẩn: 50
- Dung lượng file tối đa: giới hạn bởi vùng ẩn

## Phát triển

### Thêm tính năng mới
- Sửa đổi `Application.py` để thêm UI
- Thêm logic trong các module core tương ứng
- Đảm bảo thread-safe cho các thao tác I/O

### Debug
- Kiểm tra log trong console
- Sử dụng `test.py` để test các module riêng lẻ

## Giấy phép

Dự án này được phát triển cho mục đích giáo dục và nghiên cứu. Sử dụng tại rủi ro của bạn.

## Liên hệ

Nếu có vấn đề hoặc góp ý, vui lòng tạo issue trong repository.