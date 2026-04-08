import sys


try:
    import tkinter  # noqa: F401
except ModuleNotFoundError:
    print("ERROR: tkinter module not found.")
    print("On Debian/Ubuntu install it with: sudo apt-get update && sudo apt-get install -y python3-tk")
    sys.exit(1)

print("tkinter OK")
