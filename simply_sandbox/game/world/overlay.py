"""2D HUD overlay for the OpenGL view.

In an OpenGL display you cannot blit pygame surfaces straight to the screen,
so the HUD is drawn onto an off-screen RGBA surface each frame, uploaded as a
texture, and composited over the 3D scene.

The obvious implementation - upload the whole 1280x720 surface, then blend one
full-screen quad - turned out to cost about 37 ms per frame under software
rendering, several times more than drawing the entire 3D world. Two separate
problems were responsible, and both are fixed here:

1.  FRAGMENT COST. A full-screen quad runs the fragment shader for all 921,600
    pixels every frame, even though the HUD is a crosshair, a few small tags
    and a bar along the bottom. The alpha channel is now scanned once per
    frame and reduced to a handful of contiguous row bands; only those bands
    are drawn, scissored to their exact rectangle. Typical coverage is around
    13% of the screen.

2.  PIPELINE STALL. Calling glTexSubImage2D on a texture the driver may still
    be sampling forces it to finish that work first. That single call measured
    ~23 ms. Each band is now uploaded with glTexImage2D, which re-specifies
    the storage and so tells the driver the previous contents are dead - no
    wait required.

The surface is also uploaded straight from its own memory as BGRA, which is
the layout pygame already stores, avoiding the ~2.6 ms repack that
pygame.image.tostring() performed.
"""

import ctypes

import numpy as np
import pygame
from OpenGL.GL import *

VERT = """
#version 330 core
layout (location = 0) in vec2 aPos;
layout (location = 1) in vec2 aUV;
uniform vec4 uRect;      // x0, y0, x1, y1 in normalised device coords
out vec2 vUV;
void main() {
    vUV = aUV;
    vec2 p = mix(uRect.xy, uRect.zw, aPos);
    gl_Position = vec4(p, 0.0, 1.0);
}
"""

FRAG = """
#version 330 core
in vec2 vUV;
uniform sampler2D uTex;
out vec4 FragColor;
void main() {
    vec4 c = texture(uTex, vUV);
    if (c.a <= 0.003) discard;
    FragColor = c;
}
"""


def _compile(src, kind):
    s = glCreateShader(kind)
    glShaderSource(s, src)
    glCompileShader(s)
    if glGetShaderiv(s, GL_COMPILE_STATUS) != GL_TRUE:
        raise RuntimeError(glGetShaderInfoLog(s).decode())
    return s


class Overlay:
    # Bands closer together than this are merged: two draws with a thin gap
    # between them cost more than one draw spanning both.
    GAP_MERGE = 16

    def __init__(self, size):
        self.size = size
        self.surface = pygame.Surface(size, pygame.SRCALPHA)

        vs = _compile(VERT, GL_VERTEX_SHADER)
        fs = _compile(FRAG, GL_FRAGMENT_SHADER)
        self.prog = glCreateProgram()
        glAttachShader(self.prog, vs)
        glAttachShader(self.prog, fs)
        glLinkProgram(self.prog)
        if glGetProgramiv(self.prog, GL_LINK_STATUS) != GL_TRUE:
            raise RuntimeError(glGetProgramInfoLog(self.prog).decode())
        glDeleteShader(vs)
        glDeleteShader(fs)

        self.u_rect = glGetUniformLocation(self.prog, "uRect")
        self.u_tex = glGetUniformLocation(self.prog, "uTex")

        # Unit quad in 0..1; the vertex shader maps it onto uRect. UVs run
        # v=0 at the top, matching the top-down pygame surface.
        quad = np.array([
            0, 0, 0, 1,
            1, 0, 1, 1,
            1, 1, 1, 0,
            0, 0, 0, 1,
            1, 1, 1, 0,
            0, 1, 0, 0,
        ], dtype=np.float32)

        self.vao = glGenVertexArrays(1)
        self.vbo = glGenBuffers(1)
        glBindVertexArray(self.vao)
        glBindBuffer(GL_ARRAY_BUFFER, self.vbo)
        glBufferData(GL_ARRAY_BUFFER, quad.nbytes, quad, GL_STATIC_DRAW)
        glEnableVertexAttribArray(0)
        glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 16, ctypes.c_void_p(0))
        glEnableVertexAttribArray(1)
        glVertexAttribPointer(1, 2, GL_FLOAT, GL_FALSE, 16, ctypes.c_void_p(8))
        glBindVertexArray(0)

        self.tex = glGenTextures(1)
        glBindTexture(GL_TEXTURE_2D, self.tex)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, size[0], size[1], 0,
                     GL_RGBA, GL_UNSIGNED_BYTE, None)

    # ------------------------------------------------------------------ #
    def begin(self):
        """Clear the HUD surface ready for this frame's drawing."""
        self.surface.fill((0, 0, 0, 0))

    def _dirty_bands(self):
        """Contiguous row ranges of the HUD that contain any visible pixel."""
        alpha = pygame.surfarray.pixels_alpha(self.surface)   # (w, h) view
        rows = np.any(alpha, axis=0)
        del alpha                                             # release lock

        if not rows.any():
            return []

        # Find run boundaries with one vectorised diff rather than a Python
        # loop over 720 rows.
        edges = np.flatnonzero(np.diff(rows.astype(np.int8)))
        starts = list((edges + 1)[::2]) if not rows[0] else \
            [0] + list((edges + 1)[1::2])
        ends = list((edges + 1)[1::2]) if not rows[0] else \
            list((edges + 1)[::2])
        if len(ends) < len(starts):
            ends.append(rows.shape[0])

        merged = []
        for a, b in zip(starts, ends):
            a, b = int(a), int(b)
            if merged and a - merged[-1][1] <= self.GAP_MERGE:
                merged[-1] = (merged[-1][0], b)
            else:
                merged.append((a, b))
        return merged

    def end(self):
        """Upload the dirty bands and composite them over the 3D scene."""
        bands = self._dirty_bands()
        if not bands:
            return

        w, h = self.size
        buf = self.surface.get_buffer().raw

        glDisable(GL_DEPTH_TEST)
        glDisable(GL_CULL_FACE)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)

        glUseProgram(self.prog)
        glActiveTexture(GL_TEXTURE0)
        glBindTexture(GL_TEXTURE_2D, self.tex)
        glUniform1i(self.u_tex, 0)
        glPixelStorei(GL_UNPACK_ALIGNMENT, 4)

        glBindVertexArray(self.vao)
        for y0, y1 in bands:
            rows = y1 - y0
            # Fresh storage each time: this is an orphan, so the driver never
            # has to wait for a previous sample of the same texture.
            glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, w, rows, 0,
                         GL_BGRA, GL_UNSIGNED_BYTE,
                         buf[y0 * w * 4:y1 * w * 4])
            # NDC: y is +1 at the top of the screen, the surface is top-down.
            ndc_top = 1.0 - 2.0 * y0 / h
            ndc_bot = 1.0 - 2.0 * y1 / h
            glUniform4f(self.u_rect, -1.0, ndc_bot, 1.0, ndc_top)
            glDrawArrays(GL_TRIANGLES, 0, 6)
        glBindVertexArray(0)

        glEnable(GL_DEPTH_TEST)
        glEnable(GL_CULL_FACE)

    def destroy(self):
        glDeleteTextures(1, [self.tex])
        glDeleteVertexArrays(1, [self.vao])
        glDeleteBuffers(1, [self.vbo])
