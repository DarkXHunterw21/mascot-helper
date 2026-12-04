#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
kiko3d.py - the 3D body for the Kiko desktop mascot.  Keep this file next to kiko_mascot.py.

It loads a VRM character (the free "VRoid Studio" app exports them), draws it with OpenGL in a
cel-shaded anime style, and animates it procedurally (walk, run, sit, crawl, swim, sword practice...).
Without a VRM file it uses a simple built-in doll.

Needs:  pip install numpy pillow     and a graphics driver with OpenGL 3.3 (any PC from the last 10+ years).
"""
import ctypes
import io
import json
import math
import struct
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
import random

WIN = sys.platform.startswith("win")
ID = (0.0, 0.0, 0.0, 1.0)


# =========================================================================== small maths (pure python)
def vnorm(v):
    l = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]) or 1.0
    return (v[0] / l, v[1] / l, v[2] / l)


def vadd(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def vsub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def vmul(a, k):
    return (a[0] * k, a[1] * k, a[2] * k)


def vdot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def vcross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def vlerp(a, b, k):
    return (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k)


def qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


def qconj(q):
    return (-q[0], -q[1], -q[2], q[3])


def qrot(q, v):
    x, y, z, w = q
    vx, vy, vz = v
    tx, ty, tz = 2 * (y * vz - z * vy), 2 * (z * vx - x * vz), 2 * (x * vy - y * vx)
    return (vx + w * tx + y * tz - z * ty, vy + w * ty + z * tx - x * tz, vz + w * tz + x * ty - y * tx)


def qaxis(axis, deg):
    h = math.radians(deg) / 2
    s = math.sin(h)
    return (axis[0] * s, axis[1] * s, axis[2] * s, math.cos(h))


def rx(deg):
    return qaxis((1, 0, 0), deg)


def ry(deg):
    return qaxis((0, 1, 0), deg)


def rz(deg):
    return qaxis((0, 0, 1), deg)


def qarc(a, b):
    """Shortest rotation that turns unit vector a into unit vector b."""
    d = vdot(a, b)
    if d > 0.999999:
        return ID
    if d < -0.999999:
        ax = vcross(a, (0, 0, 1))
        if vdot(ax, ax) < 1e-6:
            ax = vcross(a, (0, 1, 0))
        ax = vnorm(ax)
        return (ax[0], ax[1], ax[2], 0.0)
    c = vcross(a, b)
    q = (c[0], c[1], c[2], 1 + d)
    l = math.sqrt(q[0] ** 2 + q[1] ** 2 + q[2] ** 2 + q[3] ** 2)
    return (q[0] / l, q[1] / l, q[2] / l, q[3] / l)


def qnlerp(a, b, k):
    if a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3] < 0:
        b = (-b[0], -b[1], -b[2], -b[3])
    q = (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k, a[3] + (b[3] - a[3]) * k)
    l = math.sqrt(q[0] ** 2 + q[1] ** 2 + q[2] ** 2 + q[3] ** 2) or 1.0
    return (q[0] / l, q[1] / l, q[2] / l, q[3] / l)


def qmat3(q):
    x, y, z, w = q
    return ((1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)),
            (2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)),
            (2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)))


def mat3_q(m):
    """rotation matrix (3x3, may carry scale) -> quaternion"""
    m = np.array(m, dtype=np.float64)[:3, :3]
    for i in range(3):
        n = np.linalg.norm(m[:, i])
        if n > 1e-9:
            m[:, i] /= n
    t = m[0, 0] + m[1, 1] + m[2, 2]
    if t > 0:
        s = math.sqrt(t + 1) * 2
        q = ((m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s, s / 4)
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = math.sqrt(1 + m[0, 0] - m[1, 1] - m[2, 2]) * 2
        q = (s / 4, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s, (m[2, 1] - m[1, 2]) / s)
    elif m[1, 1] > m[2, 2]:
        s = math.sqrt(1 + m[1, 1] - m[0, 0] - m[2, 2]) * 2
        q = ((m[0, 1] + m[1, 0]) / s, s / 4, (m[1, 2] + m[2, 1]) / s, (m[0, 2] - m[2, 0]) / s)
    else:
        s = math.sqrt(1 + m[2, 2] - m[0, 0] - m[1, 1]) * 2
        q = ((m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, s / 4, (m[1, 0] - m[0, 1]) / s)
    return tuple(float(v) for v in q)


def trs(t, q, s=(1, 1, 1)):
    r = qmat3(q)
    return np.array(((r[0][0] * s[0], r[0][1] * s[1], r[0][2] * s[2], t[0]),
                     (r[1][0] * s[0], r[1][1] * s[1], r[1][2] * s[2], t[1]),
                     (r[2][0] * s[0], r[2][1] * s[1], r[2][2] * s[2], t[2]),
                     (0.0, 0.0, 0.0, 1.0)))


def clamp(v, a, b):
    return a if v < a else b if v > b else v


def ease(t):
    t = clamp(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


# =========================================================================== VRM / GLB loading
_DT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}
_VRM0_EXPR = {"joy": "happy", "angry": "angry", "sorrow": "sad", "fun": "relaxed", "a": "aa", "i": "ih", "u": "ou",
              "e": "ee", "o": "oh", "blink": "blink", "blink_l": "blinkLeft", "blink_r": "blinkRight"}


def _normals(pos, idx):
    tri = idx.reshape(-1, 3)
    p = pos[tri]
    fn = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    n = np.zeros_like(pos)
    for k in range(3):
        np.add.at(n, tri[:, k], fn)
    l = np.linalg.norm(n, axis=1, keepdims=True)
    l[l == 0] = 1
    return (n / l).astype(np.float32)


class Prim:
    pass


class Model:
    """A loaded character: skeleton, meshes, materials, textures and the VRM humanoid map."""

    def __init__(self, data):
        if isinstance(data, str):
            with open(data, "rb") as f:
                data = f.read()
        if len(data) < 20 or struct.unpack_from("<I", data, 0)[0] != 0x46546C67:
            raise ValueError("This is not a VRM/GLB file.")
        length = struct.unpack_from("<I", data, 8)[0]
        off, js, blob = 12, None, b""
        while off + 8 <= min(length, len(data)):
            clen, ctype = struct.unpack_from("<II", data, off)
            chunk = data[off + 8: off + 8 + clen]
            off += 8 + clen
            if ctype == 0x4E4F534A:
                js = json.loads(chunk.decode("utf-8"))
            elif ctype == 0x004E4942 and not blob:
                blob = chunk
        if js is None:
            raise ValueError("The file has no scene data.")
        self.js, self.blob = js, blob
        ext = js.get("extensions", {})
        self.vrm0, self.vrm1 = ext.get("VRM"), ext.get("VRMC_vrm")
        self.flip = bool(self.vrm0) and not self.vrm1          # VRM 0.x characters face away from +Z
        self._nodes()
        self._humanoid()
        self._materials()
        self._meshes()
        self._expressions()
        self._skirt()

    # ---- raw data
    def _view(self, i):
        bv = self.js["bufferViews"][i]
        o = bv.get("byteOffset", 0)
        return self.blob[o: o + bv["byteLength"]]

    def _acc(self, i):
        a = self.js["accessors"][i]
        n, dt, cnt = _NC[a["type"]], np.dtype(_DT[a["componentType"]]), a["count"]
        if "bufferView" in a:
            bv = self.js["bufferViews"][a["bufferView"]]
            start = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
            stride = bv.get("byteStride") or dt.itemsize * n
            arr = np.ndarray((cnt, n), dt, self.blob, start, (stride, dt.itemsize)).copy()
        else:
            arr = np.zeros((cnt, n), dt)
        sp = a.get("sparse")
        if sp:
            ib = self.js["bufferViews"][sp["indices"]["bufferView"]]
            ii = np.frombuffer(self.blob, _DT[sp["indices"]["componentType"]], sp["count"],
                               ib.get("byteOffset", 0) + sp["indices"].get("byteOffset", 0))
            vb = self.js["bufferViews"][sp["values"]["bufferView"]]
            vv = np.frombuffer(self.blob, dt, sp["count"] * n,
                               vb.get("byteOffset", 0) + sp["values"].get("byteOffset", 0)).reshape(-1, n)
            arr[ii.astype(np.int64)] = vv
        if a.get("normalized") and dt.kind in "ui":
            arr = arr.astype(np.float32) / float(np.iinfo(dt).max)
        return arr

    # ---- skeleton
    def _nodes(self):
        nodes = self.js.get("nodes", [])
        n = len(nodes)
        self.names = [nd.get("name", "") for nd in nodes]
        self.parent = [-1] * n
        for i, nd in enumerate(nodes):
            for c in nd.get("children", []):
                self.parent[c] = i
        self.rest_t, self.rest_r, self.rest_s = [], [], []
        for nd in nodes:
            if "matrix" in nd:
                m = np.array(nd["matrix"], dtype=np.float64).reshape(4, 4).T
                s = tuple(float(np.linalg.norm(m[:3, k])) or 1.0 for k in range(3))
                self.rest_t.append(tuple(m[:3, 3]))
                self.rest_r.append(mat3_q(m))
                self.rest_s.append(s)
            else:
                self.rest_t.append(tuple(nd.get("translation", (0, 0, 0))))
                self.rest_r.append(tuple(nd.get("rotation", ID)))
                self.rest_s.append(tuple(nd.get("scale", (1, 1, 1))))
        self.order = []
        seen = [False] * n

        def visit(i):
            if seen[i]:
                return
            if self.parent[i] >= 0:
                visit(self.parent[i])
            seen[i] = True
            self.order.append(i)
        sys.setrecursionlimit(max(sys.getrecursionlimit(), 4000))
        for i in range(n):
            visit(i)
        self.rest_local = np.array([trs(self.rest_t[i], self.rest_r[i], self.rest_s[i]) for i in range(n)]
                                   ).reshape(n, 4, 4)
        self.rest_world = self.world(self.rest_local)
        self.rest_wq = [mat3_q(self.rest_world[i]) for i in range(n)]

    def world(self, local):
        w = np.empty_like(local)
        par = self.parent
        for i in self.order:
            p = par[i]
            w[i] = local[i] if p < 0 else w[p] @ local[i]
        return w

    def _humanoid(self):
        self.human = {}
        if self.vrm1:
            for name, d in self.vrm1.get("humanoid", {}).get("humanBones", {}).items():
                if isinstance(d, dict) and "node" in d:
                    self.human[name] = d["node"]
        elif self.vrm0:
            for d in self.vrm0.get("humanoid", {}).get("humanBones", []):
                if d.get("node", -1) >= 0:
                    self.human[d["bone"]] = d["node"]
        need = ("hips", "head", "leftUpperArm", "leftLowerArm", "rightUpperArm", "rightLowerArm",
                "leftUpperLeg", "leftLowerLeg", "rightUpperLeg", "rightLowerLeg")
        missing = [b for b in need if b not in self.human]
        if missing:
            raise ValueError("This file is not a VRM character (no humanoid bones: %s). "
                             "Export it from VRoid Studio as .vrm." % ", ".join(missing[:3]))
        c = (-1.0, 1.0, -1.0) if self.flip else (1.0, 1.0, 1.0)
        self.hrest = {b: tuple(float(self.rest_world[n][k, 3]) * c[k] for k in range(3))
                      for b, n in self.human.items()}
        node_bone = {n: b for b, n in self.human.items()}
        self.hparent = {}
        for b, n in self.human.items():
            p = self.parent[n]
            while p >= 0 and p not in node_bone:
                p = self.parent[p]
            self.hparent[b] = node_bone.get(p)
        self.horder = [node_bone[i] for i in self.order if i in node_bone]

    # ---- materials and textures
    def _materials(self):
        js = self.js
        self.images = []
        for im in js.get("images", []):
            try:
                img = Image.open(io.BytesIO(self._view(im["bufferView"]))).convert("RGBA")
                if max(img.size) > 2048:
                    img.thumbnail((2048, 2048))
            except Exception:
                img = Image.new("RGBA", (2, 2), (255, 255, 255, 255))
            self.images.append(img)
        tex_img = [t.get("source", 0) for t in js.get("textures", [])]
        props0 = (self.vrm0 or {}).get("materialProperties", [])
        self.materials = []
        for i, m in enumerate(js.get("materials", [])):
            pbr = m.get("pbrMetallicRoughness", {})
            d = dict(name=m.get("name", ""), color=tuple(pbr.get("baseColorFactor", (1, 1, 1, 1))), tex=None,
                     mode={"OPAQUE": 0, "MASK": 1, "BLEND": 2}.get(m.get("alphaMode", "OPAQUE"), 0),
                     cutoff=float(m.get("alphaCutoff", 0.5)), double=bool(m.get("doubleSided", False)),
                     shade=(0.80, 0.72, 0.80), outline=None, outcol=(0.30, 0.22, 0.28), queue=0, zwrite=False)
            t = pbr.get("baseColorTexture", {}).get("index")
            mt = m.get("extensions", {}).get("VRMC_materials_mtoon")
            p0 = props0[i] if i < len(props0) else None
            if mt:
                bc = d["color"]
                sc = mt.get("shadeColorFactor", (0.8, 0.72, 0.8))
                d["shade"] = tuple(clamp(sc[k] / max(bc[k], 1e-3), 0.25, 1.0) for k in range(3))
                d["outline"] = float(mt.get("outlineWidthFactor", 0)) if mt.get("outlineWidthMode", "none") != "none" \
                    else 0.0
                d["queue"] = mt.get("renderQueueOffsetNumber", 0)
                d["zwrite"] = bool(mt.get("transparentWithZWrite", False))
            elif p0 and "MToon" in p0.get("shader", ""):
                fp, vp = p0.get("floatProperties", {}), p0.get("vectorProperties", {})
                if t is None:
                    t = p0.get("textureProperties", {}).get("_MainTex")
                bc, sc = vp.get("_Color", (1, 1, 1, 1)), vp.get("_ShadeColor", (0.8, 0.72, 0.8, 1))
                d["shade"] = tuple(clamp(sc[k] / max(bc[k], 1e-3), 0.25, 1.0) for k in range(3))
                d["outline"] = float(fp.get("_OutlineWidth", 0)) * 0.01 if fp.get("_OutlineWidthMode", 0) else 0.0
                d["queue"] = p0.get("renderQueue", 0)
                bm = int(fp.get("_BlendMode", -1))
                if bm in (0, 1, 2, 3):
                    d["mode"] = (0, 1, 2, 2)[bm]
                    d["zwrite"] = bm == 3
                    if bm == 1:
                        d["cutoff"] = float(fp.get("_Cutoff", d["cutoff"]))
            ex = m.get("extras") or {}
            if isinstance(ex, dict) and "kiko_outline" in ex:
                d["outline"] = 0.0015 if ex["kiko_outline"] else 0.0
            if d["outline"] is None:
                d["outline"] = 0.0015 if d["mode"] != 2 else 0.0
            if t is not None and t < len(tex_img) and tex_img[t] < len(self.images):
                d["tex"] = tex_img[t]
            self.materials.append(d)
        self.materials.append(dict(name="default", color=(1, 1, 1, 1), tex=None, mode=0, cutoff=0.5, double=True,
                                   shade=(0.8, 0.72, 0.8), outline=0.0015, outcol=(0.3, 0.22, 0.28), queue=0,
                                   zwrite=False))

    # ---- geometry
    def _meshes(self):
        js = self.js
        self.skins = []
        for sk in js.get("skins", []):
            joints = np.array(sk["joints"], dtype=np.int64)
            if "inverseBindMatrices" in sk:
                ibm = self._acc(sk["inverseBindMatrices"]).astype(np.float64).reshape(-1, 4, 4).transpose(0, 2, 1)
            else:
                ibm = np.tile(np.eye(4), (len(joints), 1, 1))
            self.skins.append((joints, ibm))
        self.prims = []
        top = np.float32(-1e9)
        for ni, nd in enumerate(js.get("nodes", [])):
            if "mesh" not in nd:
                continue
            skin = nd.get("skin")
            for pr in js["meshes"][nd["mesh"]].get("primitives", []):
                at = pr.get("attributes", {})
                if pr.get("mode", 4) != 4 or "POSITION" not in at:
                    continue
                p = Prim()
                p.node, p.mesh, p.skin = ni, nd["mesh"], skin if skin is not None and "JOINTS_0" in at else None
                p.pos = self._acc(at["POSITION"]).astype(np.float32)
                nv = len(p.pos)
                p.idx = (self._acc(pr["indices"]).astype(np.uint32).reshape(-1) if "indices" in pr
                         else np.arange(nv, dtype=np.uint32))
                p.idx = p.idx[: len(p.idx) // 3 * 3]
                p.nrm = self._acc(at["NORMAL"]).astype(np.float32) if "NORMAL" in at else _normals(p.pos, p.idx)
                p.uv = self._acc(at["TEXCOORD_0"]).astype(np.float32)[:, :2] if "TEXCOORD_0" in at \
                    else np.zeros((nv, 2), np.float32)
                if p.skin is not None:
                    p.joints = self._acc(at["JOINTS_0"]).astype(np.float32)
                    w = self._acc(at["WEIGHTS_0"]).astype(np.float32)
                    sm = w.sum(axis=1, keepdims=True)
                    w[sm[:, 0] <= 0] = (1, 0, 0, 0)
                    sm[sm <= 0] = 1
                    p.weights = w / sm
                    top = max(top, p.pos[:, 1].max())
                else:
                    p.joints, p.weights = np.zeros((nv, 4), np.float32), np.zeros((nv, 4), np.float32)
                    top = max(top, (p.pos @ self.rest_world[ni][:3, :3].T.astype(np.float32)
                                    + self.rest_world[ni][:3, 3].astype(np.float32))[:, 1].max())
                p.mat = pr.get("material", len(self.materials) - 1)
                p.targets = [self._acc(t["POSITION"]).astype(np.float32) if "POSITION" in t else None
                             for t in pr.get("targets", [])]
                self.prims.append(p)
        if not self.prims:
            raise ValueError("The model has no meshes.")
        head_y = self.hrest["head"][1]
        self.height = float(top) if head_y < top < head_y * 1.6 else head_y * 1.12

    def _expressions(self):
        self.expr = {}
        if self.vrm1:
            ex = self.vrm1.get("expressions", {})
            groups = dict(ex.get("preset", {}))
            groups.update(ex.get("custom", {}))
            nodes = self.js.get("nodes", [])
            for name, g in groups.items():
                binds = [(nodes[b["node"]].get("mesh", -1), b["index"], float(b.get("weight", 1)))
                         for b in (g or {}).get("morphTargetBinds", []) if b.get("node", -1) < len(nodes)]
                if binds:
                    self.expr[name] = binds
        elif self.vrm0:
            for g in self.vrm0.get("blendShapeMaster", {}).get("blendShapeGroups", []):
                name = _VRM0_EXPR.get(g.get("presetName", ""), None)
                if name is None:
                    name = {"surprised": "surprised"}.get(g.get("name", "").lower(), g.get("name", ""))
                binds = [(b["mesh"], b["index"], float(b.get("weight", 100)) / 100.0) for b in g.get("binds", [])]
                if binds and name not in self.expr:
                    self.expr[name] = binds
        for mi, me in enumerate(self.js.get("meshes", [])):      # every named face shape, e.g. VRoid's Fcl_EYE_Joy
            names = (me.get("extras") or {}).get("targetNames")
            if not names and me.get("primitives"):
                names = (me["primitives"][0].get("extras") or {}).get("targetNames")
            for ti, nm in enumerate(names or []):
                self.expr.setdefault(str(nm), [(mi, ti, 1.0)])
        self.vroid_face = "Fcl_EYE_Joy" in self.expr and "Fcl_MTH_Fun" in self.expr

    def _skirt(self):
        """Skirt / coat-tail bones: they follow the thighs a little so knees don't poke through."""
        self.skirt = []
        hips = self.human.get("hips")
        c = -1.0 if self.flip else 1.0
        for i, nm in enumerate(self.names):
            low = nm.lower()
            if "skirt" not in low and "coatskirt" not in low:
                continue
            p = self.parent[i]
            if p < 0 or "skirt" in self.names[p].lower():
                continue                                       # only the first bone of each chain
            x = float(self.rest_world[i][0, 3]) * c
            z = float(self.rest_world[i][2, 3] - (self.rest_world[hips][2, 3] if hips is not None else 0)) * c
            self.skirt.append((i, 1 if x > 0.015 else -1 if x < -0.015 else 0, z))

    # ---- posing
    def node_local(self, node, q):
        """rest pose of a node with an extra rotation q given in 'character' axes (x = her left, z = her front)."""
        if self.flip:
            q = (-q[0], q[1], -q[2], q[3])
        wq = self.rest_wq[node]
        r = qmul(self.rest_r[node], qmul(qconj(wq), qmul(q, wq)))
        return trs(self.rest_t[node], r, self.rest_s[node])

    def pose_world(self, Q):
        local = self.rest_local.copy()
        for bone, q in Q.items():
            node = self.human.get(bone)
            if node is not None and q is not ID:
                local[node] = self.node_local(node, q)
        if self.skirt:
            legs = {1: Q.get("leftUpperLeg", ID), -1: Q.get("rightUpperLeg", ID)}
            ang = {}
            for sd, q in legs.items():                        # how far each thigh swings forward (-) or back (+)
                v = qrot(q, (0.0, -1.0, 0.0))
                ang[sd] = math.degrees(math.atan2(-v[2], -v[1]))
            both = clamp(max(ang[1], ang[-1]), -82.0, 0.0)    # both thighs raised (sitting): the whole skirt tips
            for node, side, z in self.skirt:
                a = (ang[side] if side else (ang[1] if abs(ang[1]) > abs(ang[-1]) else ang[-1])) - both
                k = 0.8 if (a < 0) == (z > 0) else 0.1        # front panels follow a forward thigh, back a back one
                tot = both + clamp(a, -60.0, 60.0) * k
                if abs(tot) > 0.5:
                    local[node] = self.node_local(node, rx(tot))
        return self.world(local)


def load(path):
    return Model(path)


# =========================================================================== OpenGL through ctypes
_V, _U, _I, _F, _P, _B, _S = None, ctypes.c_uint, ctypes.c_int, ctypes.c_float, ctypes.c_void_p, ctypes.c_ubyte, \
    ctypes.c_char_p
_PU, _PI = ctypes.POINTER(ctypes.c_uint), ctypes.POINTER(ctypes.c_int)
_GLF = {
    "glGetString": (_S, [_U]), "glGetError": (_U, []), "glViewport": (_V, [_I] * 4),
    "glClearColor": (_V, [_F] * 4), "glClear": (_V, [_U]), "glEnable": (_V, [_U]), "glDisable": (_V, [_U]),
    "glDepthFunc": (_V, [_U]), "glDepthMask": (_V, [_B]), "glCullFace": (_V, [_U]), "glBlendFunc": (_V, [_U, _U]),
    "glPixelStorei": (_V, [_U, _I]), "glReadPixels": (_V, [_I, _I, _I, _I, _U, _U, _P]),
    "glGenTextures": (_V, [_I, _PU]), "glBindTexture": (_V, [_U, _U]),
    "glTexImage2D": (_V, [_U, _I, _I, _I, _I, _I, _U, _U, _P]), "glTexParameteri": (_V, [_U, _U, _I]),
    "glDrawElements": (_V, [_U, _I, _U, _P]), "glDeleteTextures": (_V, [_I, _PU]), "glFinish": (_V, []),
    "glActiveTexture": (_V, [_U]), "glGenerateMipmap": (_V, [_U]), "glCreateShader": (_U, [_U]),
    "glShaderSource": (_V, [_U, _I, ctypes.POINTER(_S), _PI]), "glCompileShader": (_V, [_U]),
    "glGetShaderiv": (_V, [_U, _U, _PI]), "glGetShaderInfoLog": (_V, [_U, _I, _PI, _S]),
    "glCreateProgram": (_U, []), "glAttachShader": (_V, [_U, _U]), "glBindAttribLocation": (_V, [_U, _U, _S]),
    "glLinkProgram": (_V, [_U]), "glGetProgramiv": (_V, [_U, _U, _PI]),
    "glGetProgramInfoLog": (_V, [_U, _I, _PI, _S]), "glUseProgram": (_V, [_U]),
    "glGetUniformLocation": (_I, [_U, _S]), "glUniform1i": (_V, [_I, _I]), "glUniform1f": (_V, [_I, _F]),
    "glUniform3f": (_V, [_I, _F, _F, _F]), "glUniform4f": (_V, [_I, _F, _F, _F, _F]),
    "glUniformMatrix4fv": (_V, [_I, _I, _B, _P]), "glGenVertexArrays": (_V, [_I, _PU]),
    "glBindVertexArray": (_V, [_U]), "glGenBuffers": (_V, [_I, _PU]), "glBindBuffer": (_V, [_U, _U]),
    "glBufferData": (_V, [_U, ctypes.c_ssize_t, _P, _U]), "glEnableVertexAttribArray": (_V, [_U]),
    "glVertexAttribPointer": (_V, [_U, _I, _U, _B, _I, _P]), "glGenFramebuffers": (_V, [_I, _PU]),
    "glBindFramebuffer": (_V, [_U, _U]), "glFramebufferRenderbuffer": (_V, [_U, _U, _U, _U]),
    "glGenRenderbuffers": (_V, [_I, _PU]), "glBindRenderbuffer": (_V, [_U, _U]),
    "glRenderbufferStorageMultisample": (_V, [_U, _I, _U, _I, _I]), "glCheckFramebufferStatus": (_U, [_U]),
    "glBlitFramebuffer": (_V, [_I] * 8 + [_U, _U]), "glDeleteFramebuffers": (_V, [_I, _PU]),
    "glDeleteRenderbuffers": (_V, [_I, _PU]), "glDeleteBuffers": (_V, [_I, _PU]),
    "glDeleteVertexArrays": (_V, [_I, _PU]),
}


class GLError(RuntimeError):
    pass


class GL:
    """A hidden OpenGL context (WGL on Windows, EGL on Linux) and the handful of calls we use."""

    def __init__(self):
        if WIN:
            self._wgl()
        elif sys.platform == "darwin":
            raise GLError("The 3D body isn't supported on macOS yet.")
        else:
            self._egl()
        for name, (res, args) in _GLF.items():
            setattr(self, name[2:], self._get(name, res, args))
        ver = (self.GetString(0x1F02) or b"").decode("ascii", "replace")
        self.info = "%s / %s" % ((self.GetString(0x1F01) or b"?").decode("ascii", "replace"), ver)
        try:
            major, minor = int(ver.split(".")[0]), int(ver.split(".")[1][:1])
        except Exception:
            major, minor = 0, 0
        if (major, minor) < (3, 3):
            raise GLError("Your graphics driver only offers OpenGL %s; the 3D body needs 3.3. "
                          "Updating the graphics driver usually fixes this." % (ver or "?"))

    def _wgl(self):
        from ctypes import wintypes as wt
        u, g, o = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32"), ctypes.WinDLL("opengl32")

        class PFD(ctypes.Structure):
            _fields_ = [("nSize", wt.WORD), ("nVersion", wt.WORD), ("dwFlags", wt.DWORD), ("iPixelType", wt.BYTE),
                        ("cColorBits", wt.BYTE)] + [(n, wt.BYTE) for n in (
                            "cRedBits", "cRedShift", "cGreenBits", "cGreenShift", "cBlueBits", "cBlueShift",
                            "cAlphaBits", "cAlphaShift", "cAccumBits", "cAccumRedBits", "cAccumGreenBits",
                            "cAccumBlueBits", "cAccumAlphaBits", "cDepthBits", "cStencilBits", "cAuxBuffers",
                            "iLayerType", "bReserved")] + [("dwLayerMask", wt.DWORD), ("dwVisibleMask", wt.DWORD),
                                                           ("dwDamageMask", wt.DWORD)]
        u.CreateWindowExW.restype = _P
        u.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, _I, _I, _I, _I, _P, _P, _P, _P]
        u.GetDC.restype, u.GetDC.argtypes = _P, [_P]
        g.ChoosePixelFormat.restype, g.ChoosePixelFormat.argtypes = _I, [_P, ctypes.POINTER(PFD)]
        g.SetPixelFormat.restype, g.SetPixelFormat.argtypes = _I, [_P, _I, ctypes.POINTER(PFD)]
        o.wglCreateContext.restype, o.wglCreateContext.argtypes = _P, [_P]
        o.wglMakeCurrent.restype, o.wglMakeCurrent.argtypes = _I, [_P, _P]
        o.wglGetProcAddress.restype, o.wglGetProcAddress.argtypes = _P, [_S]
        hwnd = u.CreateWindowExW(0, "STATIC", "kiko3d", 0, 0, 0, 16, 16, None, None, None, None)
        dc = u.GetDC(hwnd)
        pfd = PFD()
        pfd.nSize, pfd.nVersion, pfd.dwFlags = ctypes.sizeof(PFD), 1, 0x4 | 0x20 | 0x1
        pfd.iPixelType, pfd.cColorBits, pfd.cAlphaBits, pfd.cDepthBits = 0, 32, 8, 24
        fmt = g.ChoosePixelFormat(dc, ctypes.byref(pfd))
        if not hwnd or not dc or not fmt or not g.SetPixelFormat(dc, fmt, ctypes.byref(pfd)):
            raise GLError("Couldn't set up OpenGL on this PC (no pixel format).")
        ctx = o.wglCreateContext(dc)
        if not ctx or not o.wglMakeCurrent(dc, ctx):
            raise GLError("Couldn't create an OpenGL context on this PC.")
        self._keep = (u, g, o, hwnd, dc, ctx)

        def get(name, res, args):
            addr = o.wglGetProcAddress(name.encode("ascii"))
            if addr and addr not in (1, 2, 3, 0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF):
                return ctypes.WINFUNCTYPE(res, *args)(addr)
            try:
                f = getattr(o, name)
            except AttributeError:
                raise GLError("Your graphics driver is missing %s (OpenGL 3.3 is needed)." % name)
            f.restype, f.argtypes = res, args
            return f
        self._get = get

    def _egl(self):
        try:
            egl, lib = ctypes.CDLL("libEGL.so.1"), ctypes.CDLL("libGL.so.1")
        except OSError as e:
            raise GLError("OpenGL libraries not found (%s)." % e)
        egl.eglGetPlatformDisplay.restype, egl.eglGetPlatformDisplay.argtypes = _P, [_U, _P, _P]
        egl.eglGetDisplay.restype, egl.eglGetDisplay.argtypes = _P, [_P]
        egl.eglInitialize.argtypes = [_P, _PI, _PI]
        egl.eglChooseConfig.argtypes = [_P, _P, ctypes.POINTER(_P), _I, _PI]
        egl.eglCreateContext.restype, egl.eglCreateContext.argtypes = _P, [_P, _P, _P, _P]
        egl.eglMakeCurrent.argtypes = [_P] * 4
        dpy = None
        for plat in (0x31DD, None):
            d = egl.eglGetPlatformDisplay(plat, None, None) if plat else egl.eglGetDisplay(None)
            if d and egl.eglInitialize(d, None, None):
                dpy = d
                break
        if not dpy:
            raise GLError("Couldn't open an OpenGL display.")
        egl.eglBindAPI(0x30A2)
        cfg, n = _P(), _I()
        attrs = (_I * 5)(0x3040, 0x0008, 0x3033, 0x0001, 0x3038)
        if not egl.eglChooseConfig(dpy, attrs, ctypes.byref(cfg), 1, ctypes.byref(n)) or not n.value:
            raise GLError("No usable OpenGL configuration.")
        ctx = egl.eglCreateContext(dpy, cfg, None, (_I * 7)(0x3098, 3, 0x30FB, 3, 0x30FD, 1, 0x3038))
        if not ctx or not egl.eglMakeCurrent(dpy, None, None, ctx):
            raise GLError("Couldn't create an OpenGL context.")
        self._keep = (egl, lib, dpy, ctx)

        def get(name, res, args):
            f = getattr(lib, name)
            f.restype, f.argtypes = res, args
            return f
        self._get = get

    # ---- helpers
    def gen(self, fn):
        v = _U()
        fn(1, ctypes.byref(v))
        return v.value

    def program(self, vs, fs, attribs):
        prog = self.CreateProgram()
        for kind, src in ((0x8B31, vs), (0x8B30, fs)):
            sh = self.CreateShader(kind)
            b = _S(src.encode("ascii"))
            self.ShaderSource(sh, 1, ctypes.byref(b), None)
            self.CompileShader(sh)
            ok = _I()
            self.GetShaderiv(sh, 0x8B81, ctypes.byref(ok))
            if not ok.value:
                log = ctypes.create_string_buffer(4096)
                self.GetShaderInfoLog(sh, 4096, None, log)
                raise GLError("Shader problem: " + log.value.decode("ascii", "replace")[:300])
            self.AttachShader(prog, sh)
        for i, a in enumerate(attribs):
            self.BindAttribLocation(prog, i, a.encode("ascii"))
        self.LinkProgram(prog)
        ok = _I()
        self.GetProgramiv(prog, 0x8B82, ctypes.byref(ok))
        if not ok.value:
            log = ctypes.create_string_buffer(4096)
            self.GetProgramInfoLog(prog, 4096, None, log)
            raise GLError("Shader link problem: " + log.value.decode("ascii", "replace")[:300])
        return prog

    def buffer(self, target, arr, dynamic=False, buf=None):
        arr = np.ascontiguousarray(arr)
        buf = buf or self.gen(self.GenBuffers)
        self.BindBuffer(target, buf)
        self.BufferData(target, arr.nbytes, arr.ctypes.data_as(_P), 0x88E8 if dynamic else 0x88E4)
        return buf

    def texture(self, img):
        img = img.convert("RGBA")
        t = self.gen(self.GenTextures)
        self.BindTexture(0x0DE1, t)
        self.PixelStorei(0x0CF5, 1)
        self.TexImage2D(0x0DE1, 0, 0x8058, img.width, img.height, 0, 0x1908, 0x1401, img.tobytes())
        self.GenerateMipmap(0x0DE1)
        self.TexParameteri(0x0DE1, 0x2801, 0x2703)
        self.TexParameteri(0x0DE1, 0x2800, 0x2601)
        return t


_VS = """#version 330
in vec3 a_pos; in vec3 a_nrm; in vec2 a_uv; in vec4 a_joints; in vec4 a_weights;
uniform mat4 u_vp; uniform mat4 u_model; uniform sampler2D u_jtex; uniform int u_skinned; uniform float u_outline;
out vec2 v_uv; out vec3 v_n;
mat4 jm(float j) {
  int i = int(j + 0.5);
  return mat4(texelFetch(u_jtex, ivec2(0, i), 0), texelFetch(u_jtex, ivec2(1, i), 0),
              texelFetch(u_jtex, ivec2(2, i), 0), texelFetch(u_jtex, ivec2(3, i), 0));
}
void main() {
  mat4 sk = mat4(1.0);
  if (u_skinned == 1)
    sk = a_weights.x * jm(a_joints.x) + a_weights.y * jm(a_joints.y) + a_weights.z * jm(a_joints.z)
       + a_weights.w * jm(a_joints.w);
  vec4 wp = u_model * (sk * vec4(a_pos, 1.0));
  vec3 n = mat3(u_model) * (mat3(sk) * a_nrm);
  float l = length(n);
  n = l > 0.00001 ? n / l : vec3(0.0, 0.0, 1.0);
  wp.xyz += n * u_outline;
  v_n = n; v_uv = a_uv;
  gl_Position = u_vp * wp;
}
"""
_FS = """#version 330
in vec2 v_uv; in vec3 v_n;
uniform sampler2D u_tex; uniform vec4 u_color; uniform vec3 u_shade; uniform vec3 u_outcol; uniform vec3 u_light;
uniform float u_cutoff; uniform int u_amode; uniform int u_pass;
out vec4 o;
void main() {
  vec4 c = texture(u_tex, v_uv) * u_color;
  float a = 1.0;
  if (u_amode == 1) { if (c.a < u_cutoff) discard; }
  else if (u_amode == 2) { a = c.a; if (a < 0.004) discard; }
  vec3 rgb;
  if (u_pass == 1) rgb = c.rgb * u_outcol;
  else {
    vec3 n = normalize(v_n);
    if (!gl_FrontFacing) n = -n;
    float k = smoothstep(-0.04, 0.10, dot(n, u_light));
    rgb = c.rgb * mix(u_shade, vec3(1.0), k);
    rgb += vec3(0.05) * pow(1.0 - clamp(n.z, 0.0, 1.0), 3.0) * k;
  }
  o = vec4(rgb * a, a);
}
"""
_CVS = """#version 330
in vec3 a_pos; in vec4 a_col; uniform mat4 u_vp; out vec4 v_c;
void main() { v_c = a_col; gl_Position = u_vp * vec4(a_pos, 1.0); }
"""
_CFS = """#version 330
in vec4 v_c; out vec4 o;
void main() { o = v_c; }
"""


def _box(c, h, col):
    """axis-aligned box: centre c, half sizes h -> (pos, nrm, idx, colour)"""
    pos, nrm, idx = [], [], []
    for ax in range(3):
        for sgn in (-1, 1):
            n = [0, 0, 0]
            n[ax] = sgn
            a, b = (ax + 1) % 3, (ax + 2) % 3
            base = len(pos)
            for da, db in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                p = [0, 0, 0]
                p[ax], p[a], p[b] = c[ax] + sgn * h[ax], c[a] + da * h[a], c[b] + db * h[b]
                pos.append(p)
                nrm.append(n)
            idx += [base, base + 1, base + 2, base, base + 2, base + 3] if sgn > 0 else \
                [base, base + 2, base + 1, base, base + 3, base + 2]
    return np.array(pos, np.float32), np.array(nrm, np.float32), np.array(idx, np.uint32), col


class Renderer:
    """Owns the OpenGL context and draws bodies into a transparent picture."""
    D = 8.0                                   # camera distance in metres (a gentle perspective)

    def __init__(self):
        gl = self.gl = GL()
        self.info = gl.info
        self.prog = gl.program(_VS, _FS, ["a_pos", "a_nrm", "a_uv", "a_joints", "a_weights"])
        self.cprog = gl.program(_CVS, _CFS, ["a_pos", "a_col"])
        self.loc = {}
        self.white = gl.texture(Image.new("RGBA", (2, 2), (255, 255, 255, 255)))
        self.size, self.fbo, self.fbo2, self.rbs = None, None, None, []
        self.cvao, self.cvbo, self.cibo = gl.gen(gl.GenVertexArrays), gl.gen(gl.GenBuffers), gl.gen(gl.GenBuffers)
        self.samples = 4

    def u(self, prog, name):
        k = (prog, name)
        if k not in self.loc:
            self.loc[k] = self.gl.GetUniformLocation(prog, name.encode("ascii"))
        return self.loc[k]

    def _target(self, w, h):
        gl = self.gl
        if self.size == (w, h):
            return
        for fb in (self.fbo, self.fbo2):
            if fb:
                gl.DeleteFramebuffers(1, ctypes.byref(_U(fb)))
        for rb in self.rbs:
            gl.DeleteRenderbuffers(1, ctypes.byref(_U(rb)))
        self.rbs = []

        def make(samples):
            fb = gl.gen(gl.GenFramebuffers)
            gl.BindFramebuffer(0x8D40, fb)
            for att, fmt in ((0x8CE0, 0x8058), (0x8D00, 0x81A6)):
                rb = gl.gen(gl.GenRenderbuffers)
                self.rbs.append(rb)
                gl.BindRenderbuffer(0x8D41, rb)
                gl.RenderbufferStorageMultisample(0x8D41, samples, fmt, w, h)
                gl.FramebufferRenderbuffer(0x8D40, att, 0x8D41, rb)
            return fb, gl.CheckFramebufferStatus(0x8D40) == 0x8CD5
        self.fbo, ok = make(self.samples)
        if not ok and self.samples:
            self.samples = 0
            self.fbo, ok = make(0)
        self.fbo2, ok2 = make(0)
        if not (ok and ok2):
            raise GLError("Couldn't create the 3D drawing surface.")
        self.size = (w, h)
        self.pix = ctypes.create_string_buffer(w * h * 4)

    def _color_draw(self, vp, pos, col, idx):
        gl = self.gl
        gl.UseProgram(self.cprog)
        gl.UniformMatrix4fv(self.u(self.cprog, "u_vp"), 1, 1, vp.ctypes.data_as(_P))
        gl.BindVertexArray(self.cvao)
        data = np.hstack([np.asarray(pos, np.float32), np.asarray(col, np.float32)])
        gl.buffer(0x8892, data, True, self.cvbo)
        gl.EnableVertexAttribArray(0)
        gl.VertexAttribPointer(0, 3, 0x1406, 0, 28, _P(0))
        gl.EnableVertexAttribArray(1)
        gl.VertexAttribPointer(1, 4, 0x1406, 0, 28, _P(12))
        idx = np.asarray(idx, np.uint32)
        gl.buffer(0x8893, idx, True, self.cibo)
        gl.Disable(0x0B44)
        gl.DepthMask(0)
        gl.DrawElements(4, len(idx), 0x1405, _P(0))
        gl.DepthMask(1)

    def render(self, body, pose, w, h, scale, anchor, shadow=True):
        """-> RGBA picture w x h.  scale = pixels per metre, anchor = window pixel of the ground under her."""
        gl = self.gl
        w, h = max(8, int(w)), max(8, int(h))
        self._target(w, h)
        D = self.D
        cx, cy = (w / 2 - anchor[0]) / scale, (anchor[1] - h / 2) / scale
        n, f = 2.0, 16.0
        proj = np.array(((2 * D * scale / w, 0, 0, 0), (0, 2 * D * scale / h, 0, 0),
                         (0, 0, -(f + n) / (f - n), -2 * f * n / (f - n)), (0, 0, -1, 0)))
        view = np.eye(4)
        view[:3, 3] = (-cx, -cy, -D)
        vp64 = proj @ view
        vp = vp64.astype(np.float32)
        M = pose["M"]
        world = body.model.pose_world(pose["Q"])
        body.apply_expressions(pose.get("expr") or {})

        gl.BindFramebuffer(0x8D40, self.fbo)
        gl.Viewport(0, 0, w, h)
        gl.ClearColor(0, 0, 0, 0)
        gl.DepthMask(1)
        gl.Clear(0x4100)
        gl.Enable(0x0B71)
        gl.DepthFunc(0x0203)
        gl.Enable(0x0BE2)
        gl.BlendFunc(1, 0x0303)
        if self.samples:
            gl.Enable(0x809D)

        if shadow:                                           # soft blob under her feet
            sx = 0.0
            k = np.linspace(0, 2 * math.pi, 25)[:-1]
            pos = [(sx, 0.0, -0.3)] + [(sx + math.cos(a) * 0.27, math.sin(a) * 0.032, -0.3) for a in k]
            col = [(0, 0, 0, 0.30)] + [(0, 0, 0, 0)] * 24
            idx = [v for i in range(24) for v in (0, 1 + i, 1 + (i + 1) % 24)]
            self._color_draw(vp, pos, col, idx)

        P = self.prog
        gl.UseProgram(P)
        gl.UniformMatrix4fv(self.u(P, "u_vp"), 1, 1, vp.ctypes.data_as(_P))
        gl.Uniform1i(self.u(P, "u_tex"), 0)
        gl.Uniform1i(self.u(P, "u_jtex"), 1)
        gl.Uniform3f(self.u(P, "u_light"), -0.33, 0.52, 0.79)
        Mf = M.astype(np.float32)
        for si, (joints, ibm) in enumerate(body.model.skins):          # joint matrices -> float texture
            jm = (world[joints] @ ibm).astype(np.float32).transpose(0, 2, 1).reshape(-1)
            gl.ActiveTexture(0x84C1)
            gl.BindTexture(0x0DE1, body.jtex[si])
            gl.TexImage2D(0x0DE1, 0, 0x8814, 4, len(joints), 0, 0x1908, 0x1406, jm.ctypes.data_as(_P))
        gl.ActiveTexture(0x84C0)
        px_m = 1.0 / scale

        def draw(gp, outline_pass):
            m = gp.mat
            if gp.skin is None:
                mm = (M @ (world[gp.node] if gp.node is not None else gp.local)).astype(np.float32)
                gl.UniformMatrix4fv(self.u(P, "u_model"), 1, 1, mm.ctypes.data_as(_P))
                gl.Uniform1i(self.u(P, "u_skinned"), 0)
            else:
                gl.UniformMatrix4fv(self.u(P, "u_model"), 1, 1, Mf.ctypes.data_as(_P))
                gl.Uniform1i(self.u(P, "u_skinned"), 1)
                gl.ActiveTexture(0x84C1)
                gl.BindTexture(0x0DE1, body.jtex[gp.skin])
                gl.ActiveTexture(0x84C0)
            gl.BindTexture(0x0DE1, gp.tex or self.white)
            gl.Uniform4f(self.u(P, "u_color"), *m["color"])
            gl.Uniform3f(self.u(P, "u_shade"), *m["shade"])
            gl.Uniform3f(self.u(P, "u_outcol"), *m["outcol"])
            gl.Uniform1f(self.u(P, "u_cutoff"), m["cutoff"])
            gl.Uniform1i(self.u(P, "u_amode"), m["mode"])
            gl.Uniform1i(self.u(P, "u_pass"), 1 if outline_pass else 0)
            gl.Uniform1f(self.u(P, "u_outline"), clamp(max(m["outline"], 1.15 * px_m), 0, 0.007)
                         if outline_pass else 0.0)
            if outline_pass:
                gl.Enable(0x0B44)
                gl.CullFace(0x0404)
            elif m["double"]:
                gl.Disable(0x0B44)
            else:
                gl.Enable(0x0B44)
                gl.CullFace(0x0405)
            gl.BindVertexArray(gp.vao)
            gl.DrawElements(4, gp.count, 0x1405, _P(0))

        prims = list(body.gprims)
        if pose.get("umbrella") and body.umbrella:
            hand = body.model.human.get("rightHand")
            if hand is not None:
                at = np.eye(4)
                at[:3, 3] = world[hand][:3, 3]
                for gp in body.umbrella:
                    gp.local = at
                    prims.append(gp)
        if pose.get("sword") and body.sword:
            hand = body.model.human.get("rightHand")
            if hand is not None:
                for gp in body.sword:
                    gp.local = world[hand] @ body.sword_fix
                    prims.append(gp)
        solid = [g for g in prims if g.mat["mode"] != 2]
        for g in solid:
            draw(g, False)
        for g in solid:
            if g.mat["outline"] > 0:
                draw(g, True)
        for g in sorted((g for g in prims if g.mat["mode"] == 2), key=lambda g: g.mat["queue"]):
            gl.DepthMask(1 if g.mat["zwrite"] else 0)
            draw(g, False)
        gl.DepthMask(1)

        trail = pose.get("trail")
        if trail and len(trail) > 1:                         # sword swoosh
            pos, col, idx = [], [], []
            for i, (tip, mid) in enumerate(trail):
                a = 0.5 * (i + 1) / len(trail)
                pos += [tip, mid]
                col += [(0.9 * a, 0.96 * a, a, a), (0.9 * a * 0.3, 0.96 * a * 0.3, a * 0.3, a * 0.3)]
                if i:
                    b = 2 * i
                    idx += [b - 2, b - 1, b, b - 1, b + 1, b]
            self._color_draw(vp, pos, col, idx)

        gl.BindFramebuffer(0x8CA8, self.fbo)
        gl.BindFramebuffer(0x8CA9, self.fbo2)
        gl.BlitFramebuffer(0, 0, w, h, 0, 0, w, h, 0x4000, 0x2600)
        gl.BindFramebuffer(0x8D40, self.fbo2)
        gl.PixelStorei(0x0D05, 1)
        gl.ReadPixels(0, 0, w, h, 0x1908, 0x1401, self.pix)
        img = Image.frombuffer("RGBa", (w, h), self.pix.raw, "raw", "RGBa", 0, -1).convert("RGBA")

        def project(p):                                      # world metres -> window pixels
            c = vp64 @ np.array((p[0], p[1], p[2], 1.0))
            return ((c[0] / c[3] + 1) / 2 * w, (1 - c[1] / c[3]) / 2 * h)
        body.screen = {}
        body.project, body.last_world, body.last_M = project, world, M
        for bone in ("head", "leftHand", "rightHand", "hips"):
            node = body.model.human.get(bone)
            if node is not None:
                body.screen[bone] = project((M @ world[node])[:3, 3])
        hn = body.model.human["head"]
        top = M @ world[hn] @ np.array((0, body.head_len, 0, 1.0))
        body.screen["headtop"] = project(top[:3])
        if pose.get("sword") and body.sword:
            hand = body.model.human.get("rightHand")
            if hand is not None:
                sw = M @ world[hand] @ body.sword_fix
                body.sword_pts = tuple(tuple((sw @ np.array(p + (1.0,)))[:3]) for p in body.sword_local)
        return img


class GPrim:
    pass


class Body:
    """One character on the graphics card, plus its animator."""

    def __init__(self, rend, model):
        self.rend, self.model = rend, model
        gl = rend.gl
        self.tex = {}
        self.gprims, self.by_mesh = [], {}
        for p in model.prims:
            g = self._upload(p.pos, p.nrm, p.uv, p.joints, p.weights, p.idx, model.materials[p.mat],
                             dynamic=bool(p.targets))
            g.node, g.skin, g.src = p.node, p.skin, p
            m = model.materials[p.mat]
            if m["tex"] is not None:
                if m["tex"] not in self.tex:
                    self.tex[m["tex"]] = gl.texture(model.images[m["tex"]])
                g.tex = self.tex[m["tex"]]
            self.gprims.append(g)
            if p.targets:
                self.by_mesh.setdefault(p.mesh, []).append(g)
        self.jtex = []
        for _ in model.skins:
            t = gl.gen(gl.GenTextures)
            gl.BindTexture(0x0DE1, t)
            for k in (0x2801, 0x2800):
                gl.TexParameteri(0x0DE1, k, 0x2600)
            self.jtex.append(t)
        self.morph = {}
        self.screen, self.sword_pts, self.trail = {}, None, []
        self.head_len = max(0.12, model.height - model.hrest["head"][1]) * 0.95
        self.anim = Animator(model)
        self.project = self.last_world = self.last_M = None
        self._sword()
        self._umbrella()

    def _upload(self, pos, nrm, uv, joints, weights, idx, mat, dynamic=False):
        gl = self.rend.gl
        g = GPrim()
        g.vao = gl.gen(gl.GenVertexArrays)
        gl.BindVertexArray(g.vao)
        g.vpos = gl.buffer(0x8892, pos, dynamic)
        gl.EnableVertexAttribArray(0)
        gl.VertexAttribPointer(0, 3, 0x1406, 0, 12, _P(0))
        rest = np.hstack([nrm, uv, joints, weights]).astype(np.float32)
        g.vrest = gl.buffer(0x8892, rest)
        for loc, size, off in ((1, 3, 0), (2, 2, 12), (3, 4, 20), (4, 4, 36)):
            gl.EnableVertexAttribArray(loc)
            gl.VertexAttribPointer(loc, size, 0x1406, 0, 52, _P(off))
        g.ibo = gl.buffer(0x8893, idx)
        g.count, g.mat, g.tex, g.node, g.skin, g.local, g.src = len(idx), mat, None, None, None, None, None
        return g

    def _sword(self):
        """A practice katana that sits in her right fist."""
        m = self.model
        self.sword, self.sword_fix, self.sword_local = [], None, None
        if "rightHand" not in m.human or "rightLowerArm" not in m.human:
            return
        d = vnorm(vsub(m.hrest["rightHand"], m.hrest["rightLowerArm"]))
        gx, gy, gz = d[0] * 0.075, d[1] * 0.075 - 0.012, d[2] * 0.075
        parts = [_box((gx, gy, gz - 0.02), (0.013, 0.013, 0.105), (0.55, 0.12, 0.16, 1)),
                 _box((gx, gy, gz + 0.09), (0.036, 0.036, 0.006), (0.86, 0.70, 0.24, 1)),
                 _box((gx, gy, gz + 0.46), (0.0045, 0.017, 0.365), (0.93, 0.95, 0.98, 1))]
        for pos, nrm, idx, col in parts:
            z = np.zeros((len(pos), 4), np.float32)
            mat = dict(color=col, tex=None, mode=0, cutoff=0.5, double=True, shade=(0.72, 0.72, 0.8),
                       outline=0.001, outcol=(0.25, 0.2, 0.25), queue=0, zwrite=False)
            self.sword.append(self._upload(pos, nrm, np.zeros((len(pos), 2), np.float32), z, z, idx, mat))
        wq = m.rest_wq[m.human["rightHand"]]
        fix = np.eye(4)
        fix[:3, :3] = np.array(qmat3(qconj(wq))) @ (np.diag((-1.0, 1.0, -1.0)) if m.flip else np.eye(3))
        self.sword_fix = fix
        self.sword_local = ((gx, gy, gz + 0.82), (gx, gy, gz + 0.30))          # blade tip, blade middle

    def _umbrella(self):
        self.umbrella = []
        col = [1.0, 0.56, 0.69, 1.0]
        self.umbrella_col = col
        dome = _lathe([(0.80, .50, .50, 0), (0.87, .45, .45, 0), (0.93, .36, .36, 0), (0.97, .24, .24, 0),
                       (0.995, .10, .10, 0)], 16)
        pos, idx = dome
        nn = _normals(pos, idx)
        if float(((pos - pos.mean(axis=0)) * nn).sum()) < 0:
            idx = idx.reshape(-1, 3)[:, ::-1].reshape(-1).copy()
            nn = -nn
        parts = [(pos, nn, idx, col), _box((0, 0.50, 0), (0.008, 0.50, 0.008), (0.35, 0.3, 0.33, 1)),
                 _box((0, -0.03, 0.015), (0.012, 0.035, 0.022), (0.25, 0.2, 0.22, 1))]
        for pos, nrm, idx, c in parts:
            z = np.zeros((len(pos), 4), np.float32)
            mat = dict(color=c, tex=None, mode=0, cutoff=0.5, double=True, shade=(0.78, 0.7, 0.8),
                       outline=0.0012, outcol=(0.3, 0.2, 0.27), queue=0, zwrite=False)
            self.umbrella.append(self._upload(pos, nrm, np.zeros((len(pos), 2), np.float32), z, z, idx, mat))

    def point(self, bone, off=(0.0, 0.0, 0.0)):
        """window pixel of a spot near a bone (offset in metres: x = her left, y = up, z = her front)"""
        node = self.model.human.get(bone)
        if node is None or self.last_world is None:
            return None
        m = self.model
        o = qrot(qconj(m.rest_wq[node]), (-off[0], off[1], -off[2]) if m.flip else off)
        p = self.last_M @ self.last_world[node] @ np.array((o[0], o[1], o[2], 1.0))
        return self.project(p[:3])

    def apply_expressions(self, weights):
        """weights: {'happy': 0..1, 'blink': ..}  -> morph the face meshes (only when something changed)."""
        m = self.model
        tw = {}
        for name, w in weights.items():
            w = round(clamp(w, 0, 1) * 40) / 40
            if w <= 0:
                continue
            for mesh, idx, bw in m.expr.get(name, ()):
                tw[(mesh, idx)] = min(1.0, tw.get((mesh, idx), 0.0) + w * bw)
        if tw == self.morph:
            return
        changed = {k[0][0] for k in set(tw.items()) ^ set(self.morph.items())}
        self.morph = tw
        gl = self.rend.gl
        for mesh in changed:
            for g in self.by_mesh.get(mesh, ()):
                p = g.src
                pos = p.pos.copy()
                for (mm, idx), w in tw.items():
                    if mm == mesh and idx < len(p.targets) and p.targets[idx] is not None:
                        pos += p.targets[idx] * np.float32(w)
                gl.buffer(0x8892, pos, True, g.vpos)

    def hit(self, img, x, y):
        """what part of her is at window pixel (x, y)?  None = empty space"""
        if img is None or not (0 <= x < img.width and 0 <= y < img.height):
            return None
        if img.getpixel((int(x), int(y)))[3] < 40:
            return None
        s = self.screen
        if "head" in s and "headtop" in s:
            hx, hy = (s["head"][0] + s["headtop"][0]) / 2, (s["head"][1] + s["headtop"][1]) / 2
            r = math.hypot(s["headtop"][0] - s["head"][0], s["headtop"][1] - s["head"][1]) * 0.62
            ux, uy = (s["headtop"][0] - s["head"][0]), (s["headtop"][1] - s["head"][1])
            ul = math.hypot(ux, uy) or 1.0
            dx, dy = x - hx, y - hy
            along = (dx * ux + dy * uy) / ul                       # + toward the top of her head
            across = abs(dx * uy - dy * ux) / ul
            if math.hypot(dx, dy) < r * 1.25:
                if along > r * 0.45:
                    return "headtop"
                if across > r * 0.5 and along < 0:
                    return "cheek"
                return "face"
        for b in ("leftHand", "rightHand"):
            if b in s and math.hypot(x - s[b][0], y - s[b][1]) < 0.09 * self.scale_hint:
                return "hand"
        return "body"

    scale_hint = 260.0

    def draw(self, state, w, h, scale, anchor, shadow=True):
        """animate + render one frame -> RGBA picture"""
        pose = self.anim.pose(state)
        pose["trail"] = list(self.trail) if pose["sword"] else None
        self.scale_hint = scale
        img = self.rend.render(self, pose, w, h, scale, anchor, shadow)
        if pose["slashing"] and self.sword_pts:
            self.trail = (self.trail + [self.sword_pts])[-7:]
        elif self.trail:
            self.trail = self.trail[1:] if pose["sword"] else []
        return img


# =========================================================================== procedural animation
# arm poses for the LEFT arm as (upper-arm direction, forearm direction, fist?) in chest space:
# x = toward her left, y = up, z = toward her front.  The right arm mirrors x.
ARM = {
    "down": ((0.16, -1, 0.02), (0.10, -1, 0.14), 0),
    "hips": ((0.62, -0.75, -0.2), (-0.72, -0.42, 0.34), 1),
    "wave": ((0.78, 0.30, 0.12), (0.22, 1, 0.12), 0),
    "up": ((0.42, 1, 0.06), (0.16, 1, 0.08), 0),
    "flail": ((0.75, 0.55, 0.1), (0.35, 1, 0.1), 0),
    "cheek": ((0.30, -0.85, 0.48), (-0.16, 0.95, 0.30), 0),
    "hug": ((0.26, -0.86, 0.42), (-0.92, 0.14, 0.36), 0),
    "cross": ((0.26, -0.86, 0.42), (-0.92, 0.14, 0.36), 0),
    "hold": ((0.20, -0.86, 0.36), (-0.34, 0.22, 0.92), 0),
    "umbrella": ((0.20, -0.86, 0.36), (-0.1, 0.62, 0.78), 1),
    "fists": ((0.34, -0.92, 0.04), (0.30, -0.9, 0.30), 1),
    "cover": ((0.24, -0.62, 0.74), (-0.26, 0.95, 0.16), 0),
    "mouth": ((0.24, -0.72, 0.66), (-0.32, 0.90, 0.24), 0),
    "chin": ((0.20, -0.86, 0.46), (-0.34, 0.88, 0.34), 0),
    "peace": ((0.60, -0.50, 0.42), (0.02, 1, 0.26), 0),
    "twirl": ((0.55, -0.55, 0.36), (-0.12, 1, 0.16), 0),
    "dryer": ((0.66, -0.2, 0.36), (-0.1, 1, 0.1), 1),
    "type": ((0.14, -0.82, 0.56), (-0.04, -0.12, 1), 0),
    "throw": ((0.30, 0.50, 0.80), (0.16, 0.62, 0.78), 0),
    "reach": ((0.24, 1, 0.02), (-0.26, 1, 0.02), 0),
    "cart": ((0.62, 0.80, 0), (0.62, 0.80, 0), 0),
    "ledge": ((0.30, -1, -0.14), (0.26, -1, 0.02), 0),
    "tuck": ((0.20, -0.62, 0.76), (-0.30, -0.36, 0.88), 0),
}
# sword routine for the right arm: (time, upper-arm dir, forearm dir, wrist pitch, chest twist, slashing?)
SWORD = [
    (0.00, (-0.25, -0.80, 0.50), (0.10, -0.10, 1.00), -35, 0, 0),
    (0.35, (-0.25, -0.80, 0.50), (0.10, -0.10, 1.00), -35, 0, 0),
    (0.80, (-0.40, 0.75, 0.30), (0.05, 1.00, -0.15), -70, -14, 0),
    (0.98, (-0.10, -0.45, 0.85), (0.55, -0.45, 0.70), 15, 20, 1),
    (1.35, (-0.10, -0.45, 0.85), (0.55, -0.45, 0.70), 15, 18, 0),
    (1.65, (-0.85, 0.10, 0.20), (-0.60, 0.30, -0.60), -20, -24, 0),
    (1.83, (0.10, -0.30, 0.90), (0.80, -0.05, 0.55), 0, 24, 1),
    (2.25, (0.10, -0.30, 0.90), (0.80, -0.05, 0.55), 0, 20, 0),
    (2.60, (-0.35, 0.80, 0.25), (0.00, 1.00, -0.20), -75, -6, 0),
    (2.76, (-0.15, -0.35, 0.90), (0.00, -0.50, 0.85), 25, 8, 1),
    (3.20, (-0.15, -0.35, 0.90), (0.00, -0.50, 0.85), 25, 6, 0),
    (3.60, (-0.25, -0.80, 0.50), (0.10, -0.10, 1.00), -35, 0, 0),
    (4.10, (-0.25, -0.80, 0.50), (0.10, -0.10, 1.00), -35, 0, 0),
]
UPRIGHT = ("stand", "walk", "run", "dance", "katana", "stretch", "custom")
FLAT = ("lie", "crawl", "pushup", "swim", "cartwheel")
_FINGERS = [s + f + j for s in ("left", "right") for f in ("Index", "Middle", "Ring", "Little")
            for j in ("Proximal", "Intermediate", "Distal")]


class State:
    """What the mascot is doing right now (filled in by kiko_mascot.py)."""
    mode = "stand"
    now = 0.0
    dt = 0.016
    walk_dir = 1
    walk_phase = 0.0
    crawl_phase = 0.0
    at = 0.0                 # seconds since the current action began
    beat = 0.0               # dance clock
    air = None               # "jump" / "flip"
    spin = 0.0               # degrees, for flips and cartwheels
    pose_L = pose_R = "down"
    lean = tilt = 0.0
    gaze = (0.0, 0.0)
    wvx = wvy = 0.0
    asleep = False
    typing = False
    dip = 0.0                # push-up depth 0..1
    slashing = False
    expr = None
    custom = None            # free pose parameters (see Animator, mode 'custom')


class Animator:
    def __init__(self, model):
        self.m = model
        self.rest = model.hrest
        self.Qs = {}
        self.yaw = 0.0
        self.Rb = ID
        self.pivot = (0.0, self.rest["hips"][1], 0.0)
        self.lift = (0.0, 0.0, 0.0)
        self.trail = []
        self.has = lambda b: b in model.human
        r = self.rest
        self.hip_y = r["hips"][1]
        self.thigh = math.dist(r["leftUpperLeg"], r["leftLowerLeg"])
        self.shin = math.dist(r["leftLowerLeg"], r["leftFoot"]) if "leftFoot" in r else self.thigh
        self.l1 = math.dist(r["leftUpperArm"], r["leftLowerArm"])
        self.l2 = math.dist(r["leftLowerArm"], r["leftHand"]) if "leftHand" in r else self.l1
        self.sh_y = r["leftUpperArm"][1]
        self.settled = True

    # ---- helpers
    def fk(self, Q):
        pos, acc = {}, {}
        rest = self.rest
        for b in self.m.horder:
            p = self.m.hparent[b]
            if p is None:
                pos[b], acc[b] = rest[b], Q.get(b, ID)
            else:
                pos[b] = vadd(pos[p], qrot(acc[p], vsub(rest[b], rest[p])))
                acc[b] = qmul(acc[p], Q.get(b, ID))
        return pos, acc

    def to_w(self, p, Rb, pivot, lift):
        return vadd(vadd(qrot(Rb, vsub(p, pivot)), pivot), lift)

    def torso(self, Q, q_low, q_high):
        """spread a bend over the spine"""
        Q["spine"] = q_low
        if self.has("chest"):
            Q["chest"] = q_high
        else:
            Q["spine"] = qmul(q_low, q_high)

    def set_arm(self, Q, side, u, f, acc, Rb, world=False, hand=None):
        up, lo, ha = side + "UpperArm", side + "LowerArm", side + "Hand"
        r = self.rest
        par = self.m.hparent[up]
        if world:
            inv = qconj(qmul(Rb, acc[par]))
            u, f = qrot(inv, u), qrot(inv, f)
        d0 = vnorm(vsub(r[lo], r[up]))
        d1 = vnorm(vsub(r[ha], r[lo])) if ha in r else d0
        qu = qarc(d0, vnorm(u))
        Q[up] = qu
        Q[lo] = qarc(d1, qrot(qconj(qu), vnorm(f)))
        if ha in r:
            Q[ha] = hand or ID

    def ik(self, s, t, pole):
        """two-bone reach from shoulder s to target t -> (upper dir, forearm dir)"""
        l1, l2 = self.l1, self.l2
        v = vsub(t, s)
        d = clamp(math.sqrt(vdot(v, v)), abs(l1 - l2) + 1e-3, (l1 + l2) * 0.999)
        n = vnorm(v)
        a = (l1 * l1 - l2 * l2 + d * d) / (2 * d)
        hgt = math.sqrt(max(0.0, l1 * l1 - a * a))
        pp = vsub(pole, vmul(n, vdot(pole, n)))
        pp = vnorm(pp) if vdot(pp, pp) > 1e-8 else (0, 0, -1)
        el = vadd(vadd(s, vmul(n, a)), vmul(pp, hgt))
        return vsub(el, s), vsub(vadd(s, vmul(n, d)), el)

    def legs(self, Q, l_hip, l_knee, r_hip, r_knee, spread=2.5, foot=0.0):
        Q["leftUpperLeg"] = qmul(rz(spread), rx(l_hip))
        Q["rightUpperLeg"] = qmul(rz(-spread), rx(r_hip))
        Q["leftLowerLeg"], Q["rightLowerLeg"] = rx(l_knee), rx(r_knee)
        if foot:
            Q["leftFoot"] = Q["rightFoot"] = rx(foot)

    # ---- the pose for this frame
    def pose(self, s):
        Q = {}
        t, d, mode = s.now, (1 if s.walk_dir > 0 else -1), s.mode
        r = self.rest
        yaw, Rb, pivot, lift = 0.0, ID, (0.0, self.hip_y, 0.0), [0.0, 0.0, 0.0]
        ground = mode in UPRIGHT
        arms = {"left": None, "right": None}             # None -> use the named pose
        head = ID
        spin = False
        sway = math.sin(t * 0.9)
        low, high = rz(sway * 1.2 - s.lean * 0.35), qmul(rx(math.sin(t * 1.7) * 1.3), rz(-s.lean * 0.35))
        hips = rz(-sway * 1.0)
        counter = True
        fist = {"left": 0, "right": 0}
        air_y, sword_at = 0.0, None

        if mode == "walk":
            ph = s.walk_phase
            yaw = 62.0 * d
            sn, cs = math.sin(ph), math.cos(ph)
            self.legs(Q, -24 * sn, 7 + 42 * max(0.0, cs), 24 * sn, 7 + 42 * max(0.0, -cs), 2, 0)
            Q["leftFoot"], Q["rightFoot"] = rx(-10 * sn), rx(10 * sn)
            low = qmul(ry(-5 * sn), low)
            hips = qmul(ry(5 * sn), rz(3 * cs))
            for side, k in (("left", -sn), ("right", sn)):
                arms[side] = ((0.14, -1, 0.42 * k), (0.08, -1, 0.42 * k + 0.22), False)
        elif mode == "run":
            ph = s.walk_phase
            yaw = 76.0 * d
            sn, cs = math.sin(ph), math.cos(ph)
            self.legs(Q, -14 - 44 * sn, 16 + 86 * max(0.0, cs), -14 + 44 * sn, 16 + 86 * max(0.0, -cs), 2, 0)
            Rb, pivot = rx(13), (0.0, 0.0, 0.0)
            lift[1] += 0.045 * abs(cs)
            low = qmul(ry(-9 * sn), low)
            hips = ry(8 * sn)
            for side, k in (("left", -sn), ("right", sn)):
                arms[side] = ((0.16, -0.9, 0.75 * k - 0.1), (0.0, 0.35 + 0.5 * k, 0.9), False)
                fist[side] = 1
        elif mode == "sit":
            sw = math.sin(t * 2.1)
            self.legs(Q, -74, 72 + 9 * sw, -74, 72 - 9 * sw, 1.0, 12)
            lift[1] = -self.hip_y + 0.085
            yaw = 54.0 * d                                    # she sits side-on, looking over at you
            low = qmul(rx(-3), low)
            if not s.typing:
                for side in arms:
                    if getattr(s, "pose_" + side[0].upper()) == "down":
                        arms[side] = ARM["ledge"][:2] + (False,)
        elif mode == "held":
            sw = math.sin(t * 5.5)
            self.legs(Q, -8 + 10 * sw, 28 + 8 * sw, -8 - 10 * sw, 28 - 8 * sw, 5, 30)
            Rb = rz(clamp(s.wvx * 0.03, -28, 28))
            pivot = (0.0, r["head"][1], 0.0)
            for i, side in enumerate(arms):
                k = math.sin(t * 6 + i * 2.2) * 0.25
                arms[side] = ((0.8, 0.45 + k, 0.1), (0.45, 1, 0.15 + k), False)
        elif mode == "fall" and s.air == "jump":
            self.legs(Q, -26, 84, -18, 76, 3, 30)
        elif mode == "fall" and s.air == "flip":
            yaw = 78.0 * d
            self.legs(Q, -104, 122, -100, 118, 4, 20)
            Rb, spin = rx(-abs(s.spin)), True
            low = high = rx(18)
            for side in arms:
                arms[side] = ARM["tuck"][:2] + (False,)
            counter = False
        elif mode == "fall":
            k1, k2 = math.sin(t * 13), math.sin(t * 13 + 2)
            self.legs(Q, -22 + 20 * k1, 40 + 18 * k2, -22 - 20 * k1, 40 - 18 * k2, 7, 25)
            Rb = rz(clamp(s.wvx * 0.02, -20, 20))
            for i, side in enumerate(arms):
                k = math.sin(t * 14 + i * 2.4) * 0.35
                arms[side] = ((0.75, 0.55 + k, 0.1), (0.35, 1, 0.1 + k), False)
        elif mode == "dance":
            b = s.beat
            s1, s2 = math.sin(math.pi * b), math.sin(math.pi * b / 2)
            yaw = 30.0 * s2
            self.legs(Q, -20 * max(0, s1), 34 * max(0, s1) + 8, -20 * max(0, -s1), 34 * max(0, -s1) + 8, 5, 0)
            hips = rz(8 * s1)
            low, high = qmul(ry(9 * s1), rz(-5 * s1)), rz(-4 * s1)
            arms["left"] = ((0.62, 0.55 + 0.35 * s1, 0.18), (0.22 + 0.3 * math.sin(2 * math.pi * b), 1, 0.12), False)
            arms["right"] = ((0.62, 0.55 - 0.35 * s1, 0.18), (0.22 - 0.3 * math.sin(2 * math.pi * b), 1, 0.12),
                             False)
            lift[1] += 0.02 * abs(math.sin(math.pi * b))
        elif mode == "stretch":
            k = math.sin(s.at * 1.7)
            self.legs(Q, 0, 0, 0, 0, 6, 0)
            low, high = rz(-8 * k), rz(-9 * k)
            for side in arms:
                arms[side] = ARM["reach"][:2] + (False,)
        elif mode == "katana":
            yaw = -22.0
            self.legs(Q, -10, 16, 6, 12, 11, 0)
            arms["left"] = ARM["hips"][:2] + (False,)
            fist["left"] = fist["right"] = 1
        elif mode == "lie":
            Rb = rz(90)
            lift[1] = 0.135 - self.hip_y
            self.legs(Q, -10, 20, -4, 12, 1, 20)
            low = high = rx(6)
            head = rz(10)
            arms["left"] = ((0.10, -0.50, 0.85), (-0.30, 0.78, 0.50), False)
            arms["right"] = ((0.20, -0.30, 0.90), (-0.20, 0.86, 0.40), False)
            counter = False
        elif mode == "crawl":
            ph = s.crawl_phase
            yaw = 68.0 * d
            hip_h = self.thigh + 0.055
            pitch = 90 - math.degrees(math.asin(clamp(((self.l1 + self.l2) * 0.9 - hip_h)
                                                      / max(0.1, self.sh_y - self.hip_y), -0.5, 0.6)))
            Rb = rx(pitch)
            lift[1] = hip_h - self.hip_y
            sn = math.sin(ph)
            self.legs(Q, -pitch - 15 * sn, 84 + 8 * sn, -pitch + 15 * sn, 84 - 8 * sn, 3, 40)
            head = rx(-48)
            counter = False
            arms["left"], arms["right"] = ("ik", 0.07 * sn, None), ("ik", -0.07 * sn, None)
        elif mode == "pushup":
            yaw = 64.0 * d
            arm_h = (self.l1 + self.l2) * (0.92 - 0.52 * clamp(s.dip, 0, 1))
            pitch = 90 - math.degrees(math.asin(clamp(arm_h / max(0.3, self.sh_y), 0.05, 0.9)))
            Rb, pivot = rx(pitch), (0.0, 0.02, 0.0)
            lift[0] = -math.sin(math.radians(self.yaw)) * self.hip_y * 0.75      # keep her middle over the spot
            self.legs(Q, 0, 0, 0, 0, 2, -55)
            head = rx(-36)
            counter = False
            arms["left"] = arms["right"] = ("ik", 0.0, (0.5, 0.25, -1.0))
        elif mode == "swim":
            yaw = 72.0 * d
            Rb = rx(84)
            lift[1] = 0.95 - self.hip_y + 0.03 * math.sin(t * 2.2)
            k = math.sin(t * 11)
            self.legs(Q, -4 + 15 * k, 10 + 8 * max(0, -k), -4 - 15 * k, 10 + 8 * max(0, k), 3, 45)
            head = rx(-42)
            counter = False
            for i, side in enumerate(arms):
                th = t * 4.2 + i * math.pi
                arms[side] = ((0.18, math.cos(th), math.sin(th)), (0.08, math.cos(th - 0.4), math.sin(th - 0.4)),
                              False)
        elif mode == "cartwheel":
            Rb, spin = rz(-s.spin), True
            lift[1] = 0.05 * math.sin(math.radians(s.spin) / 2) ** 2
            self.legs(Q, 0, 4, 0, 4, 30, 30)
            for side in arms:
                arms[side] = ARM["cart"][:2] + (False,)
            counter = False
        elif mode == "custom":                               # any pose, described by numbers (degrees)
            c = s.custom or {}
            g = c.get
            yaw = g("yaw", 0.0) * d
            if "turn" in c:                                  # spins: set the heading directly
                self.yaw = yaw = (g("turn") * d) % 360.0
            self.legs(Q, g("lh", 0), g("lk", 1.5), g("rh", 0), g("rk", 1.5), g("spread", 2.5), 0)
            Q["leftFoot"] = Q["rightFoot"] = rx(g("foot", 0))
            bend, tw, sd = g("bend", 0), g("twist", 0), g("side", 0)
            low = qmul(rx(bend * .55), qmul(ry(tw * .5), rz(sd * .5 + sway * 1.2)))
            high = qmul(rx(bend * .45), qmul(ry(tw * .5), rz(sd * .5)))
            hips = qmul(ry(g("hip", 0)), rz(-sway))
            if g("pitch") or g("roll"):
                Rb = qmul(rz(g("roll", 0)), rx(g("pitch", 0)))
            air_y = g("air", 0.0)
            head = qmul(qmul(ry(g("hturn", 0)), rx(g("nod", 0))), rz(g("hside", 0)))
            counter = False
            for side, key in (("left", "la"), ("right", "ra")):
                v = g(key)
                arms[side] = ((v[0], v[1], v[2]), (v[3], v[4], v[5]), False) if v else ARM["down"][:2] + (False,)
            fist["left"] = fist["right"] = 1 if g("fist") else 0
            sword_at = g("sword_at")
        else:                                                # standing still
            self.legs(Q, 0, 1.5, 0, 1.5, 2.5, 0)

        sword_hand, slash_flag = None, False
        if mode == "katana" or sword_at is not None:
            at = clamp(s.at if mode == "katana" else sword_at, 0, SWORD[-1][0])
            i = 0
            while i < len(SWORD) - 2 and at > SWORD[i + 1][0]:
                i += 1
            k0, k1 = SWORD[i], SWORD[i + 1]
            f = ease((at - k0[0]) / max(1e-6, k1[0] - k0[0]))
            arms["right"] = (vlerp(k0[1], k1[1], f), vlerp(k0[2], k1[2], f), True)   # already right-arm values
            sword_hand = rx(k0[3] + (k1[3] - k0[3]) * f)
            tw = k0[4] + (k1[4] - k0[4]) * f
            low, high = ry(tw * 0.5), qmul(ry(tw * 0.5), rx(4))
            slash_flag = bool(k1[5])

        Q["hips"] = hips
        self.torso(Q, low, high)
        gx, gy = s.gaze
        if counter:
            turn = clamp(-yaw * 0.5, -42, 42)
            head = qmul(qmul(ry(turn * 0.6 + clamp(gx * 2.0, -20, 20)),
                             rx(clamp(gy * 2.0, -14, 14) + (16 if s.asleep and mode != "lie" else 0))),
                        rz(clamp(-s.tilt * 0.8, -14, 14)))
            Q["neck"] = ry(turn * 0.4)
        if self.has("neck") or True:
            Q["head"] = head

        # ease from the previous frame so changes of pose are never sudden
        kq = 1.0 if not self.Qs else min(1.0, s.dt * 20)
        for b, q in Q.items():
            self.Qs[b] = qnlerp(self.Qs.get(b, q), q, kq)
        Qs = self.Qs
        kb = min(1.0, s.dt * 9)
        if spin:
            self.Rb = Rb
        else:
            if abs(self.Rb[3]) < 0.2 and abs(Rb[3]) > 0.9:    # just finished a full turn
                self.Rb = Rb
            self.Rb = qnlerp(self.Rb, Rb, kb)
        close = abs(vdot(self.Rb[:3], Rb[:3]) + self.Rb[3] * Rb[3]) > 0.9995
        self.settled = not spin and (close or (abs(self.Rb[3]) > 0.976 and abs(Rb[3]) > 0.976))
        self.pivot = vlerp(self.pivot, pivot, kb)
        dy = yaw - self.yaw
        self.yaw += dy * min(1.0, s.dt * (7 if abs(dy) < 100 else 12))
        Rb, pivot = self.Rb, self.pivot

        pos, acc = self.fk(Qs)
        if ground:                                           # keep the lower foot on the floor
            lows = [self.to_w(pos[b], Rb, pivot, (0, 0, 0))[1] - r[b][1]
                    for b in ("leftFoot", "rightFoot", "leftToes", "rightToes") if b in pos]
            if lows:
                lift[1] -= min(lows)
        lift[1] += air_y
        self.lift = vlerp(self.lift, tuple(lift), 1.0 if (ground or spin) else min(1.0, s.dt * 10))
        lift = self.lift

        for side in ("left", "right"):
            sg = 1 if side == "left" else -1
            spec = arms[side]
            name = getattr(s, "pose_" + side[0].upper(), "down")
            hand = None
            if spec is None:
                u, f, fs = ARM.get(name, ARM["down"])
                fist[side] = fist[side] or fs
                u, f = (u[0] * sg, u[1], u[2]), (f[0] * sg, f[1], f[2])
                if name == "wave":
                    f = (f[0] + 0.38 * math.sin(t * 9), f[1], f[2])
                elif name == "type":
                    f = (f[0], f[1] + 0.10 * math.sin(t * 19 + sg), f[2])
                elif name in ("twirl", "dryer"):
                    f = (f[0] + 0.12 * math.sin(t * 6), f[1], f[2] + 0.1 * math.cos(t * 6))
                elif name == "flail":
                    f = (f[0] + 0.3 * math.sin(t * 13 + sg), f[1], f[2])
                self.set_arm(Qs_new := {}, side, u, f, acc, Rb)
            elif spec[0] == "ik":
                up = side + "UpperArm"
                sw_ = self.to_w(pos[up], Rb, pivot, lift)
                fwd = spec[1]
                tgt = (sw_[0] + sg * 0.02, 0.012, sw_[2] + 0.02 + fwd)
                pole = spec[2] or (0.3, 0.35, -1.0)
                u, f = self.ik(sw_, tgt, (pole[0] * sg, pole[1], pole[2]))
                self.set_arm(Qs_new := {}, side, u, f, acc, Rb, world=True, hand=rx(-70))
            else:
                u, f = spec[0], spec[1]
                if not spec[2]:
                    u, f = (u[0] * sg, u[1], u[2]), (f[0] * sg, f[1], f[2])
                if side == "right" and sword_hand:
                    hand = sword_hand
                self.set_arm(Qs_new := {}, side, u, f, acc, Rb, hand=hand)
            ka = 1.0 if side + "UpperArm" not in self.Qs else min(1.0, s.dt * (30 if mode == "katana" else 16))
            for b, q in Qs_new.items():
                self.Qs[b] = qnlerp(self.Qs.get(b, q), q, ka)
            curl = 72 if fist[side] else 14
            for fb in _FINGERS:
                if fb.startswith(side) and fb in self.m.human:
                    self.Qs[fb] = qnlerp(self.Qs.get(fb, ID), rz(-curl * sg), min(1.0, s.dt * 12))

        M = trs(lift, ry(self.yaw)) @ trs(pivot, ID) @ trs((0, 0, 0), Rb) @ trs(vmul(pivot, -1), ID)
        if self.m.flip:
            M = M @ np.diag((-1.0, 1.0, -1.0, 1.0))
        return dict(Q=dict(self.Qs), M=M, sword=mode == "katana" or sword_at is not None, expr=s.expr,
                    yaw=self.yaw,
                    umbrella=s.pose_R == "umbrella" and mode in ("stand", "walk", "sit", "fall", "held"),
                    slashing=(mode == "katana" and s.slashing) or (mode == "custom" and slash_flag))


# =========================================================================== anime effects (painted over the picture)
FXCOL = {"yellow": (255, 226, 70), "gold": (255, 200, 60), "pink": (255, 105, 165), "cyan": (90, 220, 255),
         "white": (255, 255, 255), "red": (255, 70, 60), "blue": (80, 130, 255), "green": (110, 240, 120),
         "purple": (185, 110, 255), "orange": (255, 150, 50)}


def fxcol(c):
    return FXCOL.get(c, c) if not isinstance(c, str) or c in FXCOL else (255, 255, 255)


def _heart(cx, cy, r, n=28):
    pts = []
    for i in range(n):
        t = 2 * math.pi * i / n
        x = 16 * math.sin(t) ** 3
        y = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
        pts.append((cx + x * r / 17.0, cy + y * r / 17.0))
    return pts


class FXLayer:
    """Glows, lightning, slash arcs, beams, shock rings, hearts and sparks, drawn over (or under) the 3D picture."""

    def __init__(self):
        self.parts = []
        self.lite = False                                    # set when the effects are too slow for this PC
        self.rng = random.Random()

    # -- helpers
    def bolt(self, p0, p1, rough=0.22, depth=5, branches=2):
        r = self.rng
        pts = [p0, p1]
        for _ in range(depth):
            new = [pts[0]]
            for a, b in zip(pts, pts[1:]):
                dx, dy = b[0] - a[0], b[1] - a[1]
                L = math.hypot(dx, dy) or 1.0
                off = (r.random() - .5) * 2 * L * rough
                new += [((a[0] + b[0]) / 2 - dy / L * off, (a[1] + b[1]) / 2 + dx / L * off), b]
            pts = new
        out = [pts]
        for _ in range(branches):
            if len(pts) < 6:
                break
            i = r.randrange(2, len(pts) - 2)
            a = pts[i]
            L = math.dist(p0, p1) * r.uniform(.18, .35)
            ang = math.atan2(p1[1] - p0[1], p1[0] - p0[0]) + r.uniform(-1.0, 1.0)
            out.append(self.bolt(a, (a[0] + math.cos(ang) * L, a[1] + math.sin(ang) * L), rough, 3, 0)[0])
        return out

    def draw_bolt(self, over, glow, p0, p1, col, w=3.0, **kw):
        c = fxcol(col)
        for k, line in enumerate(self.bolt(p0, p1, **kw)):
            ww = w if k == 0 else w * .6
            glow.line(line, fill=c + (170,), width=int(ww * 4), joint="curve")
            over.line(line, fill=c + (255,), width=max(1, int(ww)), joint="curve")
            over.line(line, fill=(255, 255, 255, 255), width=max(1, int(ww * .45)), joint="curve")

    def emit(self, kind, x, y, n, col="white", spread=1.0, speed=300.0, size=8.0, life=0.9, target=None):
        r = self.rng
        for _ in range(int(n) + (1 if r.random() < n - int(n) else 0)):
            a = r.uniform(0, 2 * math.pi)
            sp = speed * r.uniform(.35, 1.0) * spread
            vx, vy = math.cos(a) * sp, math.sin(a) * sp
            px, py = x, y
            if kind == "in":                                  # energy gathering toward a point
                px, py = x + math.cos(a) * speed, y + math.sin(a) * speed
                L = life
                vx, vy = (target[0] - px) / L, (target[1] - py) / L
            elif kind == "heart":
                vy = -abs(vy) * .8 - 40
            elif kind == "drip":
                vx, vy = vx * .15, 20
            self.parts.append([px, py, vx, vy, life * r.uniform(.7, 1.15), 0.0, kind, col, size * r.uniform(.6, 1.2)])

    def step_parts(self, over, dt):
        keep = []
        for p in self.parts:
            p[5] += dt
            if p[5] >= p[4]:
                continue
            k = p[5] / p[4]
            kind = p[6]
            if kind == "spark":
                p[3] += 520 * dt
            elif kind == "drip":
                p[3] += 260 * dt
            elif kind == "heart":
                p[2] += math.sin(p[5] * 7 + p[0]) * 40 * dt
            elif kind == "dust":
                p[3] -= 40 * dt
            p[0] += p[2] * dt
            p[1] += p[3] * dt
            keep.append(p)
            c = fxcol(p[7])
            a = int(255 * (1 - k) ** .6)
            sz = p[8]
            if kind == "spark":
                over.line([(p[0], p[1]), (p[0] - p[2] * .035, p[1] - p[3] * .035)], fill=c + (a,), width=max(1, int(sz / 3)))
            elif kind in ("heart", "drip"):
                over.polygon(_heart(p[0], p[1], sz * (1.0 + (.3 if kind == "heart" else 0) * k)), fill=c + (a,),
                             outline=(255, 255, 255, a))
            elif kind == "in":
                over.ellipse((p[0] - sz / 2, p[1] - sz / 2, p[0] + sz / 2, p[1] + sz / 2), fill=c + (a,))
            else:                                            # dust
                s_ = sz * (1 + k * 1.5)
                over.ellipse((p[0] - s_, p[1] - s_ * .7, p[0] + s_, p[1] + s_ * .7), fill=c + (int(a * .45),))
        self.parts = keep[-420:]

    def draw_enemy(self, do, dg, c):
        S, x, y = c.get("S", 1.0), c["x"], c["y"]
        dead = c.get("dead", 0.0)
        if dead >= 1:
            return
        t, hurt = c.get("t", 0.0), c.get("hurt", 0.0)
        sc = (1.0 - dead * .9) * (1 + .04 * math.sin(t * 5))
        al = int(255 * (1 - dead))
        r = 92 * S * sc
        sq = 1.0 + .06 * math.sin(t * 5 + 1)
        cy = y - r * .95
        body = (46, 30, 78) if hurt < .1 else (255, 255, 255)
        rim = (190, 90, 255)
        dg.ellipse((x - r * 1.35, cy - r * 1.2, x + r * 1.35, cy + r * 1.2), fill=rim + (int(70 * (1 - dead)),))
        do.ellipse((x - r * .9, y - r * .12, x + r * .9, y + r * .08), fill=(0, 0, 0, int(70 * (1 - dead))))
        for sgn in (-1, 1):                                # little horns
            do.polygon([(x + sgn * r * .45, cy - r * .85), (x + sgn * r * .8, cy - r * 1.5), (x + sgn * r * .85, cy - r * .6)],
                       fill=body + (al,))
        do.ellipse((x - r, cy - r * sq, x + r, cy + r * .95), fill=body + (al,), outline=rim + (al,), width=max(2, int(3 * S)))
        f = c.get("face", 1)
        for sgn in (-1, 1):
            ex = x + sgn * r * .38 + f * r * .08
            ey = cy - r * .1
            do.ellipse((ex - r * .21, ey - r * .25, ex + r * .21, ey + r * .25), fill=(255, 255, 255, al))
            do.ellipse((ex - r * .09 + f * r * .06, ey - r * .1, ex + r * .09 + f * r * .06, ey + r * .14),
                       fill=(255, 60, 120, al))
            do.line([(ex - sgn * r * .26, ey - r * .42 + sgn * r * .1), (ex + sgn * r * .2, ey - r * .26 - sgn * r * .08)],
                    fill=(20, 10, 40, al), width=max(2, int(4 * S)))
        do.arc((x - r * .3, cy + r * .2, x + r * .3, cy + r * .55), 200, 340, fill=(255, 255, 255, al), width=max(2, int(3 * S)))
        if dead < .3:                                       # HP bar
            bw, bh = 120 * S, 11 * S
            bx, by = x - bw / 2, cy - r * 1.75
            mx = max(1, c.get("mx", 1))
            do.rectangle((bx - 2, by - 2, bx + bw + 2, by + bh + 2), fill=(20, 10, 40, 220))
            fw = bw * clamp(c.get("hp", 0) / mx, 0, 1)
            if fw > 0:
                do.rectangle((bx, by, bx + fw, by + bh), fill=(255, 90, 130, 255))

    # -- one frame
    def apply(self, img, dt, cmds):
        if not cmds and not self.parts:
            return img
        W, H = img.size
        over = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        do, dg = ImageDraw.Draw(over), ImageDraw.Draw(glow)
        under = None
        flash = None
        for c in cmds:
            k = c["k"]
            col = c.get("col", "white")
            cc = fxcol(col)
            if k == "aura":                                   # blurred copy of her outline, made at 1/4 size (fast)
                a = img.split()[3]
                q = 8 if self.lite else 4
                kk = c.get("a", 1.0)
                rad = max(1.0, c.get("r", 14) * c.get("S", 1.0) / q)
                small = a.reduce(q)
                halo = small.filter(ImageFilter.GaussianBlur(rad * .9)).point(lambda v, g=kk: int(min(255, v * 3.4 * g)))
                core = small.filter(ImageFilter.GaussianBlur(1.0)).point(lambda v, g=kk: int(min(255, v * .6 * g)))
                layer = Image.new("RGBA", (W, H), cc + (0,))
                layer.putalpha(halo.resize((W, H), Image.BILINEAR))
                l2 = Image.new("RGBA", (W, H), (255, 255, 255, 0))
                l2.putalpha(core.resize((W, H), Image.BILINEAR))
                under = layer if under is None else Image.alpha_composite(under, layer)
                under = Image.alpha_composite(under, l2)
            elif k == "bolt":
                self.draw_bolt(do, dg, c["p0"], c["p1"], col, c.get("w", 3), rough=c.get("rough", .22),
                               branches=c.get("br", 2))
            elif k == "crackle":                              # little bolts jumping around the body
                for _ in range(c.get("n", 3)):
                    x, y = c["pts"][self.rng.randrange(len(c["pts"]))]
                    L = c.get("len", 80)
                    ang = self.rng.uniform(0, 2 * math.pi)
                    self.draw_bolt(do, dg, (x, y), (x + math.cos(ang) * L, y + math.sin(ang) * L), col,
                                   c.get("w", 2), depth=4, branches=1)
            elif k == "slash":                                # crescent sweep
                cx, cy, R = c["c"]
                a0, a1, p = c["a0"], c["a1"], c.get("p", 1.0)
                T = c.get("T", 40)
                m = 22
                outer = [(cx + math.cos(math.radians(a0 + (a1 - a0) * p * i / m)) * R,
                          cy + math.sin(math.radians(a0 + (a1 - a0) * p * i / m)) * R * c.get("sq", 1.0))
                         for i in range(m + 1)]
                inner = [(cx + math.cos(math.radians(a0 + (a1 - a0) * p * i / m)) * (R - T * math.sin(math.pi * i / m)),
                          cy + math.sin(math.radians(a0 + (a1 - a0) * p * i / m)) * (R - T * math.sin(math.pi * i / m)) * c.get("sq", 1.0))
                         for i in range(m, -1, -1)]
                al = int(255 * c.get("a", 1.0))
                dg.polygon(outer + inner, fill=cc + (min(255, al),), outline=cc + (al,))
                dg.line(outer, fill=cc + (al,), width=int(T * .6))
                do.polygon(outer + inner, fill=(255, 255, 255, al))
            elif k == "ring":
                x, y = c["c"]
                r_, sq = c["r"], c.get("sq", .3)
                al = int(255 * c.get("a", 1.0))
                bb = (x - r_, y - r_ * sq, x + r_, y + r_ * sq)
                dg.ellipse(bb, outline=cc + (al,), width=int(c.get("w", 8) * 2))
                do.ellipse(bb, outline=(255, 255, 255, al), width=max(1, int(c.get("w", 8) * .5)))
            elif k == "beam":
                x0, y0 = c["p0"]
                dx = c.get("dir", 1)
                L, w, t = c["len"], c["w"], c.get("t", 0.0)
                n = 26
                top, bot = [], []
                for i in range(n + 1):
                    u = i / n
                    wd = w * (.35 + .65 * min(1, u * 5)) * (1 + .14 * math.sin(u * 22 - t * 36))
                    top.append((x0 + dx * L * u, y0 - wd / 2))
                    bot.append((x0 + dx * L * u, y0 + wd / 2))
                poly = top + bot[::-1]
                dg.polygon(poly, fill=cc + (210,))
                for sc, a_ in ((1.0, 255), (.62, 255)):
                    pp = [(x, y0 + (y - y0) * sc) for x, y in poly]
                    do.polygon(pp, fill=(cc if sc == 1.0 else (255, 255, 255)) + (a_,))
            elif k == "ball":
                x, y = c["c"]
                r_ = c["r"]
                dg.ellipse((x - r_ * 1.9, y - r_ * 1.9, x + r_ * 1.9, y + r_ * 1.9), fill=cc + (150,))
                do.ellipse((x - r_, y - r_, x + r_, y + r_), fill=cc + (255,))
                do.ellipse((x - r_ * .6, y - r_ * .6, x + r_ * .6, y + r_ * .6), fill=(255, 255, 255, 255))
            elif k == "bigheart":
                x, y = c["c"]
                al = int(255 * c.get("a", 1.0))
                pts = _heart(x, y, c["r"])
                dg.polygon(pts, fill=cc + (al,))
                do.line(pts + [pts[0]], fill=(255, 255, 255, al), width=max(2, int(c["r"] * .06)))
            elif k == "speed":                                # speed lines streaking behind
                d_ = c.get("dir", 1)
                for _ in range(c.get("n", 14)):
                    y = self.rng.uniform(c.get("y0", 0), c.get("y1", H))
                    x = c.get("x", W / 2) + self.rng.uniform(-60, 360) * -d_
                    L = self.rng.uniform(80, 260)
                    do.line([(x, y), (x - d_ * L, y)], fill=(255, 255, 255, int(200 * c.get("a", 1.0))), width=2)
            elif k == "flash":                                # soft burst of light (never a hard rectangle)
                x, y = c["c"]
                r_, al = c["r"], int(255 * clamp(c.get("a", .6), 0, 1))
                dg.ellipse((x - r_, y - r_, x + r_, y + r_), fill=cc + (al,))
                do.ellipse((x - r_ * .45, y - r_ * .45, x + r_ * .45, y + r_ * .45), fill=(255, 255, 255, int(al * .3)))
            elif k == "enemy":                                # cute dark blob monster with an HP bar
                self.draw_enemy(do, dg, c)
            elif k == "emit":
                self.emit(c["kind"], c["x"], c["y"], c["n"], col, c.get("spread", 1.0), c.get("speed", 300.0),
                          c.get("size", 8.0), c.get("life", .9), c.get("target"))
            elif k == "text":
                pass
        self.step_parts(do, dt)
        # glow: blur a half-size copy of just the area that has something in it, then add it back
        out = img.copy() if under is None else Image.alpha_composite(under, img)
        gb = glow.getbbox()
        if gb:
            pad = 28
            box = (max(0, gb[0] - pad), max(0, gb[1] - pad), min(W, gb[2] + pad), min(H, gb[3] + pad))
            reg = glow.crop(box)
            sm = reg.reduce(4 if self.lite else 2).filter(ImageFilter.GaussianBlur(3 if self.lite else 6))
            out.alpha_composite(sm.resize(reg.size, Image.BILINEAR), (box[0], box[1]))
        ob = over.getbbox()
        if ob:
            out.alpha_composite(over.crop(ob), (ob[0], ob[1]))
        return out


# =========================================================================== the built-in doll
def _capsule(a, b, ra, rb, seg=14, cap=4):
    a, b = np.array(a, np.float64), np.array(b, np.float64)
    ax = b - a
    L = np.linalg.norm(ax) or 1e-6
    ax = ax / L
    e1 = np.cross(ax, (0, 0, 1) if abs(ax[2]) < 0.9 else (1, 0, 0))
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(ax, e1)
    prof = [(-ra * math.sin(th), ra * math.cos(th)) for th in np.linspace(math.pi / 2, 0, cap + 1)] + \
           [(L + rb * math.sin(th), rb * math.cos(th)) for th in np.linspace(0, math.pi / 2, cap + 1)]
    pos = []
    for tt, rr in prof:
        for k in range(seg):
            an = 2 * math.pi * k / seg
            pos.append(a + ax * tt + (e1 * math.cos(an) + e2 * math.sin(an)) * rr)
    idx = []
    for i in range(len(prof) - 1):
        for k in range(seg):
            p0, p1 = i * seg + k, i * seg + (k + 1) % seg
            idx += [p0, p0 + seg, p1, p1, p0 + seg, p1 + seg]
    return np.array(pos, np.float32), np.array(idx, np.uint32)


def _ellipsoid(c, r, seg=18, rings=12, keep=None):
    pos, idx = [], []
    for i in range(rings + 1):
        ph = math.pi * i / rings
        for k in range(seg):
            an = 2 * math.pi * k / seg
            pos.append((c[0] + r[0] * math.sin(ph) * math.sin(an), c[1] + r[1] * math.cos(ph),
                        c[2] + r[2] * math.sin(ph) * math.cos(an)))
    for i in range(rings):
        for k in range(seg):
            p0, p1 = i * seg + k, i * seg + (k + 1) % seg
            idx += [p0, p0 + seg, p1, p1, p0 + seg, p1 + seg]
    pos, idx = np.array(pos, np.float32), np.array(idx, np.uint32)
    if keep:
        tri = idx.reshape(-1, 3)
        cen = pos[tri].mean(axis=1)
        idx = tri[np.array([keep(*p) for p in cen])].reshape(-1)
    return pos, idx


def _lathe(stations, seg=18):
    """vertical body of revolution with an oval cross-section: stations = (y, rx, rz, z offset)"""
    pos, idx = [], []
    st = [(stations[0][0], 0.001, 0.001, stations[0][3])] + list(stations) + \
         [(stations[-1][0], 0.001, 0.001, stations[-1][3])]
    for y, a, b, zo in st:
        for k in range(seg):
            an = 2 * math.pi * k / seg
            pos.append((a * math.sin(an), y, zo + b * math.cos(an)))
    for i in range(len(st) - 1):
        for k in range(seg):
            p0, p1 = i * seg + k, i * seg + (k + 1) % seg
            idx += [p0, p1, p0 + seg, p1, p1 + seg, p0 + seg]
    return np.array(pos, np.float32), np.array(idx, np.uint32)


def _disc(cx, cy, a, b, zf, eps, seg=20):
    """a flat oval that hugs the face: zf(x, y) gives the face surface"""
    pos = [(cx, cy, zf(cx, cy) + eps)] + [
        (cx + a * math.cos(t), cy + b * math.sin(t), zf(cx + a * math.cos(t), cy + b * math.sin(t)) + eps)
        for t in np.linspace(0, 2 * math.pi, seg, endpoint=False)]
    idx = [v for i in range(seg) for v in (0, 1 + i, 1 + (i + 1) % seg)]
    return np.array(pos, np.float32), np.array(idx, np.uint32)


def _hex(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) / 255.0 for i in (0, 2, 4)) + (1.0,)


DOLL_COLORS = dict(skin="#ffe3d3", hair="#6b4a3a", eye="#2f9e8f", top="#f6f1e6", bottom="#3f4f7a", socks="#22243a",
                   shoes="#7a4a2e", accent="#e0475c")


def doll_glb(colors=None, vrm0=False):
    """Build the simple built-in character as a real VRM-style GLB (bytes)."""
    C = dict(DOLL_COLORS)
    C.update(colors or {})
    bones = [  # name, parent, position (metres; x = her left, z = her front)
        ("hips", None, (0, 0.80, 0)), ("spine", "hips", (0, 0.88, 0)), ("chest", "spine", (0, 0.99, 0)),
        ("neck", "chest", (0, 1.165, 0)), ("head", "neck", (0, 1.225, 0.005))]
    for s, sg in (("left", 1), ("right", -1)):
        bones += [(s + "Shoulder", "chest", (sg * 0.045, 1.135, 0)), (s + "UpperArm", s + "Shoulder", (sg * 0.125, 1.135, 0)),
                  (s + "LowerArm", s + "UpperArm", (sg * 0.345, 1.135, 0)), (s + "Hand", s + "LowerArm", (sg * 0.545, 1.135, 0)),
                  (s + "UpperLeg", "hips", (sg * 0.072, 0.775, 0)), (s + "LowerLeg", s + "UpperLeg", (sg * 0.072, 0.435, 0)),
                  (s + "Foot", s + "LowerLeg", (sg * 0.072, 0.075, 0)), (s + "Toes", s + "Foot", (sg * 0.072, 0.02, 0.1))]
    bi = {b[0]: i for i, b in enumerate(bones)}
    bp = {b[0]: b[2] for b in bones}
    parts = []          # (material, pos, idx, joints, weights, targets)

    def add(mat, mesh, bone, weights=None, targets=None):
        pos, idx = mesh
        n = len(pos)
        if not mat in ("eyewhite", "eye", "pupil", "shine", "lash", "blush", "mouth"):
            nn = _normals(pos, idx)                           # make every solid part face outward
            if float(((pos - pos.mean(axis=0)) * nn).sum()) < 0:
                idx = idx.reshape(-1, 3)[:, ::-1].reshape(-1).copy()
        if weights is None:
            j = np.zeros((n, 4), np.float32)
            j[:, 0] = bi[bone]
            w = np.zeros((n, 4), np.float32)
            w[:, 0] = 1
        else:
            j, w = weights
        parts.append((mat, pos, idx, j, w, targets))

    hc, hr = (0, 1.335, 0.005), (0.103, 0.118, 0.100)

    def zf(x, y):
        k = 1 - ((x - hc[0]) / hr[0]) ** 2 - ((y - hc[1]) / hr[1]) ** 2
        return hc[2] + hr[2] * math.sqrt(max(0.0, k))
    # --- body
    torso = _lathe([(0.885, 0.108, 0.078, 0), (0.94, 0.098, 0.072, 0), (1.02, 0.112, 0.082, 0.004),
                    (1.09, 0.122, 0.086, 0.004), (1.145, 0.118, 0.072, 0), (1.165, 0.06, 0.05, 0)])
    y = torso[0][:, 1]
    k = np.clip((y - 0.90) / 0.14, 0, 1)
    j = np.zeros((len(y), 4), np.float32)
    j[:, 0], j[:, 1] = bi["spine"], bi["chest"]
    w = np.zeros((len(y), 4), np.float32)
    w[:, 0], w[:, 1] = 1 - k, k
    add("top", torso, None, (j, w))
    add("bottom", _ellipsoid((0, 0.815, 0), (0.122, 0.095, 0.092)), "hips")
    add("skin", _capsule((0, 1.15, 0), (0, 1.25, 0.004), 0.034, 0.032), "neck")
    for s, sg in (("left", 1), ("right", -1)):
        sh, el, wr = bp[s + "UpperArm"], bp[s + "LowerArm"], bp[s + "Hand"]
        add("skin", _capsule(sh, el, 0.034, 0.029), s + "UpperArm")
        add("top", _capsule(sh, (sh[0] + sg * 0.11, sh[1], 0), 0.043, 0.040), s + "UpperArm")
        add("skin", _capsule(el, wr, 0.029, 0.023), s + "LowerArm")
        add("skin", _ellipsoid((wr[0] + sg * 0.05, wr[1], 0.004), (0.048, 0.02, 0.034), 12, 8), s + "Hand")
        hp, kn, an = bp[s + "UpperLeg"], bp[s + "LowerLeg"], bp[s + "Foot"]
        add("skin", _capsule(hp, kn, 0.060, 0.045), s + "UpperLeg")
        add("bottom", _capsule(hp, (hp[0], hp[1] - 0.15, 0), 0.066, 0.064), s + "UpperLeg")
        add("skin", _capsule(kn, an, 0.045, 0.031), s + "LowerLeg")
        add("socks", _capsule((kn[0], kn[1] - 0.13, 0), an, 0.041, 0.034), s + "LowerLeg")
        add("shoes", _ellipsoid((an[0], 0.036, 0.034), (0.044, 0.036, 0.092), 14, 8), s + "Foot")
    # --- head, hair
    add("skin", _ellipsoid(hc, hr, 24, 16), "head")
    hair_r = (hr[0] * 1.09, hr[1] * 1.08, hr[2] * 1.12)
    add("hair", _ellipsoid((hc[0], hc[1] + 0.006, hc[2] - 0.006), hair_r, 24, 16,
                           keep=lambda x, y, z: z < 0.012 or y > hc[1] + 0.066), "head")
    add("hair", _capsule((0, hc[1] - 0.01, -0.035), (0, 1.03, -0.075), 0.098, 0.06, 16), "head")
    for i, x in enumerate((-0.07, -0.036, 0.0, 0.036, 0.07)):
        add("hair", _capsule((x * 0.8, hc[1] + 0.095, 0.06), (x * 1.12, hc[1] + 0.034 - 0.006 * (i % 2), 0.102),
                             0.027, 0.02, 10, 3), "head")
    for sg in (1, -1):
        add("hair", _capsule((sg * 0.097, hc[1] + 0.02, 0.03), (sg * 0.102, hc[1] - 0.135, 0.04), 0.026, 0.014, 10, 3),
            "head")
    add("hair", _capsule((0.0, hc[1] + 0.12, 0.0), (0.03, hc[1] + 0.175, 0.01), 0.011, 0.004, 8, 2), "head")
    add("accent", _ellipsoid((0.085, hc[1] + 0.085, 0.055), (0.022, 0.016, 0.014), 10, 6), "head")
    # --- face (flat shapes that follow the head; they morph for blinking and smiling)
    ey = hc[1] - 0.012
    for sg in (1, -1):
        ex = sg * 0.043
        for mat, a, b, dy, eps, dx in (("eyewhite", 0.024, 0.028, 0.0, 0.0015, 0), ("eye", 0.018, 0.025, -0.001, 0.0025, 0),
                                       ("pupil", 0.009, 0.014, -0.003, 0.0035, 0),
                                       ("shine", 0.0055, 0.0065, 0.011, 0.0045, -0.007)):
            pos, idx = _disc(ex + dx, ey + dy, a, b, zf, eps)
            blink = pos.copy()
            blink[:, 1] = ey - 0.012 + (pos[:, 1] - ey) * 0.06
            happy = pos.copy()
            happy[:, 1] = ey - 0.004 + (pos[:, 1] - ey) * 0.07 - ((pos[:, 0] - ex) / 0.024) ** 2 * 0.011
            wide = pos.copy()
            wide[:, 1] = ey + (pos[:, 1] - ey) * 1.18
            if mat == "shine":
                blink[:] = (ex, ey - 0.012, zf(ex, ey) + eps)
                happy[:] = (ex, ey - 0.004, zf(ex, ey) + eps)
            add(mat, (pos, idx), "head", targets=[blink - pos, happy - pos, np.zeros_like(pos), wide - pos])
        pos, idx = _disc(ex, ey + 0.029, 0.027, 0.0035, zf, 0.005)        # upper lash
        blink = pos.copy()
        blink[:, 1] -= 0.040
        happy = pos.copy()
        happy[:, 1] += -0.031 - ((pos[:, 0] - ex) / 0.027) ** 2 * 0.011
        wide = pos.copy()
        wide[:, 1] += 0.005
        add("lash", (pos, idx), "head", targets=[blink - pos, happy - pos, np.zeros_like(pos), wide - pos])
        pos, idx = _disc(ex * 1.05, ey + 0.052, 0.022, 0.003, zf, 0.003)   # brow
        up = pos.copy()
        up[:, 1] += 0.008
        z = np.zeros_like(pos)
        add("lash", (pos, idx), "head", targets=[z, up - pos, z, up - pos])
        pos, idx = _disc(sg * 0.062, ey - 0.036, 0.02, 0.011, zf, 0.002)
        z = np.zeros_like(pos)
        add("blush", (pos, idx), "head", targets=[z, z, z, z])
    my = hc[1] - 0.066
    pos, idx = _disc(0, my, 0.013, 0.0035, zf, 0.003)
    aa = pos.copy()
    aa[:, 1] = my - 0.006 + (pos[:, 1] - my) * 4.2
    aa[:, 0] *= 0.9
    happy = pos.copy()
    happy[:, 0] *= 1.35
    happy[:, 1] += (np.abs(pos[:, 0]) / 0.013) ** 2 * 0.006 + (pos[:, 1] - my) * 1.5
    wide = pos.copy()
    wide[:, 0] *= 0.6
    wide[:, 1] = my - 0.004 + (pos[:, 1] - my) * 3.0
    z = np.zeros_like(pos)
    add("mouth", (pos, idx), "head", targets=[z, happy - pos, aa - pos, wide - pos])

    # --- pack into a GLB
    flipv = np.array((-1, 1, -1), np.float32) if vrm0 else np.ones(3, np.float32)
    mats = {"skin": (C["skin"], 1, 0), "hair": (C["hair"], 1, 0), "top": (C["top"], 1, 0), "bottom": (C["bottom"], 1, 0),
            "socks": (C["socks"], 1, 0), "shoes": (C["shoes"], 1, 0), "accent": (C["accent"], 1, 0),
            "eyewhite": ("#ffffff", 0, 0), "eye": (C["eye"], 0, 0), "pupil": ("#1d1630", 0, 0),
            "shine": ("#ffffff", 0, 0), "lash": ("#3a2a30", 0, 0), "mouth": ("#b5485a", 0, 0),
            "blush": ("#ff8fa3", 0, 1)}
    stripe = Image.new("RGBA", (8, 64), (255, 255, 255, 255))
    ImageDraw.Draw(stripe).rectangle((0, 40, 8, 47), fill=tuple(int(v * 255) for v in _hex(C["accent"])))
    png = io.BytesIO()
    stripe.save(png, "PNG")
    blob = bytearray()
    views, accs = [], []

    def view(b):
        while len(blob) % 4:
            blob.append(0)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(b)})
        blob.extend(b)
        return len(views) - 1

    def accessor(arr, ctype, typ, minmax=False):
        arr = np.ascontiguousarray(arr)
        a = {"bufferView": view(arr.tobytes()), "componentType": ctype, "count": len(arr), "type": typ}
        if minmax:
            a["min"], a["max"] = [float(v) for v in arr.min(axis=0)], [float(v) for v in arr.max(axis=0)]
        accs.append(a)
        return len(accs) - 1
    img_view = view(png.getvalue())
    names = list(mats)
    prims = []
    for mi, name in enumerate(names):
        sel = [p for p in parts if p[0] == name]
        if not sel:
            continue
        ps, ix, js_, ws, off = [], [], [], [], 0
        ntar = max(len(p[5]) if p[5] else 0 for p in sel)
        tars = [[] for _ in range(ntar)]
        for _, pos, idx, j, w, tg in sel:
            ps.append(pos)
            ix.append(idx + off)
            js_.append(j)
            ws.append(w)
            for t in range(ntar):
                tars[t].append(tg[t] if tg else np.zeros_like(pos))
            off += len(pos)
        pos, idx = np.vstack(ps), np.concatenate(ix).astype(np.uint32)
        nrm = _normals(pos, idx)
        if name == "top":
            uv = np.stack([pos[:, 0] * 4, (1.2 - pos[:, 1]) * 2.2], axis=1).astype(np.float32)
        else:
            uv = np.zeros((len(pos), 2), np.float32)
        pr = {"attributes": {"POSITION": accessor(pos * flipv, 5126, "VEC3", True),
                             "NORMAL": accessor(nrm * flipv, 5126, "VEC3"), "TEXCOORD_0": accessor(uv, 5126, "VEC2"),
                             "JOINTS_0": accessor(np.vstack(js_).astype(np.uint16), 5123, "VEC4"),
                             "WEIGHTS_0": accessor(np.vstack(ws).astype(np.float32), 5126, "VEC4")},
              "indices": accessor(idx, 5125, "SCALAR"), "material": mi}
        if ntar:
            pr["targets"] = [{"POSITION": accessor(np.vstack(t).astype(np.float32) * flipv, 5126, "VEC3", True)}
                             for t in tars]
        prims.append(pr)
    nodes = []
    for name, par, p in bones:
        pp = bp[par] if par else (0, 0, 0)
        nodes.append({"name": "J_" + name, "translation": [float((p[k] - pp[k]) * flipv[k]) for k in range(3)],
                      "children": [bi[b[0]] for b in bones if b[1] == name]})
    ibm = np.tile(np.eye(4, dtype=np.float32), (len(bones), 1, 1))
    for i, (_, _, p) in enumerate(bones):
        ibm[i, :3, 3] = [-p[k] * flipv[k] for k in range(3)]
    nodes.append({"name": "Body", "mesh": 0, "skin": 0})
    mjs = []
    for name in names:
        col, outline, blend = mats[name]
        c = list(_hex(col))
        if blend:
            c[3] = 0.42
        m = {"name": name, "pbrMetallicRoughness": {"baseColorFactor": c}, "extras": {"kiko_outline": bool(outline)}}
        if blend:
            m["alphaMode"] = "BLEND"
        if name == "top":
            m["pbrMetallicRoughness"]["baseColorTexture"] = {"index": 0}
        mjs.append(m)
    mesh_i = len(nodes) - 1
    binds = lambda t: [{"node": mesh_i, "index": t, "weight": 1.0}]
    js = {"asset": {"version": "2.0", "generator": "kiko3d doll"}, "scene": 0,
          "scenes": [{"nodes": [0, mesh_i]}], "nodes": nodes, "meshes": [{"name": "Body", "primitives": prims}],
          "skins": [{"joints": list(range(len(bones))),
                     "inverseBindMatrices": accessor(ibm.transpose(0, 2, 1).reshape(-1, 16), 5126, "MAT4")}],
          "materials": mjs, "textures": [{"source": 0}], "images": [{"bufferView": img_view, "mimeType": "image/png"}],
          "accessors": accs, "bufferViews": views}
    if vrm0:
        js["extensions"] = {"VRM": {
            "humanoid": {"humanBones": [{"bone": b[0], "node": i} for i, b in enumerate(bones)]},
            "blendShapeMaster": {"blendShapeGroups": [
                {"name": n, "presetName": pn, "binds": [{"mesh": 0, "index": t, "weight": 100}]}
                for n, pn, t in (("Blink", "blink", 0), ("Joy", "joy", 1), ("A", "a", 2),
                                 ("Surprised", "unknown", 3))]}}}
    else:
        js["extensions"] = {"VRMC_vrm": {
            "specVersion": "1.0", "humanoid": {"humanBones": {b[0]: {"node": i} for i, b in enumerate(bones)}},
            "expressions": {"preset": {"blink": {"morphTargetBinds": binds(0)},
                                       "happy": {"morphTargetBinds": binds(1)},
                                       "aa": {"morphTargetBinds": binds(2)},
                                       "surprised": {"morphTargetBinds": binds(3)}}}}}
    while len(blob) % 4:
        blob.append(0)
    js["buffers"] = [{"byteLength": len(blob)}]
    jb = json.dumps(js, separators=(",", ":")).encode("utf-8")
    jb += b" " * (-len(jb) % 4)
    return (struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(jb) + 8 + len(blob))
            + struct.pack("<II", len(jb), 0x4E4F534A) + jb + struct.pack("<II", len(blob), 0x004E4942) + bytes(blob))


def doll(colors=None):
    return Model(doll_glb(colors))
