"""This module finds nearby parcels by bounding box in Hilbert order (ARCH-7, D-2.5).

It sorts boxes by the Hilbert key of their centres, keeps the boxes in flat arrays and
groups them in small blocks with one box per block; a query tests the block boxes,
then the boxes of the blocks it hits, and returns the matches in input order. No
whole-county STRtree is kept. Session V06 made it for the parcel joins and the parcel
sketch neighbours.
"""

import numpy as np
import numpy.typing as npt

IntArray = npt.NDArray[np.int64]
FloatArray = npt.NDArray[np.float64]
HILBERT_ORDER = 16  # 2^16 cells a side: 1.5 m cells over a 100 km county extent
BLOCK = 64  # boxes per block: a block test costs about what 64 box tests cost


def hilbert_keys(x: FloatArray, y: FloatArray, order: int = HILBERT_ORDER) -> IntArray:
    """Return the Hilbert curve index of each (x, y) on a 2^order grid over their
    finite extent; a non-finite coordinate gets the largest key (sorted last)."""
    x, y = np.asarray(x, np.float64), np.asarray(y, np.float64)
    ok = np.isfinite(x) & np.isfinite(y)
    side = 1 << order
    keys = np.full(len(x), side * side, dtype=np.int64)
    if not ok.any():
        return keys
    x0, x1, y0, y1 = x[ok].min(), x[ok].max(), y[ok].min(), y[ok].max()
    span = max(x1 - x0, y1 - y0, 1e-12)
    scale = (side - 1) / span
    gx = np.clip(((x[ok] - x0) * scale).astype(np.int64), 0, side - 1)
    gy = np.clip(((y[ok] - y0) * scale).astype(np.int64), 0, side - 1)
    d = np.zeros(len(gx), dtype=np.int64)
    s = side // 2
    while s > 0:  # xy2d of the Hilbert curve, all points at once
        rx = (gx & s) > 0
        ry = (gy & s) > 0
        d += s * s * ((3 * rx.astype(np.int64)) ^ ry.astype(np.int64))
        flip = ~ry & rx
        gx = np.where(flip, side - 1 - gx, gx)
        gy = np.where(flip, side - 1 - gy, gy)
        swap = ~ry
        gx, gy = np.where(swap, gy, gx), np.where(swap, gx, gy)
        s //= 2
    keys[ok] = d
    return keys


def hilbert_order(x: FloatArray, y: FloatArray) -> IntArray:
    """Return the finite points' positions sorted by Hilbert key, then position."""
    keys = hilbert_keys(x, y)
    ok = np.flatnonzero(np.isfinite(x) & np.isfinite(y))
    return ok[np.lexsort((ok, keys[ok]))].astype(np.int64)


class BoxIndex:
    """Boxes (xmin, ymin, xmax, ymax) in Hilbert order of their centres, in blocks.

    A box with a non-finite side (a missing or empty shape) is never found.
    """

    def __init__(self, bounds: FloatArray, block: int = BLOCK) -> None:
        bounds = np.asarray(bounds, np.float64).reshape(-1, 4)
        cx = (bounds[:, 0] + bounds[:, 2]) / 2
        cy = (bounds[:, 1] + bounds[:, 3]) / 2
        finite = np.isfinite(bounds).all(axis=1)
        cx[~finite] = np.nan
        self.order = hilbert_order(cx, cy)  # input positions, Hilbert order
        self.boxes = np.ascontiguousarray(bounds[self.order])
        self.block = block
        starts = np.arange(0, len(self.order), block)
        if len(starts):
            self.blocks = np.column_stack(
                [
                    np.minimum.reduceat(self.boxes[:, 0], starts),
                    np.minimum.reduceat(self.boxes[:, 1], starts),
                    np.maximum.reduceat(self.boxes[:, 2], starts),
                    np.maximum.reduceat(self.boxes[:, 3], starts),
                ]
            )
        else:
            self.blocks = np.empty((0, 4))

    @property
    def nbytes(self) -> int:
        return int(self.order.nbytes + self.boxes.nbytes + self.blocks.nbytes)

    def query(self, xmin: float, ymin: float, xmax: float, ymax: float) -> IntArray:
        """Return the input positions, ascending, of every box that meets the query box
        (edges touching count)."""
        b = self.blocks
        hit = np.flatnonzero(
            (b[:, 0] <= xmax)
            & (b[:, 2] >= xmin)
            & (b[:, 1] <= ymax)
            & (b[:, 3] >= ymin)
        )
        if hit.size == 0:
            return np.empty(0, dtype=np.int64)
        n = len(self.order)
        lo = hit * self.block
        hi = np.minimum(lo + self.block, n)
        sizes = hi - lo
        rows = np.repeat(lo - np.concatenate(([0], np.cumsum(sizes)[:-1])), sizes)
        rows += np.arange(int(sizes.sum()))
        x = self.boxes[rows]
        keep = (x[:, 0] <= xmax) & (x[:, 2] >= xmin) & (x[:, 1] <= ymax)
        keep &= x[:, 3] >= ymin
        return np.sort(self.order[rows[keep]])
