import json, zlib, struct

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