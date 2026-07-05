# Run in an Administrator Windows PowerShell.
# Requires usbipd-win: https://github.com/dorssel/usbipd-win
#
# 1. List USB devices and find your USB-CAN adapter BUSID.
usbipd list

# 2. Bind once. Replace 1-4 with the real BUSID from `usbipd list`.
# usbipd bind --busid 1-4

# 3. Attach to the target WSL distro every time after reconnect/reboot.
# usbipd attach --wsl Ubuntu-22.04 --busid 1-4

# 4. Verify inside WSL:
# lsusb
# ip link
# bash scripts/start_can.sh can0 1000000

