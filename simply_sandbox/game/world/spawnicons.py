"""Build the spawn-menu pictures once at load time.

Prop thumbnails and NPC portraits use the item's REAL geometry - the same
`propmodels` part list the world builds, or the actual humanoid rig - drawn
from a three-quarter view into an off-screen buffer and kept as a pygame
surface. NPC tiles are rendered 3D bust portraits, not flat 2D illustrations.

WHY IT IS DONE OFFSCREEN AND ONCE
---------------------------------
The spawn menu is drawn onto the HUD overlay, which is a plain 2D pygame
surface uploaded as a texture. There is no way to put live 3D into it. So the
3D pass happens up front, into an FBO, and `glReadPixels` brings each result
back as pixels that the 2D menu can simply blit.

Doing it once matters: an FBO round-trip for every spawn item is far too
expensive to repeat per frame, but as a one-off at sandbox construction it
costs a few hundred milliseconds and then nothing.

Alpha comes from a colour-key rather than a real alpha channel. The scene is
cleared to a colour that never appears in the models, and any pixel still
holding it afterwards is made transparent, so icons sit on the panel without
a visible tile behind them.
"""

import numpy as np
from OpenGL.GL import *

from . import mathutil as m
from . import props as propmodels

# Cleared background for icon renders. Chosen to be a colour no model uses,
# so it can be keyed out to transparency afterwards.
_KEY = (1.0, 0.0, 1.0)
_KEY8 = (255, 0, 255)

NPC_PORTRAITS = {"human", "jerk", "police", "weirdo"}



class IconBaker:
    """Bakes one small RGBA surface per spawnable item."""

    def __init__(self, sandbox, size=96):
        self.sb = sandbox
        self.size = size
        self.icons = {}
        self._fbo = None
        self._tex = None
        self._dep = None

    # ------------------------------------------------------------------ #
    def _make_target(self):
        s = self.size
        self._fbo = glGenFramebuffers(1)
        glBindFramebuffer(GL_FRAMEBUFFER, self._fbo)

        self._tex = glGenTextures(1)
        glBindTexture(GL_TEXTURE_2D, self._tex)
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGB8, s, s, 0, GL_RGB,
                     GL_UNSIGNED_BYTE, None)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
                               GL_TEXTURE_2D, self._tex, 0)

        self._dep = glGenRenderbuffers(1)
        glBindRenderbuffer(GL_RENDERBUFFER, self._dep)
        glRenderbufferStorage(GL_RENDERBUFFER, GL_DEPTH_COMPONENT24, s, s)
        glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT,
                                  GL_RENDERBUFFER, self._dep)

        ok = glCheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE
        glBindFramebuffer(GL_FRAMEBUFFER, 0)
        return ok

    def _destroy_target(self):
        try:
            if self._fbo is not None:
                glDeleteFramebuffers(1, [self._fbo])
            if self._tex is not None:
                glDeleteTextures([self._tex])
            if self._dep is not None:
                glDeleteRenderbuffers(1, [self._dep])
        except Exception:
            pass
        self._fbo = self._tex = self._dep = None

    # ------------------------------------------------------------------ #
    def _grab(self):
        """Read the target back as an RGBA surface with the key removed."""
        import pygame
        s = self.size
        raw = glReadPixels(0, 0, s, s, GL_RGB, GL_UNSIGNED_BYTE)
        arr = np.frombuffer(raw, np.uint8).reshape(s, s, 3)[::-1]

        surf = pygame.Surface((s, s), pygame.SRCALPHA)
        pygame.surfarray.blit_array(
            surf, np.ascontiguousarray(arr.swapaxes(0, 1)))

        # colour-key to alpha, with a tolerance so filtered edges go too
        d = np.abs(arr.astype(np.int16) - np.array(_KEY8, np.int16)).sum(2)
        alpha = np.where(d < 90, 0, 255).astype(np.uint8)
        np.copyto(pygame.surfarray.pixels_alpha(surf),
                  np.ascontiguousarray(alpha.swapaxes(0, 1)))
        return surf

    def _camera(self, radius, centre):
        """A three-quarter view framed on a sphere of `radius`."""
        fov = 30.0
        dist = radius / max(0.15, np.tan(np.radians(fov * 0.5))) * 1.16
        eye = np.array(centre, np.float32) + \
            np.array([0.62, 0.52, 0.86], np.float32) * dist
        proj = m.perspective(fov, 1.0, 0.02, dist * 4.0 + 8.0)
        view = m.look_at(eye, np.array(centre, np.float32))
        return eye, view, proj

    # ------------------------------------------------------------------ #
    def bake_all(self, items, prop_defs):
        """Render every item. Safe to fail: a missing icon just draws blank."""
        if not self._make_target():
            self._destroy_target()
            return self.icons

        sb = self.sb
        prev_vp = glGetIntegerv(GL_VIEWPORT)
        glBindFramebuffer(GL_FRAMEBUFFER, self._fbo)
        glViewport(0, 0, self.size, self.size)

        try:
            for key, label, cat in items:
                glClearColor(*_KEY, 1.0)
                glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
                glEnable(GL_DEPTH_TEST)
                try:
                    if key in NPC_PORTRAITS:
                        self._draw_human_icon(
                            angry=(key == "jerk"),
                            police=(key == "police"),
                            weirdo=(key == "weirdo"),
                            age="adult", portrait=True)
                    else:
                        self._draw_prop_icon(key, prop_defs)
                    self.icons[key] = self._grab()
                except Exception:
                    import os
                    if os.environ.get("ICON_DEBUG"):
                        import traceback
                        traceback.print_exc()
                    continue
        finally:
            glBindFramebuffer(GL_FRAMEBUFFER, 0)
            glViewport(*prev_vp)
            self._destroy_target()

        return self.icons

    # ------------------------------------------------------------------ #
    def _draw_prop_icon(self, kind, prop_defs):
        sb = self.sb
        size, colour, mesh_name = prop_defs[kind]
        size = tuple(float(v) for v in size)
        radius = 0.5 * float(np.linalg.norm(np.array(size, np.float32)))
        centre = (0.0, size[1] * 0.5, 0.0)
        eye, view, proj = self._camera(radius, centre)
        sb.renderer.begin(view, proj, eye, quality=sb.settings.quality)

        parts = sb._prop_parts(kind, size)
        if parts is None:
            model = m.translate(centre) @ m.scale(size)
            sb.renderer.draw(sb.meshes.get(mesh_name, sb.meshes["box"]),
                             model, colour)
            return
        for mesh_key, local, col, tex_key in parts:
            tex = sb.textures.get(tex_key) if tex_key else None
            sb.renderer.draw(sb.meshes.get(mesh_key, sb.meshes["box"]),
                             local, col, texture=tex)

    def _draw_human_icon(self, angry=False, police=False, age="adult",
                         weirdo=False, portrait=False):
        """Render an actual NPC rig into a tight, three-quarter portrait.

        These are not sprites: the same body rig, face geometry, uniform and
        cone used in the world are drawn through the icon FBO. The Jerk keeps
        the Human body and differs in expression, as it does in gameplay.
        """
        from .entities import Human
        from .humanoid import idle_pose
        from . import face as facemod

        sb = self.sb
        use_legacy_rig = getattr(sb.settings, "npc_rig", "current") == "legacy_v1"
        rig_bank = (sb.legacy_v1_rigs if use_legacy_rig else sb.rigs)
        rig = rig_bank.get(age, rig_bank[Human.AGE_ADULT])

        face_style = ("legacy_v1" if use_legacy_rig else
                      getattr(sb.settings, "face_style", "current"))
        face_bank_name = {
            "legacy_v2": "legacy_face_rigs",
            "legacy_v3": "v3_face_rigs",
        }.get(face_style, "face_rigs")
        face_bank = getattr(sb, face_bank_name, sb.face_rigs)
        face_rig = face_bank.get(age, sb.face_rig)

        adult_h = getattr(Human, "HEIGHT", 1.8)
        height = Human.AGES.get(age, {}).get("height", adult_h)
        if portrait:
            centre = (0.0, height * 0.77, 0.0)
            radius = height * 0.235
        else:
            frame_h = height * 0.45 + adult_h * 0.55
            radius = frame_h * 0.52
            centre = (0.0, height * 0.50, 0.0)
        eye, view, proj = self._camera(radius, centre)
        sb.renderer.begin(view, proj, eye, quality=sb.settings.quality)

        pose = idle_pose(0.6)
        # turn to meet the three-quarter camera so the face is visible
        root = m.rotate_y(38.0)
        from .sandbox import SKIN

        class _Stub:
            is_police = True
            has_gun = False
            muzzle_flash = 0.0
            yaw = 0.0

        palette = sb._uniform_palette(_Stub()) if police else None
        parts = rig.build(root, pose, detail=2)
        regions = getattr(rig, "regions", None)
        for i, (mesh_key, mat, tone) in enumerate(parts):
            base = SKIN
            if palette is not None and regions is not None and i < len(regions):
                base = palette.get(regions[i], SKIN)
            col = base if tone == 1.0 else tuple(c * tone for c in base)
            sb.renderer.draw(sb.meshes.get(mesh_key, sb.meshes["sphere"]),
                             mat, col)

        params = facemod.FacePose()
        if weirdo:
            # A fixed seed, so the menu icon is stable between launches -
            # picked because it rolls a face that reads clearly at 96px
            # and a cone, which is what advertises the character.
            from . import weirdo as weirdomod
            ICON_SEED = 5
            weirdomod.apply_face(params, ICON_SEED, 0.0)
        if angry:
            # the same shape Jerk._animate_face holds: hard V brows, a mouth
            # that is all but straight with the faintest smug upturn
            params.brow_tilt_l = 42.0
            params.brow_tilt_r = 42.0
            params.brow_raise_l = -0.06
            params.brow_raise_r = -0.06
            params.pupil_scale = 0.82
            params.mouth_smile = 0.06
            params.mouth_width = 1.04
        prev_rig, sb.rig = sb.rig, rig
        if weirdo:
            from . import weirdo as weirdomod
            from . import props as propmodels
            head_size = getattr(rig, "HEAD_S", getattr(rig, "HEAD_R", 0.13) * 2.0)
            hat = weirdomod.cone_hat_matrix(rig.head_matrix, head_size, 5)
            for mk, local, colour, tex_key in propmodels.build_cone(
                    (1.0, 1.0, 1.0)):
                tex = sb.textures.get(tex_key) if tex_key else None
                sb.renderer.draw(sb.meshes.get(mk, sb.meshes["box"]),
                                 hat @ local, colour, texture=tex)
        if police:
            # The uniform reads off the joints the rig just published.
            sb._draw_uniform(_Stub())
        sb.rig = prev_rig

        if face_style == "legacy_v1":
            prev_rig, sb.rig = sb.rig, rig
            sb._draw_static_face(rig.head_matrix)
            sb.rig = prev_rig
            return

        strokes = None
        if weirdo:
            from . import weirdo as weirdomod
            ov = weirdomod.face_overrides(5, 0.0)
            if ov:
                prev_face, sb.face_rig = sb.face_rig, face_rig
                strokes = sb._face_strokes_per_eye(rig.head_matrix,
                                                   params, ov)
                sb.face_rig = prev_face
        if strokes is None:
            strokes = face_rig.build(rig.head_matrix, params, 2)
        for mesh_key, mat, col in strokes:
            sb.renderer.draw(sb.meshes[mesh_key], mat, col, unlit=True)
