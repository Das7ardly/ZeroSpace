"""Squarified treemap layout. Qt-free."""


def squarify(values, x, y, w, h):
    """values: list of positive numbers, largest first.
    Returns a list of (index, x, y, w, h) in the same order."""
    items = [(i, v) for i, v in enumerate(values) if v > 0]
    total = sum(v for _, v in items)
    out = []
    if total <= 0 or w <= 0 or h <= 0:
        return out
    scale = w * h / total
    rest = [(i, v * scale) for i, v in items]
    row = []

    def worst(r, length):
        s = sum(a for _, a in r)
        mx = max(a for _, a in r)
        mn = min(a for _, a in r)
        return max(length * length * mx / (s * s), (s * s) / (length * length * mn))

    def lay():
        nonlocal x, y, w, h, row
        s = sum(a for _, a in row)
        if w >= h:
            rw = s / h if h else 0
            cy = y
            for i, a in row:
                rh = a / rw if rw else 0
                out.append((i, x, cy, rw, rh))
                cy += rh
            x += rw
            w -= rw
        else:
            rh = s / w if w else 0
            cx = x
            for i, a in row:
                rw = a / rh if rh else 0
                out.append((i, cx, y, rw, rh))
                cx += rw
            y += rh
            h -= rh
        row = []

    while rest:
        length = min(w, h)
        if length <= 0:
            break
        c = rest[0]
        if not row or worst(row + [c], length) <= worst(row, length):
            row.append(c)
            rest.pop(0)
        else:
            lay()
    if row:
        lay()
    return out
