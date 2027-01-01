"""Modern-OpenGL renderer for the sandbox.

Deliberately small: one shader for lit, optionally textured geometry, plus a
handful of mesh builders (box, sphere, cylinder, quad). Everything is drawn
with VAOs/VBOs and indexed triangles.

Graphics settings scale the work done here - see GraphicsSettings in
game/settings.py. Low turns off shadows/ambient occlusion-ish extras and
reduces geometry detail; Ultra cranks them up.
"""

import ctypes
import math

import numpy as np
from OpenGL.GL import *

from . import mathutil as m

# --------------------------------------------------------------- shaders
VERT_SRC = """
#version 330 core
layout (location = 0) in vec3 aPos;
layout (location = 1) in vec3 aNormal;
layout (location = 2) in vec2 aUV;
layout (location = 3) in vec4 iM0;
layout (location = 4) in vec4 iM1;
layout (location = 5) in vec4 iM2;
layout (location = 6) in vec4 iM3;
layout (location = 7) in vec3 iColor;
layout (location = 8) in float aAlpha;      // per-part opacity

uniform mat4 uModel;
uniform mat4 uViewProj;
uniform vec3 uColor;
uniform int uInstanced;

out vec3 vWorldPos;
out vec3 vNormal;
out vec2 vUV;
out vec3 vColor;
out float vAlpha;

void main() {
    mat4 model = uInstanced == 1 ? mat4(iM0, iM1, iM2, iM3) : uModel;
    vec4 world = model * vec4(aPos, 1.0);
    vWorldPos = world.xyz;
    vNormal = mat3(model) * aNormal;
    vUV = aUV;
    vColor = uInstanced == 1 ? iColor : uColor;
    vAlpha = aAlpha;
    gl_Position = uViewProj * world;
}
"""

FRAG_SRC = """
#version 330 core
in vec3 vWorldPos;
in vec3 vNormal;
in vec2 vUV;
in vec3 vColor;
in float vAlpha;

uniform vec3 uCamPos;
uniform sampler2D uTex;
uniform int  uUseTex;
uniform int  uQuality;      // 0 low, 1 medium, 2 high, 3 ultra
uniform int  uUnlit;
uniform float uNight;        // 0 day, 1 night
uniform float uAlpha;

out vec4 FragColor;

void main() {
    vec3 base = vColor;
    if (uUseTex == 1) {
        vec4 t = texture(uTex, vUV);
        if (t.a < 0.35) discard;
        base *= t.rgb;
    }

    float part_alpha = uAlpha * vAlpha;
    if (uUnlit == 1) {
        FragColor = vec4(base, part_alpha);
        return;
    }

    vec3 N = normalize(vNormal);
    vec3 L = normalize(vec3(0.45, 0.85, 0.32));

    // wrapped diffuse keeps interiors readable instead of pitch black
    float ndl = dot(N, L);
    float diff = clamp(ndl * 0.5 + 0.5, 0.0, 1.0);

    // Night is a single scalar rather than a second lighting model: the sun
    // term collapses, the ambient cools and dims, and everything that must
    // stay bright - lamps, headlights, particles - is drawn unlit and so is
    // untouched by it. That keeps one shader path for both times of day.
    float night = clamp(uNight, 0.0, 1.0);
    float ambient = mix(0.34, 0.085, night);
    vec3 tint = mix(vec3(1.0), vec3(0.62, 0.70, 1.0), night);
    vec3 col = base * tint * (ambient + diff * mix(0.72, 0.26, night));

    if (uQuality >= 1) {
        // subtle specular sheen
        vec3 V = normalize(uCamPos - vWorldPos);
        vec3 H = normalize(L + V);
        float spec = pow(max(dot(N, H), 0.0), 48.0) * 0.16;
        col += vec3(spec);
    }
    if (uQuality >= 2) {
        // gentle hemisphere tint: cool from below, warm from above
        float up = N.y * 0.5 + 0.5;
        col *= mix(vec3(0.90, 0.92, 1.00), vec3(1.04, 1.01, 0.96), up);
    }
    if (uQuality >= 1) {
        // distance fog softens the far wall
        float d = length(uCamPos - vWorldPos);
        float fog = clamp((d - 34.0) / 46.0, 0.0, 0.62);
        col = mix(col, vec3(0.30, 0.31, 0.34), fog);
    }

    // window glass is the one place in the game that needs real
    // transparency: it is what lets you see the driver through it
    if (part_alpha < 0.999) {
        vec3 V = normalize(uCamPos - vWorldPos);
        float fres = pow(1.0 - abs(dot(N, V)), 2.0);
        col += vec3(0.10, 0.13, 0.17) * fres;
    }
    FragColor = vec4(col, part_alpha);
}
"""


def _compile(src, kind):
    sid = glCreateShader(kind)
    glShaderSource(sid, src)
    glCompileShader(sid)
    if glGetShaderiv(sid, GL_COMPILE_STATUS) != GL_TRUE:
        raise RuntimeError(glGetShaderInfoLog(sid).decode())
    return sid


def build_program():
    vs = _compile(VERT_SRC, GL_VERTEX_SHADER)
    fs = _compile(FRAG_SRC, GL_FRAGMENT_SHADER)
    pid = glCreateProgram()
    glAttachShader(pid, vs)
    glAttachShader(pid, fs)
    glLinkProgram(pid)
    if glGetProgramiv(pid, GL_LINK_STATUS) != GL_TRUE:
        raise RuntimeError(glGetProgramInfoLog(pid).decode())
    glDeleteShader(vs)
    glDeleteShader(fs)
    return pid


# ----------------------------------------------------------------- mesh
class Mesh:
    """Indexed triangle mesh living on the GPU."""

    def __init__(self, vertices, indices):
        self.count = len(indices)
        self.vertex_count = len(vertices)
        v = np.asarray(vertices, dtype=np.float32).ravel()
        i = np.asarray(indices, dtype=np.uint32).ravel()

        self.vao = glGenVertexArrays(1)
        self.vbo = glGenBuffers(1)
        self.ebo = glGenBuffers(1)

        glBindVertexArray(self.vao)
        glBindBuffer(GL_ARRAY_BUFFER, self.vbo)
        glBufferData(GL_ARRAY_BUFFER, v.nbytes, v, GL_STATIC_DRAW)
        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, self.ebo)
        glBufferData(GL_ELEMENT_ARRAY_BUFFER, i.nbytes, i, GL_STATIC_DRAW)

        stride = 8 * 4
        glEnableVertexAttribArray(0)
        glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, stride, ctypes.c_void_p(0))
        glEnableVertexAttribArray(1)
        glVertexAttribPointer(1, 3, GL_FLOAT, GL_FALSE, stride, ctypes.c_void_p(12))
        glEnableVertexAttribArray(2)
        glVertexAttribPointer(2, 2, GL_FLOAT, GL_FALSE, stride, ctypes.c_void_p(24))

        # One streamed record = transposed model matrix + colour (19 floats).
        self.instance_vbo = glGenBuffers(1)
        glBindBuffer(GL_ARRAY_BUFFER, self.instance_vbo)
        inst_stride = 19 * 4
        # These instanced attributes remain enabled on the VAO during ordinary
        # (non-instanced) draws too.  Supply a valid element zero from the
        # outset rather than leaving the attribute buffer with no data store;
        # older drivers may try to fetch it before the shader's uInstanced
        # branch discards those values.  A one-record identity/white value is
        # harmless for regular draws and is replaced by the streamed batch.
        default_instance = np.zeros(19, dtype=np.float32)
        default_instance[[0, 5, 10, 15]] = 1.0
        default_instance[16:19] = 1.0
        glBufferData(GL_ARRAY_BUFFER, default_instance.nbytes,
                     default_instance, GL_STATIC_DRAW)
        for col in range(4):
            loc = 3 + col
            glEnableVertexAttribArray(loc)
            glVertexAttribPointer(loc, 4, GL_FLOAT, GL_FALSE, inst_stride,
                                  ctypes.c_void_p(col * 16))
            glVertexAttribDivisor(loc, 1)
        glEnableVertexAttribArray(7)
        glVertexAttribPointer(7, 3, GL_FLOAT, GL_FALSE, inst_stride,
                              ctypes.c_void_p(64))
        glVertexAttribDivisor(7, 1)
        # Per-part opacity. Lives on the VAO (not a uniform) because a car
        # has opaque panels and glass in the same instanced batch, and a
        # uniform would apply to the whole draw. A constant array is the
        # cheapest way to give every mesh a default of 1.0; only the car's
        # glazing overrides it by calling set_alpha().
        self.alpha_vbo = glGenBuffers(1)
        glBindBuffer(GL_ARRAY_BUFFER, self.alpha_vbo)
        one = np.ones(len(vertices), dtype=np.float32)
        glBufferData(GL_ARRAY_BUFFER, one.nbytes, one, GL_STATIC_DRAW)
        glEnableVertexAttribArray(8)
        glVertexAttribPointer(8, 1, GL_FLOAT, GL_FALSE, 4,
                              ctypes.c_void_p(0))
        glVertexAttribDivisor(8, 0)
        glBindVertexArray(0)

    def set_alpha(self, value):
        """Make every vertex of this mesh translucent (or opaque again).

        Used for the car's glazing, which is the only part of the world
        that is meant to be seen through. Re-specifying the whole buffer
        keeps it to one call and no per-frame tracking.
        """
        One = np.full(self.vertex_count, float(value), dtype=np.float32)
        glBindBuffer(GL_ARRAY_BUFFER, self.alpha_vbo)
        glBufferData(GL_ARRAY_BUFFER, One.nbytes, One, GL_STATIC_DRAW)

    def draw(self):
        glBindVertexArray(self.vao)
        glDrawElements(GL_TRIANGLES, self.count, GL_UNSIGNED_INT, None)

    def destroy(self):
        glDeleteVertexArrays(1, [self.vao])
        glDeleteBuffers(1, [self.vbo])
        glDeleteBuffers(1, [self.ebo])
        glDeleteBuffers(1, [self.instance_vbo])
        glDeleteBuffers(1, [self.alpha_vbo])


# ------------------------------------------------------- mesh builders
def make_box(w=1.0, h=1.0, d=1.0):
    """Unit-ish box centred on the origin, with per-face normals and UVs."""
    x, y, z = w / 2.0, h / 2.0, d / 2.0
    faces = [
        # (normal, four corners ccw)
        ((0, 0, 1), [(-x, -y, z), (x, -y, z), (x, y, z), (-x, y, z)]),
        ((0, 0, -1), [(x, -y, -z), (-x, -y, -z), (-x, y, -z), (x, y, -z)]),
        ((1, 0, 0), [(x, -y, z), (x, -y, -z), (x, y, -z), (x, y, z)]),
        ((-1, 0, 0), [(-x, -y, -z), (-x, -y, z), (-x, y, z), (-x, y, -z)]),
        ((0, 1, 0), [(-x, y, z), (x, y, z), (x, y, -z), (-x, y, -z)]),
        ((0, -1, 0), [(-x, -y, -z), (x, -y, -z), (x, -y, z), (-x, -y, z)]),
    ]
    verts, idx = [], []
    uv = [(0, 0), (1, 0), (1, 1), (0, 1)]
    for n, corners in faces:
        base = len(verts)
        for c, t in zip(corners, uv):
            verts.append([*c, *n, *t])
        idx += [base, base + 1, base + 2, base, base + 2, base + 3]
    return verts, idx


def make_sphere(radius=0.5, segs=18, rings=12):
    verts, idx = [], []
    for r in range(rings + 1):
        v = r / rings
        phi = v * np.pi
        for s in range(segs + 1):
            u = s / segs
            theta = u * 2.0 * np.pi
            nx = np.sin(phi) * np.cos(theta)
            ny = np.cos(phi)
            nz = np.sin(phi) * np.sin(theta)
            verts.append([nx * radius, ny * radius, nz * radius, nx, ny, nz, u, 1.0 - v])
    for r in range(rings):
        for s in range(segs):
            a = r * (segs + 1) + s
            b = a + segs + 1
            idx += [a, b, a + 1, a + 1, b, b + 1]
    return verts, idx


def make_cylinder(radius=0.5, height=1.0, segs=16):
    verts, idx = [], []
    hy = height / 2.0
    for s in range(segs + 1):
        u = s / segs
        ang = u * 2.0 * np.pi
        cx, cz = np.cos(ang), np.sin(ang)
        verts.append([cx * radius, -hy, cz * radius, cx, 0, cz, u, 0.0])
        verts.append([cx * radius, hy, cz * radius, cx, 0, cz, u, 1.0])
    for s in range(segs):
        a = s * 2
        idx += [a, a + 1, a + 2, a + 1, a + 3, a + 2]

    for sign, ny in ((1, hy), (-1, -hy)):
        centre = len(verts)
        verts.append([0, ny, 0, 0, sign, 0, 0.5, 0.5])
        start = len(verts)
        for s in range(segs + 1):
            ang = (s / segs) * 2.0 * np.pi
            cx, cz = np.cos(ang), np.sin(ang)
            verts.append([cx * radius, ny, cz * radius, 0, sign, 0,
                          cx * 0.5 + 0.5, cz * 0.5 + 0.5])
        for s in range(segs):
            if sign > 0:
                idx += [centre, start + s, start + s + 1]
            else:
                idx += [centre, start + s + 1, start + s]
    return verts, idx


def make_capsule(radius_top=0.5, radius_bottom=0.5, height=1.0, segs=16,
                 cap_rings=5, round_top=True, round_bottom=True,
                 normalise_height=True):
    """A tapered capsule: a cone-ish tube with optional rounded caps.

    This is the workhorse for realistic limbs. Real arms and legs are not
    uniform cylinders - they swell at the muscle belly and narrow at the
    joints - so being able to give a different radius at each end, with
    smooth hemispherical caps, is what stops a figure reading as a stack of
    tubes.

    The body is built as a stack of rings so the normals are smooth around
    the circumference, which catches the light like a rounded limb instead of
    a faceted pipe.
    """
    verts, idx = [], []
    hy = height / 2.0

    body_rings = 6
    ring_data = []      # (y, radius, v_coord)

    if round_bottom:
        for i in range(cap_rings, 0, -1):
            t = i / cap_rings                      # 1 at equator -> 0 at pole
            ang = math.acos(min(1.0, max(-1.0, t)))
            y = -hy - math.sin(ang) * radius_bottom
            r = radius_bottom * t
            ring_data.append((y, r, 0.0))

    for i in range(body_rings + 1):
        t = i / body_rings
        y = -hy + height * t
        r = radius_bottom + (radius_top - radius_bottom) * t
        ring_data.append((y, r, t))

    if round_top:
        for i in range(1, cap_rings + 1):
            t = i / cap_rings
            ang = math.asin(min(1.0, t))
            y = hy + math.sin(ang) * radius_top
            r = radius_top * math.cos(ang)
            ring_data.append((y, r, 1.0))

    for y, r, v in ring_data:
        for s in range(segs + 1):
            u = s / segs
            a = u * 2.0 * math.pi
            cx, cz = math.cos(a), math.sin(a)
            # normal points outward from the axis, tilted by the taper
            nx, nz = cx, cz
            verts.append([cx * r, y, cz * r, nx, 0.0, nz, u, v])

    rows = len(ring_data)
    for row in range(rows - 1):
        for s in range(segs):
            a = row * (segs + 1) + s
            b = a + segs + 1
            idx += [a, b, a + 1, a + 1, b, b + 1]

    # flat caps when not rounded, so the shape is watertight
    if not round_bottom:
        c = len(verts)
        verts.append([0, -hy, 0, 0, -1, 0, 0.5, 0.5])
        start = len(verts)
        for s in range(segs + 1):
            a = (s / segs) * 2.0 * math.pi
            cx, cz = math.cos(a), math.sin(a)
            verts.append([cx * radius_bottom, -hy, cz * radius_bottom,
                          0, -1, 0, cx * 0.5 + 0.5, cz * 0.5 + 0.5])
        for s in range(segs):
            idx += [c, start + s + 1, start + s]
    if not round_top:
        c = len(verts)
        verts.append([0, hy, 0, 0, 1, 0, 0.5, 0.5])
        start = len(verts)
        for s in range(segs + 1):
            a = (s / segs) * 2.0 * math.pi
            cx, cz = math.cos(a), math.sin(a)
            verts.append([cx * radius_top, hy, cz * radius_top,
                          0, 1, 0, cx * 0.5 + 0.5, cz * 0.5 + 0.5])
        for s in range(segs):
            idx += [c, start + s, start + s + 1]

    if normalise_height:
        # Rounded caps stick out past +-height/2, so the raw shape is taller
        # than the `height` asked for. Rescale to a true unit capsule
        # (-0.5..0.5 in Y) so a matrix that scales by L really does produce a
        # limb L long - otherwise every bone renders roughly double length.
        ys = [v[1] for v in verts]
        lo, hi = min(ys), max(ys)
        span = hi - lo
        if span > 1e-9:
            k = height / span
            mid = (hi + lo) * 0.5
            for v in verts:
                v[1] = (v[1] - mid) * k

    return verts, idx


def make_rounded_box(w=1.0, h=1.0, d=1.0, segs=12, rings=8, round_amt=0.62):
    """A box whose corners are rounded by blending toward an ellipsoid.

    Used for the torso and pelvis. A hard cube reads as a crate; blending it
    toward an ellipsoid keeps the broad-shouldered silhouette while giving the
    soft, organic corners a ribcage actually has.
    """
    verts, idx = [], []
    for r in range(rings + 1):
        v = r / rings
        phi = v * math.pi
        sp, cp = math.sin(phi), math.cos(phi)
        for s in range(segs + 1):
            u = s / segs
            th = u * 2.0 * math.pi
            st, ct = math.sin(th), math.cos(th)

            ex, ey, ez = sp * ct, cp, sp * st          # ellipsoid direction

            # superellipse-ish blend toward a box
            k = round_amt
            bx = math.copysign(abs(ex) ** k, ex) if ex else 0.0
            by = math.copysign(abs(ey) ** k, ey) if ey else 0.0
            bz = math.copysign(abs(ez) ** k, ez) if ez else 0.0
            n = max(1e-6, math.sqrt(bx * bx + by * by + bz * bz))
            bx, by, bz = bx / n, by / n, bz / n

            px, py, pz = bx * w / 2.0, by * h / 2.0, bz * d / 2.0
            nx, ny, nz = bx / (w / 2.0), by / (h / 2.0), bz / (d / 2.0)
            ln = max(1e-6, math.sqrt(nx * nx + ny * ny + nz * nz))
            verts.append([px, py, pz, nx / ln, ny / ln, nz / ln, u, 1.0 - v])

    for r in range(rings):
        for s in range(segs):
            a = r * (segs + 1) + s
            b = a + segs + 1
            idx += [a, b, a + 1, a + 1, b, b + 1]
    return verts, idx


def make_loft(sections, segs=20, cap=True):
    """Loft a single smooth surface through a stack of cross-sections.

    `sections` is a list of (y, half_width, half_depth, squareness) describing
    the body's silhouette from bottom to top. Consecutive rings are joined
    into one continuous skin.

    This is how the torso is built. Stacking separate boxes leaves visible
    seams wherever two shapes intersect - a real ribcage-to-waist-to-hip
    transition is one surface, so lofting removes the banding entirely and
    gives smooth shading across the whole trunk.

    `squareness` blends each ring between an ellipse (0) and a rounded
    rectangle (1), so shoulders can read broad and flat while the waist stays
    round.
    """
    verts, idx = [], []
    ring_pts = []

    for (y, hw, hd, sq) in sections:
        pts = []
        for s in range(segs + 1):
            u = s / segs
            a = u * 2.0 * math.pi
            ct, st = math.cos(a), math.sin(a)
            # superellipse blend: p=2 is a circle, higher p squares it off
            p = 2.0 + sq * 2.6
            cx = math.copysign(abs(ct) ** (2.0 / p), ct)
            cz = math.copysign(abs(st) ** (2.0 / p), st)
            pts.append((cx * hw, y, cz * hd))
        ring_pts.append(pts)

    # build vertices with normals estimated from neighbouring rings
    for r, pts in enumerate(ring_pts):
        r0 = ring_pts[max(0, r - 1)]
        r1 = ring_pts[min(len(ring_pts) - 1, r + 1)]
        v = r / max(1, len(ring_pts) - 1)
        for s in range(segs + 1):
            x, y, z = pts[s]
            # tangent around the ring
            sp = pts[(s + 1) % (segs + 1)]
            sm = pts[(s - 1) % (segs + 1)]
            tu = (sp[0] - sm[0], sp[1] - sm[1], sp[2] - sm[2])
            # tangent along the body
            tv = (r1[s][0] - r0[s][0], r1[s][1] - r0[s][1], r1[s][2] - r0[s][2])
            # tv x tu (not tu x tv) so the normal points OUT of the body;
            # the other order gives an inward normal and the torso renders
            # dark because it is lit from the inside.
            nx = tv[1] * tu[2] - tv[2] * tu[1]
            ny = tv[2] * tu[0] - tv[0] * tu[2]
            nz = tv[0] * tu[1] - tv[1] * tu[0]
            ln = math.sqrt(nx * nx + ny * ny + nz * nz)
            if ln < 1e-9:
                nx, ny, nz, ln = x, 0.0, z, max(1e-9, math.hypot(x, z))
            verts.append([x, y, z, nx / ln, ny / ln, nz / ln, s / segs, v])

    for r in range(len(ring_pts) - 1):
        for s in range(segs):
            a = r * (segs + 1) + s
            b = a + segs + 1
            idx += [a, b, a + 1, a + 1, b, b + 1]

    if cap:
        for ring_i, up in ((0, -1.0), (len(ring_pts) - 1, 1.0)):
            pts = ring_pts[ring_i]
            y = pts[0][1]
            c = len(verts)
            verts.append([0.0, y, 0.0, 0.0, up, 0.0, 0.5, 0.5])
            start = len(verts)
            for s in range(segs + 1):
                x, _, z = pts[s]
                verts.append([x, y, z, 0.0, up, 0.0, 0.5, 0.5])
            for s in range(segs):
                if up > 0:
                    idx += [c, start + s, start + s + 1]
                else:
                    idx += [c, start + s + 1, start + s]

    return verts, idx


def make_quad(w=1.0, h=1.0):
    x, y = w / 2.0, h / 2.0
    verts = [
        [-x, -y, 0, 0, 0, 1, 0, 1],
        [x, -y, 0, 0, 0, 1, 1, 1],
        [x, y, 0, 0, 0, 1, 1, 0],
        [-x, y, 0, 0, 0, 1, 0, 0],
    ]
    return verts, [0, 1, 2, 0, 2, 3]


# --------------------------------------------------------------- texture
def load_texture(path, mipmap=True, key_white=False, white_cutoff=232):
    """Upload a pygame-loadable image as a 2D texture.

    key_white: treat near-white pixels as transparent. The face art is black
    line work on a solid white page, so without this the head would wear an
    opaque white square instead of just the drawn features.
    """
    import pygame
    surf = pygame.image.load(str(path)).convert_alpha()
    return load_texture_surface(surf, mipmap=mipmap, key_white=key_white,
                                white_cutoff=white_cutoff)


def load_texture_surface(surf, mipmap=True, key_white=False,
                         white_cutoff=232):
    """Upload an existing pygame Surface as a GL texture."""
    import pygame
    surf = surf.convert_alpha()
    w, h = surf.get_size()

    if key_white:
        import numpy as _np
        rgb = pygame.surfarray.pixels3d(surf).astype(_np.int16)
        alpha = pygame.surfarray.pixels_alpha(surf)
        # ink -> opaque, paper -> clear, with a soft edge so it anti-aliases
        lum = rgb.max(axis=2)
        a = _np.clip((white_cutoff - lum) * (255.0 / 90.0), 0, 255)
        alpha[:, :] = a.astype(_np.uint8)
        del rgb, alpha

    # NOTE: flipped=False. make_quad already supplies V with 1 at the bottom,
    # so flipping here as well would invert the image a second time and the
    # face would render upside-down.
    data = pygame.image.tostring(surf, "RGBA", False)

    tex = glGenTextures(1)
    glBindTexture(GL_TEXTURE_2D, tex)
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, w, h, 0, GL_RGBA, GL_UNSIGNED_BYTE, data)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
    if mipmap:
        glGenerateMipmap(GL_TEXTURE_2D)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER,
                        GL_LINEAR_MIPMAP_LINEAR)
    else:
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
    return tex


class Renderer:
    """Owns the shader program and draws meshes."""

    def __init__(self, quality=1):
        self.prog = build_program()
        self.quality = quality
        self.u = {n: glGetUniformLocation(self.prog, n) for n in (
            "uModel", "uViewProj", "uColor", "uCamPos",
            "uTex", "uUseTex", "uQuality", "uUnlit", "uAlpha",
            "uInstanced", "uNight")}

        glEnable(GL_DEPTH_TEST)
        glEnable(GL_CULL_FACE)
        glCullFace(GL_BACK)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        self._bound_vao = None
        self._bound_texture = None
        self._use_texture = None
        self._last_colour = None
        self._last_unlit = None
        self._last_alpha = None
        self._batch = None
        self._depth_mask = True
        self._night = None

    def begin(self, view, proj, cam_pos, quality=None, night=False):
        if quality is not None:
            self.quality = quality
        glUseProgram(self.prog)
        # Overlay/icon passes may have changed global GL bindings since the
        # previous frame. Reset knowledge, then cache redundant state calls
        # for the thousands of small humanoid parts drawn in this frame.
        self._bound_vao = self._bound_texture = None
        self._use_texture = self._last_colour = None
        self._last_unlit = self._last_alpha = None
        # a previous frame may have left the depth mask off behind glass
        if not self._depth_mask:
            glDepthMask(GL_TRUE)
            self._depth_mask = True
        glActiveTexture(GL_TEXTURE0)
        # Fold view and projection on the CPU once per frame instead of
        # multiplying both matrices for every vertex of every NPC part.
        view_proj = np.asarray(proj @ view, dtype=np.float32)
        glUniformMatrix4fv(self.u["uViewProj"], 1, GL_TRUE, view_proj)
        glUniform3f(self.u["uCamPos"], *[float(c) for c in cam_pos])
        glUniform1i(self.u["uQuality"], int(self.quality))
        glUniform1i(self.u["uTex"], 0)
        glUniform1i(self.u["uInstanced"], 0)
        night_v = 1.0 if night else 0.0
        if night_v != self._night:
            glUniform1f(self.u["uNight"], night_v)
            self._night = night_v

    def start_batch(self):
        """Collect compatible opaque draws for one instanced GPU call."""
        self._batch = {}

    def flush_batch(self):
        batches, self._batch = self._batch or {}, None
        for (mesh, texture, unlit, alpha), entries in batches.items():
            n = len(entries)
            if n == 1:
                model, colour = entries[0]
                self.draw(mesh, model, colour, texture, unlit, alpha)
                continue
            records = np.empty((n, 19), dtype=np.float32)
            for i, (model, colour) in enumerate(entries):
                # Attributes are columns; our readable NumPy matrices are rows.
                records[i, :16] = np.asarray(model, np.float32).T.ravel()
                records[i, 16:19] = colour
            if mesh.vao != self._bound_vao:
                glBindVertexArray(mesh.vao); self._bound_vao = mesh.vao
            glBindBuffer(GL_ARRAY_BUFFER, mesh.instance_vbo)
            glBufferData(GL_ARRAY_BUFFER, records.nbytes, records, GL_STREAM_DRAW)
            use_texture = texture is not None
            if use_texture != self._use_texture:
                glUniform1i(self.u["uUseTex"], 1 if use_texture else 0)
                self._use_texture = use_texture
            if use_texture and texture != self._bound_texture:
                glBindTexture(GL_TEXTURE_2D, texture); self._bound_texture = texture
            unlit_i = 1 if unlit else 0
            if unlit_i != self._last_unlit:
                glUniform1i(self.u["uUnlit"], unlit_i); self._last_unlit = unlit_i
            if alpha != self._last_alpha:
                glUniform1f(self.u["uAlpha"], alpha); self._last_alpha = alpha
            glUniform1i(self.u["uInstanced"], 1)
            glDrawElementsInstanced(GL_TRIANGLES, mesh.count, GL_UNSIGNED_INT,
                                    None, n)
            glUniform1i(self.u["uInstanced"], 0)

    def draw(self, mesh, model, colour=(1, 1, 1), texture=None,
             unlit=False, alpha=1.0):
        if self._batch is not None and float(alpha) >= 0.999:
            key = (mesh, texture, bool(unlit), float(alpha))
            self._batch.setdefault(key, []).append(
                (np.asarray(model, np.float32), tuple(float(c) for c in colour)))
            return
        glUniform1i(self.u["uInstanced"], 0)
        glUniformMatrix4fv(self.u["uModel"], 1, GL_TRUE, model)

        colour = tuple(float(c) for c in colour)
        if colour != self._last_colour:
            glUniform3f(self.u["uColor"], *colour)
            self._last_colour = colour
        unlit_i = 1 if unlit else 0
        if unlit_i != self._last_unlit:
            glUniform1i(self.u["uUnlit"], unlit_i)
            self._last_unlit = unlit_i
        alpha = float(alpha)
        if alpha != self._last_alpha:
            glUniform1f(self.u["uAlpha"], alpha)
            self._last_alpha = alpha

        use_texture = texture is not None
        if use_texture != self._use_texture:
            glUniform1i(self.u["uUseTex"], 1 if use_texture else 0)
            self._use_texture = use_texture
        if use_texture and texture != self._bound_texture:
            glBindTexture(GL_TEXTURE_2D, texture)
            self._bound_texture = texture
        # Translucent parts must not write depth, or the driver sitting
        # behind the windscreen would be punched out of the world by the
        # glass in front of him. They still TEST depth, so a window behind
        # an opaque panel is correctly hidden.
        want_mask = alpha >= 0.999
        if want_mask != self._depth_mask:
            glDepthMask(GL_TRUE if want_mask else GL_FALSE)
            self._depth_mask = want_mask

        if mesh.vao != self._bound_vao:
            glBindVertexArray(mesh.vao)
            self._bound_vao = mesh.vao
        glDrawElements(GL_TRIANGLES, mesh.count, GL_UNSIGNED_INT, None)
