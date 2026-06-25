#!/usr/bin/env python3
import os
import sys
import time

ROOT = os.environ.get("PISO_APP_ROOT", "/opt/pisowifi")
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import create_app
from app.services.device_monitor import monitor_devices


app = create_app()


def main() -> None:
    while True:
        with app.app_context():
            print(monitor_devices(), flush=True)
        time.sleep(30)


if __name__ == "__main__":
    main()
