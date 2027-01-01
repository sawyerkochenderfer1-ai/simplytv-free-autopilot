"""Small 3D math helpers.

Everything is plain NumPy so there is no extra dependency. Matrices are
column-major (OpenGL convention) and are uploaded with transpose=GL_TRUE where
needed, so they can be written here in readable row order.
"""

import math

import numpy as np


def vec3(x=0.0, y=0.0, z=0.0):
    return np.array([x, y, z], dtype=np.float32)


def normalise(v):
    n = float(np.linalg.norm(v))
    if n < 1e-8:
        return np.zeros_like(v)
    return v / n


def identity():
    return np.identity(4, dtype=np.float32)


def translate(t):
    m = identity()
    m[0, 3], m[1, 3], m[2, 3] = float(t[0]), float(t[1]), float(t[2])
    return m


def scale(s):
    if np.isscalar(s):
        s = (s, s, s)
    m = identity()
    m[0, 0], m[1, 1], m[2, 2] = float(s[0]), float(s[1]), float(s[2])
    return m


def rotate_y(deg):
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    m = identity()
    m[0, 0], m[0, 2] = c, s
    m[2, 0], m[2, 2] = -s, c
    return m


def rotate_x(deg):
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    m = identity()
    m[1, 1], m[1, 2] = c, -s
    m[2, 1], m[2, 2] = s, c
    return m


def rotate_z(deg):
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    m = identity()
    m[0, 0], m[0, 1] = c, -s
    m[1, 0], m[1, 1] = s, c
    return m


def transform_points(matrix, points):
    """Apply a 4x4 to an (N,3) array of positions."""
    pts = np.asarray(points, dtype=np.float32)
    homo = np.hstack([pts, np.ones((len(pts), 1), dtype=np.float32)])
    return (homo @ np.asarray(matrix, dtype=np.float32).T)[:, :3]


def transform_normals(matrix, normals):
    """Apply the rotation part of a 4x4 to an (N,3) array of normals."""
    rot = np.asarray(matrix, dtype=np.float32)[:3, :3]
    out = np.asarray(normals, dtype=np.float32) @ rot.T
    lens = np.linalg.norm(out, axis=1, keepdims=True)
    return out / np.maximum(lens, 1e-8)


def smooth_to(current, target, rate, dt):
    """Frame-rate independent exponential approach."""
    return current + (target - current) * (1.0 - math.exp(-rate * dt))


def shortest_angle(a, b):
    """Signed smallest difference b - a, in degrees."""
    return (b - a + 180.0) % 360.0 - 180.0


def perspective(fov_deg, aspect, near, far):
    f = 1.0 / math.tan(math.radians(fov_deg) / 2.0)
    m = np.zeros((4, 4), dtype=np.float32)
    m[0, 0] = f / max(aspect, 1e-6)
    m[1, 1] = f
    m[2, 2] = (far + near) / (near - far)
    m[2, 3] = (2.0 * far * near) / (near - far)
    m[3, 2] = -1.0
    return m


def look_at(eye, target, up=(0.0, 1.0, 0.0)):
    eye = np.asarray(eye, dtype=np.float32)
    f = normalise(np.asarray(target, dtype=np.float32) - eye)
    u = normalise(np.asarray(up, dtype=np.float32))
    s = normalise(np.cross(f, u))
    u = np.cross(s, f)

    m = identity()
    m[0, :3] = s
    m[1, :3] = u
    m[2, :3] = -f
    m[0, 3] = -float(np.dot(s, eye))
    m[1, 3] = -float(np.dot(u, eye))
    m[2, 3] = float(np.dot(f, eye))
    return m


def yaw_pitch_to_dir(yaw_deg, pitch_deg):
    """Camera forward vector from yaw/pitch in degrees."""
    y = math.radians(yaw_deg)
    p = math.radians(pitch_deg)
    cp = math.cos(p)
    return normalise(vec3(math.cos(y) * cp, math.sin(p), math.sin(y) * cp))


def lerp(a, b, t):
    """Linear blend, t=0 -> a, t=1 -> b."""
    return a + (b - a) * t


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def aabb_overlap(min_a, max_a, min_b, max_b):
    return bool(np.all(min_a <= max_b) and np.all(max_a >= min_b))
