import logging
import subprocess
import psutil

logger: logging.Logger = logging.getLogger(__name__)

class IOStat:
    def __init__(self, db: str):
        resolve_device: subprocess.CompletedProcess[str] = subprocess.run(["./src/resolve_device.sh", db],
                                    capture_output=True, text=True, check=False)
        if resolve_device.returncode != 0:
            logger.error("Error occurred while mapping DB dir to a device: %s", resolve_device.stderr)
            logger.error("IO statistics will not be captured")
            self.devices = None
        else:
            # A multi-disk LVM volume resolves to a space-separated list, e.g. sda sdb
            self.devices = resolve_device.stdout.split('\n')[0].split() or None

    def get_io_stat(self) -> int:
        if self.devices is None:
            return None
        counters = psutil.disk_io_counters(perdisk=True)
        return sum(counters[d].read_bytes for d in self.devices) // 1000