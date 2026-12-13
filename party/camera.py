"""Project a live N64 board token into the 960 by 720 emulator frame."""

import math
import struct

# Camera-list pointer, offset of the eye vector and GW_PLAYER object pointer.
LAYOUTS = {1: (0xC3110, 0, 32), 2: (0xC9B80, 12, 36), 3: (0xA0550, 16, 36)}


def unit(v):
    length = math.hypot(*v)
    if length < 1e-6:
        return (0, 0, 0)
    return tuple(x / length for x in v)


def cross(a, b):
    x, y, z = a
    u, v, w = b
    return (y * w - z * v, z * u - x * w, x * v - y * u)


def project(camera, point):
    """Return screen position and pixels per world unit, accounting for viewport pan and zoom."""
    eye, at, up = camera[:3], camera[3:6], camera[6:9]
    sx, sy, _, tx, ty = camera[9:14]
    fov = camera[16]
    if not (0 < fov < 179 and sx > 0 and sy > 0):
        return None
    forward = unit([x - y for x, y in zip(at, eye)])
    right = unit(cross(forward, up))
    if not any(right):
        return None
    vertical = cross(right, forward)
    relative = [x - y for x, y in zip(point, eye)]
    depth = math.sumprod(relative, forward)
    if depth < 0.001:
        return None
    # Viewport values are in quarter pixels. The MCP uses a 3x presentation.
    extent = depth * math.tan(math.radians(fov) * 0.5)
    x = 0.75 * (tx + sx * math.sumprod(relative, right) * 0.75 / extent)
    y = 0.75 * (ty - sy * math.sumprod(relative, vertical) / extent)
    if not (48 <= x <= 912 and 48 <= y <= 684):
        return None
    return (round(x), round(y), 0.75 * sy / extent)


def player_anchor(s, slot):
    e = s.e
    address, offset, obj = LAYOUTS[s.game]
    cam = e.u32(address) - 0x80000000
    token = e.u32(s.layout.players + s.layout.stride * slot + obj) - 0x80000000
    if not (0 < cam < 4194200 and 0 < token < 4194200):
        return None

    def floats(start, count):
        return struct.unpack(
            f">{count}f",
            struct.pack(f">{count}I", *(e.u32(start + 4 * j) for j in range(count))),
        )

    camera = floats(cam + offset, 17)
    model = floats(token + 12, 9)
    if not (0.05 < model[7] < 8 and all(math.isfinite(x) for x in (*model, *camera))):
        return None
    result = project(camera, model[:3])
    if result is None:
        return None
    x, y, scale = result
    height = scale * model[7] * {1: 54, 2: 8.4, 3: 8.4}[s.game]
    if not 9 <= height <= 190:
        return None
    head = round(y - height)
    return (x, head) if 72 <= x <= 888 and 158 <= head <= 528 else None
