import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog
import wmi
import json
import subprocess
import threading
import time
import struct
import zlib
import os
import pythoncom

# --- LỚP XỬ LÝ ĐỌC GHI ĐĨA VẬT LÝ ---
class PhysicalDriveIO:
    @staticmethod
    def read_raw(path, offset, length):
        try:
            with open(path, "rb") as f:
                f.seek(offset)
                return f.read(length)
        except Exception as e:
            print(f"Lỗi đọc đĩa: {e}")
            return None

    @staticmethod
    def write_raw(path, offset, data):
        try:
            with open(path, "r+b", buffering=0) as f:
                f.seek(offset)
                f.write(data)
                f.flush()
                os.fsync(f.fileno()) # Đảm bảo dữ liệu được đẩy xuống phần cứng
                return True
        except Exception as e:
            print(f"Lỗi ghi đĩa: {e}")
            return False

# --- QUẢN LÝ METADATA (LƯU Ở CUỐI Ổ) ---
class MetadataManager:
    SIGNATURE = b"SCRT_V1"
    SIZE = 4096  # 4KB
    
    @staticmethod
    def get_metadata_offset(total_disk_size):
        # Neo tại 1MB cuối cùng để tránh bảng GPT backup
        return total_disk_size - 1024 * 1024

    @staticmethod
    def pack_metadata(zones_list):
        json_data = json.dumps(zones_list).encode('utf-8')
        checksum = zlib.crc32(json_data)
        header = struct.pack("<7sI", MetadataManager.SIGNATURE, checksum)
        return (header + json_data).ljust(MetadataManager.SIZE, b'\x00')

    @staticmethod
    def unpack_metadata(raw_data):
        if not raw_data or not raw_data.startswith(MetadataManager.SIGNATURE):
            return []

        try:
            header_format = "<7sI"
            h_len = struct.calcsize(header_format)

            signature, checksum = struct.unpack(header_format, raw_data[:h_len])
            payload = raw_data[h_len:].split(b'\x00')[0]

            if zlib.crc32(payload) == checksum:
                return json.loads(payload.decode('utf-8'))

        except Exception as e:
            print("Lỗi unpack metadata:", e)

        return []

    

# --- HỆ THỐNG FILE SYSTEM NỘI BỘ TRONG VÙNG ẨN ---
class HiddenZoneFS:
    FILE_ENTRY_FMT = "<64sQIB" # Name(64), Offset(4), Size(4), Status(1)
    ENTRY_SIZE = struct.calcsize(FILE_ENTRY_FMT)
    MAX_FILES = 50

    def __init__(self, drive_path, zone_info):
        self.path = drive_path
        self.start = zone_info['start_offset']
        self.limit = zone_info['size_bytes']
        self.fat_offset = self.start
        SECTOR=4096
        self.data_start=((self.start+4096+SECTOR-1)//SECTOR)*SECTOR

    def list_files(self):
        raw = PhysicalDriveIO.read_raw(self.path, self.fat_offset, 4096)
        files = []
        if not raw: 
            return files
        
        for i in range(self.MAX_FILES):
            entry = raw[i*self.ENTRY_SIZE : (i+1)*self.ENTRY_SIZE]
            name, off, size, status = struct.unpack(self.FILE_ENTRY_FMT, entry)
            if status == 1:
                files.append({"name": name.decode('utf-8').strip('\x00'), "offset": off, "size": size})
        return files

    def add_file(self, name, data):
        SECTOR=4096

        files = self.list_files()
        #

        if len(files) >= self.MAX_FILES:
            return False, "Đã đạt tối đa số file!"

        if files:
            last_end=max(f['offset']+f['size'] for f in files)
            write_at=last_end
        else:
            write_at=self.data_start

        write_at=((write_at+SECTOR-1)//SECTOR)*SECTOR

        pad=(SECTOR-(len(data)%SECTOR))%SECTOR
        data_padded=data+b'\x00'*pad
        
        if write_at + len(data_padded) > self.start + self.limit:
            return False, "Vùng ẩn không đủ dung lượng!"

        if not PhysicalDriveIO.write_raw(self.path, write_at, data_padded):
            return False, "Lỗi ghi data"

        # Cập nhật bảng FAT
        raw_fat = bytearray(PhysicalDriveIO.read_raw(self.path, self.fat_offset, 4096) or b'\x00'*4096)
        new_entry = struct.pack(self.FILE_ENTRY_FMT, name.encode('utf-8')[:64], write_at, len(data), 1)
        pos = len(files) * self.ENTRY_SIZE
        raw_fat[pos:pos+self.ENTRY_SIZE] = new_entry
        
        ok = PhysicalDriveIO.write_raw(self.path, self.fat_offset, bytes(raw_fat))
        if not ok:
            return False, "Lỗi ghi FAT"

        return True, "Thành công"


# --- ENGINE KẾT NỐI USB ---
class USBEngine:
    def __init__(self, index):
        self.index = index
        self.path = f"\\\\.\\PhysicalDrive{index}"

    def get_layout(self):
        pythoncom.CoInitialize()
        try:
            c = wmi.WMI()
            disk = c.Win32_DiskDrive(Index=self.index)[0]
            parts = disk.associators("Win32_DiskDriveToDiskPartition")
            total_size = int(disk.Size)
            if not parts: return total_size, 0, []
            
            sorted_parts = sorted(parts, key=lambda x: int(x.StartingOffset))
            last_p = sorted_parts[-1]
            boundary = int(last_p.StartingOffset) + int(last_p.Size)
            
            partition_info = []
            for p in sorted_parts:
                logical = p.associators("Win32_LogicalDiskToPartition")
                drive = logical[0].DeviceID if logical else "N/A"
                partition_info.append({"label": drive, "size": int(p.Size), "start": int(p.StartingOffset)})
            return total_size, boundary, partition_info
        finally:
            pythoncom.CoUninitialize()

# --- GIAO DIỆN CHÍNH ---
class USBSecretApp:
    def __init__(self, root):
        self.root = root
        self.root.title("USB Hidden Zone Manager")
        self.root.geometry("900x650")
        self.engine = None
        self.setup_ui()
        self.scan_usbs()

    def setup_ui(self):
        self.progress=ttk.Progressbar(self.root, orient="horizontal", length=400, mode="determinate")
        self.progress.pack(padx=5)
        # 1. Top Panel
        top = ttk.LabelFrame(self.root, text=" 1. Thiết bị ")
        top.pack(fill="x", padx=10, pady=5)
        self.usb_combo = ttk.Combobox(top, state="readonly")
        self.usb_combo.pack(side="left", padx=10, pady=10, expand=True, fill="x")
        ttk.Button(top, text="Quét lại", command=self.scan_usbs).pack(side="left", padx=5)
        ttk.Button(top, text="Kết nối", command=self.connect_usb).pack(side="left", padx=5)

        # 2. Main View
        mid = ttk.LabelFrame(self.root, text=" 2. Cấu trúc lưu trữ & File ẩn ")
        mid.pack(fill="both", expand=True, padx=10, pady=5)
        cols = ("type", "name", "size", "info")
        self.tree = ttk.Treeview(mid, columns=cols, show="headings")
        self.tree.heading("type", text="Loại"); self.tree.column("type", width=100)
        self.tree.heading("name", text="Tên vùng/File"); self.tree.column("name", width=300)
        self.tree.heading("size", text="Dung lượng"); self.tree.column("size", width=120)
        self.tree.heading("info", text="Trạng thái"); self.tree.column("info", width=250)
        self.tree.pack(fill="both", expand=True, padx=5, pady=5)
        self.tree.bind("<<TreeviewSelect>>", self.on_selection)

        # 3. Control Panel
        bot = ttk.LabelFrame(self.root, text=" 3. Thao tác ")
        bot.pack(fill="x", padx=10, pady=5)
        self.btn_create = ttk.Button(bot, text="Tạo Vùng Ẩn", command=self.ui_create_zone, state="disabled")
        self.btn_create.pack(side="left", padx=10, pady=10)
        self.btn_delete=ttk.Button(bot, text="Xóa vùng ẩn", command=self.ui_delete_zone, state="disabled")
        self.btn_delete.pack(side="left", padx=10, pady=10)
        self.btn_write = ttk.Button(bot, text="Giấu File", command=self.ui_write_file, state="disabled")
        self.btn_write.pack(side="left", padx=10, pady=10)
        self.btn_read = ttk.Button(bot, text="Lấy File", command=self.ui_read_file, state="disabled")
        self.btn_read.pack(side="left", padx=10, pady=10)

    def scan_usbs(self):
        c = wmi.WMI()
        self.usb_list = [f"Disk {d.Index}: {d.Caption}" for d in c.Win32_DiskDrive() if "USB" in d.InterfaceType or "Removable" in str(d.MediaType)]
        self.usb_combo['values'] = self.usb_list
        if self.usb_list: self.usb_combo.current(0)

    def connect_usb(self):
        sel = self.usb_combo.get()
        if not sel: return
        idx = int(sel.split(":")[0].replace("Disk ", ""))
        self.engine = USBEngine(idx)
        self.refresh_tree()

    def refresh_tree(self):
        for i in self.tree.get_children(): self.tree.delete(i)
        if not self.engine: return
        
        total, boundary, parts = self.engine.get_layout()
        meta_off = MetadataManager.get_metadata_offset(total)
        
        # Đọc Metadata từ cuối ổ
        raw_meta = PhysicalDriveIO.read_raw(self.engine.path, meta_off, MetadataManager.SIZE)
        zones = MetadataManager.unpack_metadata(raw_meta)
        
        # Hiển thị Visible
        for p in parts:
            self.tree.insert("", "end", values=("VISIBLE", f"Phân vùng {p['label']}", f"{p['size']/1e9:.2f} GB", "Sẵn sàng shrink"), tags=('vis',))
        
        # Hiển thị Hidden & Files
        used_hidden = 0
        for z in zones:
            z_id = self.tree.insert("", "end", values=("HIDDEN", z['name'], f"{z['size_bytes']/1e6:.1f} MB", "Vùng ẩn an toàn"), tags=('hid',))
            used_hidden += z['size_bytes']
            fs = HiddenZoneFS(self.engine.path, z)
            for f in fs.list_files():
                self.tree.insert(z_id, "end", values=("FILE", f"  ↳ {f['name']}", f"{f['size']/1024:.1f} KB", "Dữ liệu ẩn"))

        # Hiển thị Unallocated (Vùng trống giữa boundary và Metadata)
        free = meta_off - boundary - used_hidden
        if free > 1e6:
            self.tree.insert("", "end", values=("FREE", "Vùng trống", f"{free/1e6:.1f} MB", "Có thể tạo vùng ẩn"), tags=('free',))
        
        self.tree.tag_configure('hid', foreground='green', font=('Arial', 9, 'bold'))
        self.tree.tag_configure('free', foreground='blue')

    def on_selection(self, event):
        sel = self.tree.focus()
        if not sel: return
        v = self.tree.item(sel)['values']
        if v[0]=="VISIBLE":
            self.btn_create.config(text="Shrink Volum", state="normal")
        elif v[0]=="FREE":
            self.btn_create.config(text="Tạo vùng ẩn", state="normal")
        else:
            self.btn_create.config(state="disabled")
        #self.btn_create.config(state="normal" if v[0] in ["VISIBLE", "FREE"] else "disabled")
        self.btn_write.config(state="normal" if v[0] == "HIDDEN" else "disabled")
        self.btn_read.config(state="normal" if v[0] == "FILE" else "disabled")
        self.btn_delete.config(state="normal" if v[0]=="HIDDEN" else "disabled")

    def ui_create_zone(self):
        sel = self.tree.focus()
        v = self.tree.item(sel)['values']

        # --- CASE 1: VISIBLE -> SHRINK ---
        if v[0] == "VISIBLE":
            size_mb = simpledialog.askinteger("Shrink", "Dung lượng muốn thu nhỏ (MB):")
            if not size_mb: return

            def task():
                self.root.after(0, lambda: self.lock_ui(True))

                success = self.execute_shrink(v[1], size_mb)
                if success:
                    self.root.after(0, lambda: messagebox.showinfo("Xong", "Đã tạo vùng trống (Unallocated)!"))
                    self.root.after(0, self.refresh_tree)
                else:
                    self.root.after(0, lambda: messagebox.showerror("Lỗi", "Không thể thu nhỏ phân vùng"))

                self.root.after(0, lambda: self.lock_ui(False))
        
            threading.Thread(target=task, daemon=True).start()
            return

        # --- CASE 2: FREE -> CREATE HIDDEN ---
        if v[0] != "FREE":
            return

        name = simpledialog.askstring("Vùng ẩn", "Tên vùng ẩn:")
        size_mb = simpledialog.askinteger("Dung lượng", "Dung lượng (MB):")
        if not name or not size_mb: return

        def task():
            pythoncom.CoInitialize()
            try:
                total, boundary, _ = self.engine.get_layout()
                meta_off = MetadataManager.get_metadata_offset(total)

                raw_meta = PhysicalDriveIO.read_raw(self.engine.path, meta_off, MetadataManager.SIZE)
                zones = MetadataManager.unpack_metadata(raw_meta)

                ALIGN = 1024*1024
                occupied = [(0, boundary + ALIGN)]
                for z in zones:
                    occupied.append((z['start_offset'], z['start_offset'] + z['size_bytes']))
                occupied.append((meta_off, total))
                occupied.sort()

                size_b = size_mb * 1024 * 1024
                start_at = None

                for i in range(len(occupied)):
                    cur_end = ((occupied[i][1] + ALIGN - 1) // ALIGN) * ALIGN
                    next_s = occupied[i+1][0] if i+1 < len(occupied) else meta_off
                    if next_s - cur_end >= size_b:
                        start_at = cur_end
                        break

                if not start_at or start_at + size_b > meta_off:
                    self.root.after(0, lambda: messagebox.showerror("Lỗi", "Không đủ vùng trống!"))
                    return

                # init FAT
                fat_init = b'\x00' * 4096
                if not PhysicalDriveIO.write_raw(self.engine.path, start_at, fat_init):
                    self.root.after(0, lambda: messagebox.showerror("Lỗi", "Không thể tạo FAT"))
                    return

                zones.append({
                    "name": name,
                    "size_bytes": size_b,
                    "start_offset": start_at
                })
                
                final = MetadataManager.pack_metadata(zones)

                if PhysicalDriveIO.write_raw(self.engine.path, meta_off, final):
                    self.root.after(0, self.refresh_tree)
                    self.root.after(0, lambda: messagebox.showinfo("Xong", "Đã tạo vùng ẩn!"))

            finally:
                pythoncom.CoUninitialize()

        threading.Thread(target=task, daemon=True).start()

    def execute_shrink(self, drive_label, size_mb):
        letter = drive_label.split()[-1].replace(":", "")

        script = (
            f"select disk {self.engine.index}\n"
            f"select volume {letter}\n"
            f"shrink desired={size_mb}\n"
            f"exit\n"
        )

        try:
            res = subprocess.run(
                ["diskpart"],
                input=script,
                text=True,
                capture_output=True
            )

            print(res.stdout)

            if "successfully" in res.stdout.lower():
                return True

            return False

        except Exception as e:
            print("Diskpart error:", e)
            return False


    def ui_write_file(self):
        sel = self.tree.focus()
        z_name = self.tree.item(sel)['values'][1]
        path = filedialog.askopenfilename()
        if not path: return

        def task():
            total, boundary, _ = self.engine.get_layout()
            meta_off = MetadataManager.get_metadata_offset(total)
            zones = MetadataManager.unpack_metadata(PhysicalDriveIO.read_raw(self.engine.path, meta_off, MetadataManager.SIZE))
            z_info = next(z for z in zones if z['name'] == z_name)
            if not z_info:
                messagebox.showerror("Loi","Khong tim thay vung an")
                return
            
            with open(path, "rb") as f: data = f.read()
            fs = HiddenZoneFS(self.engine.path, z_info)
            ok, msg = fs.add_file(os.path.basename(path), data)
            self.root.after(0, self.refresh_tree)
            self.root.after(0, lambda: messagebox.showinfo("KQ", msg))
        threading.Thread(target=task, daemon=True).start()

    def ui_read_file(self):
        sel = self.tree.focus()
        f_name = self.tree.item(sel)['values'][1].replace("  ↳ ", "").strip()
        p_sel = self.tree.parent(sel)
        z_name = self.tree.item(p_sel)['values'][1]
        
        save_p = filedialog.asksaveasfilename(initialfile=f_name)
        if not save_p: return

        def task():
            total, _, _ = self.engine.get_layout()
            meta_off = MetadataManager.get_metadata_offset(total)
            zones = MetadataManager.unpack_metadata(PhysicalDriveIO.read_raw(self.engine.path, meta_off, MetadataManager.SIZE))
            z_info = next(z for z in zones if z['name'] == z_name)
            if not z_info:
                messagebox.showerror("Loi","Khong tim thay vung an")
                return 

            fs = HiddenZoneFS(self.engine.path, z_info)
            files = fs.list_files()
            
            # Bổ sung nhanh hàm đọc data trực tiếp
            f_info = next(f for f in files if f['name'] == f_name)
            if not f_info:
                messagebox.showerror("Lỗi", "Không tìm thấy file")
                return
            data = PhysicalDriveIO.read_raw(self.engine.path, f_info['offset'], f_info['size'])
            
            if data:
                with open(save_p, "wb") as f: f.write(data)
                self.root.after(0, lambda: messagebox.showinfo("Xong", "Đã trích xuất file!"))
        threading.Thread(target=task, daemon=True).start()
    
    def ui_delete_zone(self):
        sel = self.tree.focus()
        z_name = self.tree.item(sel)['values'][1]
        self.delete_zone_safe(z_name)

    def lock_ui(self, state):
        st = "disabled" if state else "normal"
        self.btn_create.config(state=st)
        self.btn_write.config(state=st)
        self.btn_read.config(state=st)

    def delete_zone_safe(self, z_name):
        def task():
            try:
                # --- 1. Disable UI ---
                self.root.after(0, lambda: self.lock_ui(True))

                # --- 2. Lấy layout ---
                total, _, _ = self.engine.get_layout()
                meta_off = MetadataManager.get_metadata_offset(total)

                raw_meta = PhysicalDriveIO.read_raw(self.engine.path, meta_off, MetadataManager.SIZE)
                zones = MetadataManager.unpack_metadata(raw_meta)

                if not zones:
                    raise Exception("Không tìm thấy metadata hoặc metadata lỗi")

                # --- 3. Tìm zone ---
                z = next((z for z in zones if z['name'] == z_name), None)
                if not z:
                    raise Exception("Không tìm thấy vùng ẩn")

                start = z['start_offset']
                size = z['size_bytes']

                # --- 4. Cảnh báo nếu có file ---
                fs = HiddenZoneFS(self.engine.path, z)
                files = fs.list_files()
                if files:
                    confirm = messagebox.askyesno(
                        "Cảnh báo",
                        f"Vùng '{z_name}' chứa {len(files)} file. Xóa sẽ mất toàn bộ dữ liệu. Tiếp tục?"
                    )
                    if not confirm:
                        return

                # --- 5. Align sector ---
                SECTOR = 4096
                start_aligned = (start // SECTOR) * SECTOR
                end_aligned = ((start + size + SECTOR - 1) // SECTOR) * SECTOR

                # --- 6. Backup metadata (rollback) ---
                backup_meta = raw_meta[:]  # copy

                # --- 7. Ghi đè dữ liệu ---
                block_size = 1024 * 1024  # 1MB cho nhanh
                zero_block = b'\x00' * block_size

                total_bytes=end_aligned-start_aligned
                processed=0

                current = start_aligned
                while current < end_aligned:
                    write_len = min(block_size, end_aligned - current)
                    data = zero_block[:write_len]

                    ok = PhysicalDriveIO.write_raw(self.engine.path, current, data)
                    if not ok:
                        raise Exception(f"Ghi đè thất bại tại offset {current}")

                    current += write_len
                    processed+=write_len

                    percent=int((processed/total_bytes)*100)
                    self.root.after(0, lambda p=percent: self.progress.config(value=p))

                # --- 8. Xóa khỏi metadata ---
                new_zones = [zone for zone in zones if zone['name'] != z_name]

                new_meta = MetadataManager.pack_metadata(new_zones)

                # --- 9. Ghi metadata mới ---
                if not PhysicalDriveIO.write_raw(self.engine.path, meta_off, new_meta):
                    # rollback
                    PhysicalDriveIO.write_raw(self.engine.path, meta_off, backup_meta)
                    raise Exception("Lỗi ghi metadata, đã rollback")

                # --- 10. Refresh UI ---
                self.root.after(0, self.refresh_tree)
                self.root.after(0, lambda: messagebox.showinfo("Xong", f"Đã xóa vùng '{z_name}' an toàn"))

            except Exception as e:
                self.root.after(0, lambda: messagebox.showerror("Lỗi", str(e)))

            finally:
                self.root.after(0, lambda: self.lock_ui(False))
                self.root.after(0, lambda: self.progress.config(value=0))

        threading.Thread(target=task, daemon=True).start()

if __name__ == "__main__":
    root = tk.Tk()
    app = USBSecretApp(root)
    root.mainloop()