"""pyusb needs a libusb library, and Windows has none of its own. libusb-package (pip install libusb-package) ships one:
load it before hx_ctl first looks for the Floor, and pyusb keeps using it. Without the package, pyusb looks for libusb as
it always does (Linux and macOS usually have it).

The tools that open the Floor's USB link import this first (floor_peek, floor_poke, floor_mirror)."""
try:
    import libusb_package
    import usb.backend.libusb1
    usb.backend.libusb1.get_backend(find_library=libusb_package.find_library)
except ImportError:
    pass
