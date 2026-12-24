"""Which installed app owns a folder. Qt-free."""
import os

from .leftovers import name_variants, norm, clean_publisher


class OwnerIndex:
    def __init__(self, apps, data_roots):
        locs = [(os.path.normcase(a.folder.rstrip("\\/")), a) for a in apps if getattr(a, "folder", "")]
        self.locs = sorted(locs, key=lambda t: -len(t[0]))
        self.roots = {os.path.normcase(r.rstrip("\\/")) for r in data_roots if r}
        self.by_variant = {}
        self.by_pub = {}
        for a in apps:
            for v in name_variants(a.name, a.publisher):
                self.by_variant.setdefault(v, a)
            p = norm(clean_publisher(a.publisher))
            if p:
                self.by_pub.setdefault(p, []).append(a)
        self.cache = {}

    def owner(self, path):
        key = os.path.normcase(path.rstrip("\\/"))
        if key in self.cache:
            return self.cache[key]
        res = None
        for loc, a in self.locs:
            if key == loc or key.startswith(loc + os.sep):
                res = a
                break
        if res is None:
            parent = os.path.dirname(key)
            name = norm(os.path.basename(key))
            if parent in self.roots:
                res = self.by_variant.get(name)
                if res is None and len(self.by_pub.get(name, [])) == 1:
                    res = self.by_pub[name][0]
            elif os.path.dirname(parent) in self.roots:
                res = self.by_variant.get(name)
        self.cache[key] = res
        return res
