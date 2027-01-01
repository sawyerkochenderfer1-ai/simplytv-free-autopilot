"""3D world package.

Compatibility shim for PyOpenGL
-------------------------------
PyOpenGL keeps per-context bookkeeping (so it can free client-side arrays when
a context dies). To do that it calls platform.GetCurrentContext().

Pygame/SDL owns the GL context here. On some driver/platform combinations -
software Mesa, SDL's offscreen/dummy video drivers, and a few Windows setups -
PyOpenGL cannot see SDL's context and GetCurrentContext() returns 0, so any
call that records context data (glVertexAttribPointer, for example) dies with:

    OpenGL.error.Error: Attempt to retrieve context when no valid context

We create exactly one context and keep it for the lifetime of the sandbox, so
the identity of that context is irrelevant to us. Substituting a stable
non-zero id keeps PyOpenGL's bookkeeping happy without changing behaviour.

On systems where PyOpenGL *can* see the context this is a no-op: the real id
is used and only the failure case is patched.

This must run before OpenGL.GL is first imported, which is why it lives in the
package __init__ - it executes before any module inside the package.
"""

import OpenGL.contextdata as _contextdata

_FALLBACK_CONTEXT_ID = 1


def _get_context(context=None):
    if context is None:
        try:
            context = _contextdata.platform.GetCurrentContext()
        except Exception:
            context = None
        if not context:
            context = _FALLBACK_CONTEXT_ID
    return context


_contextdata.getContext = _get_context
