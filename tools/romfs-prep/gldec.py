#!/usr/bin/env python3
"""gldec.py: decodes block-compressed texture data with the machine's OpenGL (Mesa),
through EGL without a window. Used for BC6H and BC7, whose decoders are long.

    dec = Decoder()
    rgba = dec.decode(blocks_bytes, w, h, "bc7")       # (h, w, 4) uint8
    rgb = dec.decode(blocks_bytes, w, h, "bc6h")       # (h, w, 3) float32
"""
import ctypes
import ctypes.util
import sys

import numpy as np

EGL_NONE = 0x3038
EGL_OPENGL_API = 0x30A2
EGL_OPENGL_BIT = 0x0008
EGL_RENDERABLE_TYPE = 0x3040
EGL_SURFACE_TYPE = 0x3033
EGL_PBUFFER_BIT = 0x0001
EGL_WIDTH, EGL_HEIGHT = 0x3057, 0x3056
EGL_PLATFORM_SURFACELESS_MESA = 0x31DD
GL_TEXTURE_2D = 0x0DE1
GL_RGBA, GL_RGB = 0x1908, 0x1907
GL_UNSIGNED_BYTE, GL_FLOAT = 0x1401, 0x1406
GL_PACK_ALIGNMENT, GL_UNPACK_ALIGNMENT = 0x0D05, 0x0CF5
GL_VENDOR, GL_RENDERER, GL_VERSION = 0x1F00, 0x1F01, 0x1F02
FORMATS = {
    "bc7": (0x8E8C, GL_RGBA, GL_UNSIGNED_BYTE, 4, np.uint8, 16),        # RGBA_BPTC_UNORM
    "bc7_srgb": (0x8E8D, GL_RGBA, GL_UNSIGNED_BYTE, 4, np.uint8, 16),   # SRGB_ALPHA_BPTC_UNORM
    "bc6h": (0x8E8F, GL_RGB, GL_FLOAT, 3, np.float32, 16),              # RGB_BPTC_UNSIGNED_FLOAT
    "bc6h_s": (0x8E8E, GL_RGB, GL_FLOAT, 3, np.float32, 16),            # RGB_BPTC_SIGNED_FLOAT
    "bc1": (0x83F1, GL_RGBA, GL_UNSIGNED_BYTE, 4, np.uint8, 8),         # RGBA_S3TC_DXT1
    "bc3": (0x83F3, GL_RGBA, GL_UNSIGNED_BYTE, 4, np.uint8, 16),        # RGBA_S3TC_DXT5
    "bc4": (0x8DBB, GL_RGBA, GL_UNSIGNED_BYTE, 4, np.uint8, 8),         # RED_RGTC1
    "bc5": (0x8DBD, GL_RGBA, GL_UNSIGNED_BYTE, 4, np.uint8, 16),        # RG_RGTC2
}


class Decoder:
    def __init__(self):
        egl = ctypes.CDLL(ctypes.util.find_library("EGL") or "libEGL.so.1")
        self.egl = egl
        egl.eglGetDisplay.restype = ctypes.c_void_p
        egl.eglGetDisplay.argtypes = [ctypes.c_void_p]
        egl.eglCreateContext.restype = ctypes.c_void_p
        egl.eglCreateContext.argtypes = [ctypes.c_void_p] * 3 + [ctypes.c_void_p]
        egl.eglCreatePbufferSurface.restype = ctypes.c_void_p
        egl.eglCreatePbufferSurface.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        egl.eglMakeCurrent.argtypes = [ctypes.c_void_p] * 4
        egl.eglInitialize.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        egl.eglChooseConfig.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                                        ctypes.c_void_p]
        dpy = None
        try:
            egl.eglGetPlatformDisplay.restype = ctypes.c_void_p
            egl.eglGetPlatformDisplay.argtypes = [ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
            dpy = egl.eglGetPlatformDisplay(EGL_PLATFORM_SURFACELESS_MESA, None, None)
        except AttributeError:
            pass
        if not dpy:
            dpy = egl.eglGetDisplay(None)
        if not dpy or not egl.eglInitialize(dpy, None, None):
            raise RuntimeError("EGL: no display")
        if not egl.eglBindAPI(EGL_OPENGL_API):
            raise RuntimeError("EGL: no desktop OpenGL")
        cfg = ctypes.c_void_p()
        n = ctypes.c_int()
        att = (ctypes.c_int * 5)(EGL_RENDERABLE_TYPE, EGL_OPENGL_BIT, EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_NONE)
        surf = None
        if egl.eglChooseConfig(dpy, att, ctypes.byref(cfg), 1, ctypes.byref(n)) and n.value:
            patt = (ctypes.c_int * 5)(EGL_WIDTH, 16, EGL_HEIGHT, 16, EGL_NONE)
            surf = egl.eglCreatePbufferSurface(dpy, cfg, patt)
        else:
            att = (ctypes.c_int * 3)(EGL_RENDERABLE_TYPE, EGL_OPENGL_BIT, EGL_NONE)
            if not egl.eglChooseConfig(dpy, att, ctypes.byref(cfg), 1, ctypes.byref(n)) or not n.value:
                raise RuntimeError("EGL: no config")
        ctx = egl.eglCreateContext(dpy, cfg, None, None)
        if not ctx or not egl.eglMakeCurrent(dpy, surf, surf, ctx):
            raise RuntimeError("EGL: no context (error %#x)" % egl.eglGetError())
        gl = None
        for name in ("libOpenGL.so.0", "libGL.so.1"):
            try:
                gl = ctypes.CDLL(name)
                break
            except OSError:
                continue
        if gl is None:
            raise RuntimeError("no OpenGL library")
        self.gl = gl
        gl.glGetString.restype = ctypes.c_char_p
        gl.glCompressedTexImage2D.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_uint, ctypes.c_int,
                                              ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_char_p]
        gl.glGetTexImage.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p]
        self.info = "%s / %s / %s" % tuple((gl.glGetString(k) or b"?").decode() for k in (GL_VENDOR, GL_RENDERER, GL_VERSION))
        tex = ctypes.c_uint()
        gl.glGenTextures(1, ctypes.byref(tex))
        gl.glBindTexture(GL_TEXTURE_2D, tex)
        gl.glPixelStorei(GL_PACK_ALIGNMENT, 1)
        gl.glPixelStorei(GL_UNPACK_ALIGNMENT, 1)

    def decode(self, blocks, w, h, kind):
        internal, fmt, typ, comp, dt, bpb = FORMATS[kind]
        need = -(-w // 4) * -(-h // 4) * bpb
        assert len(blocks) == need, (len(blocks), need)
        gl = self.gl
        while gl.glGetError():
            pass
        gl.glCompressedTexImage2D(GL_TEXTURE_2D, 0, internal, w, h, 0, need, bytes(blocks))
        e = gl.glGetError()
        if e:
            raise RuntimeError("glCompressedTexImage2D: %#x" % e)
        out = np.empty((h, w, comp), dtype=dt)
        gl.glGetTexImage(GL_TEXTURE_2D, 0, fmt, typ, out.ctypes.data_as(ctypes.c_void_p))
        e = gl.glGetError()
        if e:
            raise RuntimeError("glGetTexImage: %#x" % e)
        return out


if __name__ == "__main__":
    d = Decoder()
    print(d.info)
    # A BC4 block with endpoints 255, 0 and all indices 0 -> red 255; one with index 1 -> 0.
    blk = bytes([255, 0] + [0] * 6) + bytes([255, 0] + [0x49, 0x92, 0x24, 0x49, 0x92, 0x24])
    img = d.decode(blk, 8, 4, "bc4")
    print("bc4 test:", img[0, 0].tolist(), img[0, 4].tolist())
    # BC7 mode 6 block: all bits zero but the mode bit -> a valid block.
    b7 = bytearray(16)
    b7[0] = 0x40
    print("bc7 test:", d.decode(bytes(b7), 4, 4, "bc7")[0, 0].tolist())
    sys.exit(0)
