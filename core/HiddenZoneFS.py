import struct
from core.PhysicalDriveIO import PhysicalDriveIO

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