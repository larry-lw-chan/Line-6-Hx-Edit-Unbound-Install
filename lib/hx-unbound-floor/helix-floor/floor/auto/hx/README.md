# hx/: HX Edit's USB protocol

`hx_ctl.py` and `hx_dfu_reboot.py` are by Derek Bui ([nocaseguy](https://github.com/nocaseguy)). They are copied unchanged from [hx-stomp-nam-lite](https://github.com/nocaseguy/hx-stomp-nam-lite) `tools/` at `aa5f5a81f635` (GPL-3.0-or-later, as this repository).

The Floor tools in `auto/` (`floor_peek`, `floor_poke`, `floor_mirror` and those built on them) talk to the Floor through them.

They need these packages:

```
pip install pyusb msgpack libusb-package
```

`libusb-package` supplies libusb on Windows, and `auto/usb_backend.py` loads it. Close HX Edit before using any of these tools: only one program can hold the Floor's USB link.
