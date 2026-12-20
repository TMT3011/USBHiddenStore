import pythoncom, wmi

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