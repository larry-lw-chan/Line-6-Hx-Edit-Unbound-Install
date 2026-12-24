"""Which HX Unbound firmware runs on the Floor: editor command 0x4f (every build has it unless built with NAM_UNBOUND_INFO=0, unbound_info.py).
Read only; nothing on the unit changes. HX Edit must be closed (this tool opens the editor service itself).

  floor_info.py          prints the reply, e.g. {"fmt": 1, "blocks": [[380, 3250]], "feat": ["pair", "mirror", "meter"],
                         "ver": 1, "mf": {the Floor's manifest, or its state}}

Builds from "ver" 1 answer the identify key too: "mf", the 8 sectors of the Floor's manifest (auto/floor_manifest.py),
read from the eMMC when asked. That is how HX Edit Unbound learns what art is on the Floor with no developer file
(floor_look.py status). Printed here parsed.
Stock firmware and builds without the module refuse the command: the tool then says so.
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "hx"))
import usb_backend  # noqa: E402,F401  (libusb on Windows: libusb-package)
import hx_ctl  # noqa: E402

CMD = 0x4f                              # the stock firmware uses 0x53


def text(value):
    if isinstance(value, bytes):
        return value.decode("ascii", "replace")
    if isinstance(value, dict):
        return {text(k): text(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [text(v) for v in value]
    return value


def info(ctl):
    """The reply's map, or None when the firmware has no command 0x4f."""
    got = identify(ctl)
    if got is not None and isinstance(got.get("mf"), bytes):
        got["mf"] = got["mf"].hex()
    return got


def identify(ctl):
    """The reply's map with str keys, the manifest's sectors ("mf") left as bytes; None when the firmware has no command
    0x4f."""
    try:
        rep = ctl.ed.request(CMD)
    except hx_ctl.HxError as error:
        if "refused" in str(error):
            return None
        raise
    if not isinstance(rep, dict):
        return {}
    out = {}
    for key, value in rep.items():
        key = text(key)
        out[key] = value if key == "mf" else text(value)
    return out


def firmware(reply):
    """What floor_look.py status reports of the firmware, from identify()'s reply: {answers (0x4f at all), identify (the
    "mf" key: the manifest readable with no developer file), version, names ("real" | "helix"; None from a build too old
    to say), feat}."""
    if reply is None:
        return {"answers": False, "identify": False, "version": None, "names": None, "feat": None}
    feat = reply.get("feat") if isinstance(reply.get("feat"), list) else None
    says = "mf" in reply                        # builds from ver 1 report "real" in feat; older ones may have names unsaid
    return {"answers": True, "identify": says, "version": reply.get("ver"),
            "names": ("real" if "real" in (feat or []) else "helix") if says else None, "feat": feat}


def main():
    with hx_ctl.HxCtl(pid=0x4248, timeout=10.0) as ctl:
        got = identify(ctl)
    if got is None:
        print("no answer to 0x4f: stock firmware, or an image built before 0x4f was on by default")
        return 1
    if "mf" in got:
        import floor_manifest
        state, manifest, why = floor_manifest.parse(got["mf"])
        got["mf"] = manifest if state == "ok" else {"state": state, "why": why}
    print(json.dumps(got))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
