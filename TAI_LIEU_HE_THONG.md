# Tài Liệu Giải Thích Hệ Thống USB Hidden Zone Manager

## Tổng Quan

Hệ thống USB Hidden Zone Manager là một ứng dụng Python sử dụng giao diện đồ họa (Tkinter) để quản lý các vùng ẩn trên ổ USB. Nó cho phép tạo vùng ẩn bằng cách thu nhỏ phân vùng hiện có, lưu trữ file an toàn trong vùng ẩn, và trích xuất file khi cần.

## Kiến Trúc Hệ Thống

Hệ thống được chia thành các lớp chính, mỗi lớp chịu trách nhiệm một phần cụ thể để đảm bảo tính modular và dễ bảo trì.

### 1. PhysicalDriveIO

- **Chức năng**: Lớp này cung cấp giao diện cấp thấp để đọc và ghi dữ liệu trực tiếp lên ổ đĩa vật lý mà không qua hệ thống file. Điều này cho phép truy cập vùng ẩn nằm ngoài phân vùng chuẩn và lưu dữ liệu trực tiếp vào không gian raw của ổ USB.
- **Chi tiết kỹ thuật**:
  - Tham số chính: `path` là đường dẫn thiết bị Windows như `\\.\PhysicalDrive0`, `\\.\PhysicalDrive1`.
  - Mở thiết bị với `open(path, "rb")` để đọc hoặc `open(path, "r+b", buffering=0)` để ghi.
  - `read_raw(offset, length)`: sử dụng `f.seek(offset, os.SEEK_SET)` để di chuyển con trỏ đến `offset`, sau đó đọc `length` byte. Nếu đọc được ít hơn `length`, hàm vẫn trả về dữ liệu thực tế; nếu có lỗi, trả về `None`.
  - `write_raw(offset, data)`: mở thiết bị trong chế độ nhị phân đọc/ghi không sử dụng buffer, di chuyển con trỏ bằng `seek`, ghi data, gọi `f.flush()` rồi `os.fsync(f.fileno())` để đảm bảo mọi dữ liệu được ghi xuống phần cứng ngay lập tức.
  - Xử lý lỗi: Bắt ngoại lệ `OSError`/`IOError`, in thông báo chi tiết, và trả về `False` hoặc `None` để caller biết tác vụ thất bại.
  - Hỗ trợ offset 64-bit: cho phép ghi/đọc vào bất kỳ vị trí nào trên ổ đĩa lớn, không bị giới hạn bởi 32-bit.
- **Thuật toán và hành vi**:
  - Các lệnh read/write là tuần tự, ánh xạ trực tiếp tới sector của ổ.
  - Khi ghi vùng lớn, có thể chia block thành kích thước hợp lý (vd. 4096 byte) để giảm rủi ro và cải thiện hiệu suất.
- **Điểm mạnh công nghệ**: Truy cập raw disk hiệu quả, đảm bảo dữ liệu được ghi an toàn với `fsync`, hỗ trợ offset lớn, phù hợp cho ổ USB và ổ đĩa vật lý.
- **Lưu ý**: Chỉ hoạt động trên Windows với quyền admin, vì truy cập raw disk yêu cầu đặc quyền. Nếu thiết bị bị khóa hoặc đang sử dụng bởi hệ điều hành, thao tác có thể thất bại.

### 2. MetadataManager

- **Chức năng**: Lưu trữ và kiểm tra tính toàn vẹn thông tin về các vùng ẩn ở cuối ổ đĩa, giúp hệ thống chịu lỗi và dễ khôi phục trạng thái hiện tại của các zone.
- **Chi tiết kỹ thuật**:
  - **Vị trí lưu**: 1MB cuối ổ đĩa (`total_disk_size - 1024 * 1024`), được chọn để tránh xung đột với GPT backup và các dữ liệu hệ thống ở cuối đĩa. Vùng này được cố định và có thể truy cập trực tiếp khi cần đọc metadata.
  - **Cấu trúc dữ liệu**:
    - Header 11 byte: chữ ký `SCRT_V1` (7 byte) + checksum CRC32 của payload (4 byte).
    - Payload JSON: chứa một đối tượng với khóa `zones`, mỗi zone có:
      - `name`: tên vùng ẩn (chuỗi)
      - `size_bytes`: kích thước vùng ẩn tính bằng byte
      - `start_offset`: offset bắt đầu của vùng ẩn từ đầu ổ đĩa
      - `created_at`/`modified_at` (nếu có) để theo dõi thay đổi.
    - Tổng metadata được padding lên 4096 byte để dễ đọc/ghi và tránh ghi vào vùng không xác định.
  - Phương thức `pack_metadata(zones)`: chuyển danh sách zones thành JSON bytes, tính CRC32 trên JSON payload, đóng gói header + payload, rồi điền thêm `\x00` để đủ 4096 byte.
  - Phương thức `unpack_metadata(raw_data)`: đọc chữ ký, kiểm tra checksum CRC32, giải mã JSON. Nếu chữ ký không đúng hoặc checksum sai, trả về danh sách rỗng và cảnh báo dữ liệu bị hỏng.
  - Kiểm tra lỗi: xử lý `json.JSONDecodeError`, `struct.error`, checksum failure.
- **Bảo mật**: Checksum giúp phát hiện metadata bị thay đổi do lỗi ghi hoặc hư hỏng. Khi metadata không hợp lệ, ứng dụng không tiếp tục dùng thông tin cũ.
- **Điểm mạnh công nghệ**: Sử dụng CRC32 để kiểm tra toàn vẹn nhanh, JSON linh hoạt cho cấu trúc metadata, vị trí lưu an toàn tránh xung đột với GPT backup.
- **Lưu ý**: Metadata được ghi sau mỗi thay đổi zone để đồng bộ. Nếu thao tác bị gián đoạn trước khi metadata được cập nhật, hệ thống có thể cần quét lại và reset state.

### 3. HiddenZoneFS

- **Chức năng**: Triển khai hệ thống file đơn giản trên vùng ẩn, cho phép lưu trữ và truy vấn file bằng cách dùng bảng FAT nội bộ.
- **Chi tiết kỹ thuật**:
  - **FAT Table**: nằm tại đầu vùng ẩn (offset = `start_offset` của zone), kích thước cố định 4096 byte. Bảng này chứa tối đa 50 entry để quản lý file.
  - **Cấu trúc entry**: định dạng `"<64sQIB"` gồm:
    - 64 byte tên file UTF-8 đã vá `\x00`
    - 8 byte offset dữ liệu tính từ đầu vùng ẩn (uint64)
    - 4 byte kích thước file (uint32)
    - 1 byte trạng thái (1 = active, 0 = empty/inactive)
    - Phần còn lại của FAT được zero padding.
  - `data_start`: bắt đầu sau FAT, thường là `start_offset + 4096`.
  - `list_files()`: đọc toàn bộ FAT, unpack từng entry, lọc entry có `status == 1`, decode tên file bằng UTF-8, tính toán offset tuyệt đối là `zone_start + entry.offset`.
  - `read_file(file_name)`: tìm entry trong FAT có tên khớp, nếu tìm thấy, tính offset tuyệt đối (`zone_start + entry.offset`), đọc `entry.size` byte từ PhysicalDriveIO, trả về dữ liệu bytes. Nếu không tìm thấy hoặc lỗi, trả về `None`.
  - `add_file(file_path)`:
    - Đọc dữ liệu từ file nguồn.
    - Tính `next_offset` dựa trên entry cuối cùng hoặc `data_start` nếu chưa có file.
    - Căn chỉnh `next_offset` lên bội số 4096 để giữ alignment sector.
    - Kiểm tra dung lượng còn lại trong zone: `zone_size - FAT_SIZE - used_data`.
    - Ghi data vào vùng ẩn bằng `PhysicalDriveIO.write_raw()` tại offset tuyệt đối.
    - Viết entry FAT mới và cập nhật `status`, offset, kích thước.
  - Không có cơ chế xóa file phức tạp: xóa file chỉ có thể bằng cách đánh dấu `status = 0` hoặc xóa toàn bộ zone.
  - Không hỗ trợ thư mục, chỉ lưu file phẳng trong zone.
- **Quản lý không gian**: Kiểm tra dung lượng trước khi ghi. Nếu zone không đủ chỗ, trả về lỗi rõ ràng và không thay đổi FAT.
- **Điểm mạnh công nghệ**: Căn chỉnh sector 4096 byte giúp tối ưu hiệu suất I/O trên ổ USB, hỗ trợ tên Unicode, FAT đơn giản phù hợp với vùng ẩn nhỏ.
- **Lưu ý**: Hệ thống không xử lý phân mảnh linh hoạt; nếu cần xóa file, có thể phải tái tạo lại zone.

### 4. USBEngine

- **Chức năng**: Truy vấn thông tin ổ USB qua WMI và định vị layout phân vùng để xác định vùng trống và vùng sẵn sàng dùng cho zone ẩn.
- **Chi tiết kỹ thuật**:
  - Dùng `wmi.WMI()` để kết nối COM và truy vấn các lớp `Win32_DiskDrive`, `Win32_DiskDriveToDiskPartition`, `Win32_LogicalDiskToPartition`.
  - Lọc ổ USB/removable dựa trên `InterfaceType == 'USB'` hoặc `MediaType` tương ứng với thiết bị di động.
  - `get_layout()` thực hiện:
    - Lấy tổng `Size` của ổ và thông tin mỗi partition.
    - Sắp xếp các partition theo `StartingOffset` để xác định vùng trống giữa các partition.
    - Tính `boundary` là vị trí kết thúc của partition cuối cùng để biết có bao nhiêu không gian chưa phân bổ còn lại.
    - Trả về danh sách partition kèm start, size, type, và các khoảng trống (free space) nếu có.
  - Thread-safe: khởi tạo COM với `pythoncom.CoInitialize()` ở đầu thread và `CoUninitialize()` ở cuối thread.
- **Luồng dữ liệu**:
  - Khi quét ổ, hệ thống lấy layout trước tiên, sau đó hiển thị các phân vùng hiện tại và vùng ẩn có thể tạo.
  - Nếu ổ đã có zone ẩn, metadata sẽ được đọc và liên kết với layout đó.
- **Điểm mạnh công nghệ**: Tích hợp WMI để truy vấn hệ thống Windows chính thức, xử lý đa luồng an toàn, cung cấp layout phân vùng chính xác.
- **Lưu ý**: Chỉ hoạt động trên Windows, phụ thuộc WMI và quyền truy cập hệ thống. Nếu thiết bị không được nhận diện là USB/removable, nó có thể bị bỏ qua.

### 5. USBSecretApp

- **Chức năng**: Giao diện người dùng chính của ứng dụng, tích hợp tất cả module để người dùng có thể quét thiết bị, tạo/zona ẩn, lưu file và trích xuất file.
- **Chi tiết kỹ thuật**:
  - **UI Layout**: Sử dụng Tkinter với `Treeview` hiển thị các vùng của ổ đĩa (visible, hidden, free), các button điều khiển và thanh progress.
  - `Treeview` thường gồm các cột: `Name`, `Type`, `Start`, `Size`, `Status`.
  - **Quy trình tạo vùng ẩn**:
    - Nếu ổ không có vùng trống, ứng dụng tạo vùng trống bằng `diskpart`.
    - Tạo script `diskpart` gồm lệnh chọn disk, chọn partition, và `shrink desired=<size>` để thu nhỏ phân vùng hiện tại.
    - Sau khi có không gian trống, gọi `create hidden zone` để xác định `start_offset` và `size_bytes` của zone.
    - Khởi tạo FAT bằng cách ghi 4096 byte zero vào vị trí `start_offset` và cập nhật metadata tại cuối ổ.
  - **Lưu trữ file**:
    - Người dùng chọn file với `filedialog.askopenfilename()`.
    - Gọi `HiddenZoneFS.add_file()` để chèn file vào zone, ghi nội dung raw và cập nhật FAT.
    - Cập nhật lại cây hiển thị và metadata.
  - **Trích xuất file**:
    - Chọn file từ danh sách zone, gọi `HiddenZoneFS.read_file(file_name)` để lấy dữ liệu bytes từ vùng ẩn dựa trên FAT.
    - Ghi dữ liệu ra file hệ thống với `open(dest_path, 'wb')`.
  - **Xóa zone ẩn**:
    - Ghi đè toàn bộ zone bằng các block zero để xóa dữ liệu.
    - Xóa entry tương ứng trong metadata và ghi metadata mới.
    - Nếu xóa thất bại giữa chừng, hệ thống cố gắng rollback metadata hoặc giữ zone ở trạng thái không nhất quán để tránh mất thông tin.
  - **Threading**:
    - Các thao tác lâu như quét ổ, ghi dữ liệu, xóa zone được chạy trong thread riêng để tránh khóa giao diện.
    - Có thể sử dụng callback để cập nhật progress bar và hiển thị thông báo khi hoàn thành.
- **Điểm mạnh công nghệ**: Giao diện trực quan với Tkinter, tích hợp diskpart để quản lý partition, threading giúp UX mượt mà, rollback metadata tăng độ an toàn.
- **Lưu ý**: Nếu thao tác dài mà không dùng thread đúng cách, UI có thể bị đơ. Ứng dụng nên cảnh báo người dùng trước khi thao tác thay đổi partition hoặc vùng ẩn.

## Điểm Mạnh Công Nghệ Toàn Hệ Thống

- **Tích hợp sâu với Windows**: Hệ thống tận dụng các công cụ chính thức của Windows như WMI (Windows Management Instrumentation) để truy vấn thông tin ổ đĩa và diskpart để quản lý phân vùng. Điều này đảm bảo tính tương thích cao với hệ điều hành, tránh các phương pháp không chính thức có thể gây lỗi hoặc không tương thích. WMI cung cấp dữ liệu chính xác về layout ổ đĩa, trong khi diskpart thực hiện shrink partition một cách an toàn, giảm nguy cơ mất dữ liệu so với các công cụ bên thứ ba.
- **Bảo mật dữ liệu**: Raw disk access cho phép ghi dữ liệu trực tiếp vào sector của ổ đĩa mà không qua hệ thống file, làm cho vùng ẩn khó phát hiện và truy cập từ bên ngoài. Checksum CRC32 trên metadata đảm bảo tính toàn vẹn, phát hiện ngay nếu dữ liệu bị hỏng hoặc thay đổi. Khi xóa vùng ẩn, hệ thống ghi đè toàn bộ dữ liệu bằng zero block-by-block, đảm bảo không thể khôi phục dữ liệu đã xóa bằng các công cụ thông thường, tăng cường bảo mật.
- **Hiệu suất cao**: Căn chỉnh dữ liệu theo sector 4096 byte giúp tối ưu hóa hiệu suất I/O trên ổ USB, giảm latency và tăng tốc độ đọc/ghi. Threading cho phép chạy các thao tác nặng như ghi dữ liệu trong background, tránh block giao diện người dùng. Progress feedback cập nhật tiến độ thực tế, giúp người dùng theo dõi và cảm thấy ứng dụng phản hồi nhanh, cải thiện trải nghiệm tổng thể.
- **Dễ sử dụng**: Giao diện GUI dựa trên Tkinter với Treeview hiển thị trực quan cấu trúc ổ đĩa (visible, hidden, free), cho phép người dùng thao tác bằng cách click chuột mà không cần nhập lệnh dòng lệnh. Điều này phù hợp với người dùng không chuyên, giảm nguy cơ lỗi do nhập sai lệnh, và làm cho ứng dụng thân thiện hơn so với các công cụ dòng lệnh truyền thống.
- **Khả năng mở rộng**: Kiến trúc modular với các lớp độc lập (PhysicalDriveIO, MetadataManager, HiddenZoneFS, USBEngine, USBSecretApp) cho phép dễ dàng thêm tính năng mới như mã hóa AES cho dữ liệu vùng ẩn hoặc nén LZ4 để tiết kiệm không gian, mà không ảnh hưởng đến các phần khác. Điều này giúp hệ thống phát triển linh hoạt theo nhu cầu, từ một công cụ đơn giản thành một giải pháp bảo mật nâng cao.
- **An toàn rollback**: Cơ chế rollback metadata cho phép khôi phục trạng thái trước nếu thao tác gặp lỗi, như khi ghi metadata thất bại giữa chừng. Điều này ngăn ngừa mất thông tin quan trọng và đảm bảo hệ thống luôn ở trạng thái nhất quán, tăng độ tin cậy trong các thao tác rủi ro như thay đổi phân vùng hoặc xóa vùng ẩn.

## Quy Trình Hoạt Động

1. **Quét USB**: Sử dụng WMI để tìm ổ USB removable.
2. **Kết nối**: Chọn ổ và tải layout.
3. **Tạo vùng ẩn**:
   - Thu nhỏ phân vùng hiện có bằng diskpart (shrink).
   - Hoặc sử dụng vùng trống để tạo vùng ẩn mới.
4. **Lưu trữ file**: Chọn vùng ẩn, chọn file, ghi vào vùng ẩn với FAT.
5. **Trích xuất file**: Chọn file trong vùng ẩn, lưu ra vị trí mong muốn.
6. **Xóa vùng ẩn**: Ghi đè dữ liệu bằng zero, xóa khỏi metadata.

## Cảnh Báo An Toàn

- Ứng dụng sửa đổi phân vùng đĩa, có thể gây mất dữ liệu nếu không cẩn thận.
- Luôn sao lưu dữ liệu quan trọng trước khi sử dụng.
- Chỉ sử dụng trên ổ USB riêng, không trên ổ hệ thống.
- Xóa vùng ẩn sẽ mất toàn bộ file bên trong.

## Yêu Cầu Hệ Thống

- Python 3.x
- Thư viện: wmi, tkinter (built-in), struct, zlib, json, subprocess, threading, os
- Hệ điều hành: Windows (do sử dụng WMI và diskpart)

## Cách Chạy

1. Cài đặt wmi: `pip install wmi`
2. Chạy: `python main.py`

## Lưu Ý Phát Triển

- Sử dụng threading để tránh block UI trong các thao tác I/O.
- Căn chỉnh sector 4096 byte để tối ưu hiệu suất.
- Metadata lưu ở cuối ổ để tránh xung đột với GPT backup.
