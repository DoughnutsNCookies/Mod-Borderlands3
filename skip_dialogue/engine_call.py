"""Calls a game function with arguments the SDK can't pass.

Some of the game's structs, such as the handle of a playing sound, have no fields the SDK can see, so
it passes them on empty. This fills in the arguments as bytes and gives them to the engine's own
ProcessEvent, which is what the SDK uses too.
"""

from __future__ import annotations

import ctypes
import struct
from typing import Any

from unrealsdk.unreal import UObject

ARGUMENT_BYTES = 512
FUNCTIONS_TO_SEARCH = 80

_process_event: Any = None


def _read(address: int, size: int) -> bytes:
    """Reads this process's memory. A bad address gives an error instead of a crash."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    kernel.ReadProcessMemory.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_size_t,
        ctypes.c_void_p,
    ]
    data = ctypes.create_string_buffer(size)
    if not kernel.ReadProcessMemory(kernel.GetCurrentProcess(), address, data, size, None):
        raise OSError(f"can't read {size} bytes at {address:#x}")
    return data.raw


def _find_process_event(obj: UObject) -> Any:
    """ProcessEvent is the one function of every object that the SDK has hooked, so it's the only
    one that starts with a jump."""
    table = struct.unpack("<Q", _read(obj._get_address(), 8))[0]
    entries = struct.unpack(f"<{FUNCTIONS_TO_SEARCH}Q", _read(table, 8 * FUNCTIONS_TO_SEARCH))
    hooked = {entry for entry in entries if _read(entry, 1) == b"\xe9"}
    if len(hooked) != 1:
        raise RuntimeError(f"expected one hooked function, found {len(hooked)}")
    prototype = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
    return prototype(hooked.pop())


def call(obj: UObject, name: str, arguments: dict[str, bytes]) -> dict[str, bytes]:
    """Calls obj's function. Takes and returns the arguments as bytes, by name."""
    global _process_event
    if _process_event is None:
        _process_event = _find_process_event(obj)
    function = getattr(obj, name).func
    places = {p.Name: (p.Offset_Internal, p.ElementSize) for p in function._properties()}
    data = ctypes.create_string_buffer(ARGUMENT_BYTES)
    if any(offset + size > ARGUMENT_BYTES for offset, size in places.values()):
        raise ValueError(f"{name} has too many arguments")
    for key, value in arguments.items():
        offset, size = places[key]
        if len(value) != size:
            raise ValueError(f"{name}: {key} should be {size} bytes, not {len(value)}")
        data[offset : offset + size] = value
    _process_event(obj._get_address(), function._get_address(), ctypes.addressof(data))
    return {key: data.raw[offset : offset + size] for key, (offset, size) in places.items()}
