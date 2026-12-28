"""Minimal stand-in for Blender's mathutils (Vector / Matrix / Quaternion), enough for the MHW format parsers in
extracted/mhw/thirdparty (no Blender wheel exists for Python 3.13). Only the operations those parsers use."""
import math


class Vector(list):
    def __init__(self, values=(0.0, 0.0, 0.0)):
        super().__init__(float(v) for v in values)

    def _op(self, other, f):
        if isinstance(other, (list, tuple)):
            return Vector([f(a, b) for a, b in zip(self, other)])
        return Vector([f(a, other) for a in self])

    def __add__(self, o): return self._op(o, lambda a, b: a + b)
    __radd__ = __add__
    def __sub__(self, o): return self._op(o, lambda a, b: a - b)
    def __rsub__(self, o): return self._op(o, lambda a, b: b - a)
    def __mul__(self, o):  # scalar scale or (mathutils) dot product for vectors
        if isinstance(o, (list, tuple)):
            return sum(a * b for a, b in zip(self, o))
        return self._op(o, lambda a, b: a * b)
    __rmul__ = __mul__
    def __truediv__(self, o): return self._op(o, lambda a, b: a / b)
    def __neg__(self): return Vector([-a for a in self])
    def __getitem__(self, i):
        r = list.__getitem__(self, i)
        return Vector(r) if isinstance(i, slice) else r

    @property
    def length(self): return math.sqrt(sum(a * a for a in self))
    def normalized(self):
        n = self.length
        return Vector([a / n for a in self]) if n else Vector(self)
    def normalize(self):
        n = self.length
        if n:
            self[:] = [a / n for a in self]
    def copy(self): return Vector(self)
    def to_tuple(self): return tuple(self)
    x = property(lambda s: s[0], lambda s, v: s.__setitem__(0, v))
    y = property(lambda s: s[1], lambda s, v: s.__setitem__(1, v))
    z = property(lambda s: s[2], lambda s, v: s.__setitem__(2, v))
    w = property(lambda s: s[3], lambda s, v: s.__setitem__(3, v))


class Quaternion(Vector):
    def __init__(self, values=(1.0, 0.0, 0.0, 0.0)):
        super().__init__(values)


class Matrix(list):
    def __init__(self, rows=None):
        rows = rows if rows is not None else [[1.0 if i == j else 0.0 for j in range(4)] for i in range(4)]
        super().__init__(Vector(r) for r in rows)

    @staticmethod
    def Identity(n): return Matrix([[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)])

    def __matmul__(self, o):
        if isinstance(o, Matrix):
            cols = list(zip(*o))
            return Matrix([[sum(a * b for a, b in zip(r, c)) for c in cols] for r in self])
        return Vector([sum(a * b for a, b in zip(r, o)) for r in self])
    __mul__ = __matmul__

    def transposed(self): return Matrix([list(c) for c in zip(*self)])
    def copy(self): return Matrix([list(r) for r in self])
