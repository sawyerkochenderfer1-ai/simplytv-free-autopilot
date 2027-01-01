"""Current -03 expressive face rig.

Separated from the archived `face.py` profiles so Legacy v2/v3 remain
unchanged. The new Current profile layers charcoal moving eyelids and a
wider eye-aperture control onto the age-specific -02 proportions.
"""

from .face import AgeFaceRig, EYELID_DARK


class ExpressiveAgeFaceRig(AgeFaceRig):
    """-03 Current face: expressive eye shape and dark-gray lids."""

    def __init__(self, head_w=0.26, head_h=0.29, head_d=0.26, age="adult"):
        super().__init__(head_w, head_h, head_d, age=age, version="current")
        self.expressive_eyes = True
        self.lid_color = EYELID_DARK
