"""The fast scan (native/zs-mft) must find the same tree as walking the folders.
Windows, as administrator: scans the drive that holds the temp folder.
Linux, as root with ntfs-3g: makes a small NTFS image. Skipped where neither works."""
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("ZEROSPACE_DATA_DIR", tempfile.mkdtemp())
from zerospace import fastscan, scanner, winapps                   # noqa: E402

WIN = sys.platform == "win32"


def skip(why):
    if os.environ.get("ZS_NEED_FASTSCAN"):
        sys.exit(f"the fast scan must be tested here, but: {why}")
    print(f"skipped: {why}")
    sys.exit(0)


def write(path, size, seed=0):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(random.Random(seed).randbytes(size))


def fill(top):
    write(f"{top}/small.txt", 100)                                 # lives inside the file table
    write(f"{top}/edge.bin", 25 * 1000 ** 2)                       # exactly a "big file"
    write(f"{top}/below.bin", 25 * 1000 ** 2 - 1)
    write(f"{top}/Игри & Demo %TEMP%/Филм 🎬.mkv", 30_000_000)
    write(f"{top}/Program Files/App/app.EXE", 1_234_567)
    write(f"{top}/noext", 5000)
    write(f"{top}/.hidden", 5000)
    write(f"{top}/" + "/".join(f"level{i}" for i in range(20)) + "/deep.log", 7777)
    write(f"{top}/{'n' * 120}/{'m' * 110}.dat", 9000)
    for i in range(3000):                                          # a folder with a big index
        write(f"{top}/many/f{i:04}.{('txt', 'dll', 'jpg', 'tmp')[i % 4]}", i * 3, i)
    os.makedirs(f"{top}/empty/inner")
    open(f"{top}/empty/zero.bin", "wb").close()
    write(f"{top}/links/original.dll", 2_000_000)
    for i in range(150):                                           # needs extra file table records
        os.link(f"{top}/links/original.dll", f"{top}/links/a rather long name for one more link {i:03}.dll")
    # hundreds of extents: two files grown in turns
    with open(f"{top}/frag1.iso", "wb") as a, open(f"{top}/frag2.iso", "wb") as b:
        for i in range(1500):
            for f in (a, b):
                f.write(b"x" * 4096)
                f.flush()
                if i % 50 == 0:
                    os.fsync(f.fileno())
    write(f"{top}/target/inside.txt", 4000)
    if WIN:
        import _winapi
        _winapi.CreateJunction(os.path.normpath(f"{top}/target"), os.path.normpath(f"{top}/junction"))
        with open(f"{top}/noext:stream", "wb") as f:               # alternate streams are not the file's size
            f.write(b"s" * 100_000)
        folder = os.path.normpath(f"{top}/packed")
        write(f"{folder}/zeros.txt", 0)
        with open(f"{folder}/zeros.txt", "wb") as f:
            f.write(b"compress me " * 400_000)
        subprocess.run(["compact", "/C", "/EXE:LZX", os.path.join(folder, "zeros.txt")], check=True, capture_output=True)
    else:
        with open(f"{top}/sparse.vhd", "wb") as f:
            f.truncate(80_000_000)


def table(node, base=""):
    """{path: numbers} of everything below node."""
    out = {}
    for c in node.children or []:
        p = f"{base}/{c.name}"
        out[p] = (c.kind, c.size, c.files, c.dirs, c.main_cat(), round(c.mtime, 2))
        out.update(table(c, p))
    return out


def compare(slow, fast, what):
    a, b = table(slow), table(fast)
    diff = [(k, a.get(k), b.get(k)) for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)]
    assert not diff, f"{what}: {len(diff)} differences, first ones:\n" + "\n".join(map(str, diff[:12]))
    assert (slow.size, slow.files, slow.dirs) == (fast.size, fast.files, fast.dirs), what
    print(f"{what}: {len(a)} rows are the same")


def check(slow_all, full, top_path, sep):
    """slow_all: walked tree of the test folder; full(exact) -> (ScanResult, node of the test folder)."""
    res, node = full(False)
    compare(slow_all, node, "folders, files, sizes, types and dates")
    for n in (res.root, node):
        for i, c in enumerate(n.children):
            assert c.row == i and c.parent is n
        sizes = [c.size for c in n.children]
        assert sizes == sorted(sizes, reverse=True)
    # the largest files: same as the ones in the tree (from 25 MB up those are rows of their own)
    big, stack = [], [res.root]
    while stack:
        for c in stack.pop().children or []:
            if c.kind == "file":
                big.append((c.size, c.path()))
            elif c.is_dir:
                stack.append(c)
    big.sort(reverse=True)
    listed = [(s, p) for s, p, _ in res.top_files if s >= scanner.BIG_FILE]
    assert [s for s, _ in listed] == [s for s, _ in big[:scanner.TOP_FILES]] and set(listed) <= set(big)
    movie = (30_000_000, sep.join([top_path, "Игри & Demo %TEMP%", "Филм 🎬.mkv"]))
    assert movie in big and (movie in listed or listed[-1][0] >= movie[0])
    res, node = full(True)
    links = node.find(sep.join([top_path, "links"]))
    assert links.size == 2_000_000 and links.files == 151, (links.size, links.files)
    assert res.hardlink_bytes >= 150 * 2_000_000
    small = next(c for c in node.find(sep.join([top_path, "empty"])).children)
    assert small.kind == "dir"
    for name, least, most in (("edge.bin", 25e6, 25.2e6), ("frag1.iso", 1500 * 4096, 1600 * 4096)):
        c = next((c for c in node.children if c.name == name), None)
        if c:
            assert least <= c.alloc <= most, (name, c.alloc)
    if WIN:
        packed = node.find(sep.join([top_path, "packed"]))
        assert packed.size == 4_800_000 and 0 < packed.alloc < 1_000_000, (packed.size, packed.alloc)
    else:
        sparse = next(c for c in node.children if c.name == "sparse.vhd")
        assert sparse.size == 80_000_000 and sparse.alloc < 1_000_000, sparse.alloc
    print("hard links once, size on disk, sparse and packed files ok")


if not fastscan.helper_path():
    skip("the helper is not built (cargo build --release in native/)")

# damaged or foreign input must end with a message, never a crash or a wrong tree
bad = tempfile.mkdtemp()
write(f"{bad}/noise.bin", 200_000)
with open(f"{bad}/noise.bin", "r+b") as f:
    f.seek(3)
    f.write(b"NTFS    ")
for name in ("noise.bin", "missing.bin"):
    try:
        fastscan.scan_device(f"{bad}/{name}", "X:")
        raise SystemExit("bad input was accepted")
    except OSError as ex:
        assert "panicked" not in str(ex) and str(ex), ex
print("bad input is refused")

if WIN:
    if not winapps.is_admin():
        skip("not running as administrator")
    temp = tempfile.mkdtemp(prefix="zsfast-")
    top = os.path.join(os.path.realpath(temp), "data")
    drive = os.path.splitdrive(top)[0] + "\\"
    fill(top)
    slow = scanner.scan(top).root
    assert fastscan.device_for(drive), f"{drive} should be fit for the fast scan"

    def full(exact):
        res = fastscan.scan_device(fastscan.device_for(drive), drive, exact=exact)
        node = res.root.find(top)
        assert node, f"{top} not in the result"
        return res, node
    check(slow, full, top, "\\")
    t = time.monotonic()
    fast = fastscan.scan(drive)
    seconds = time.monotonic() - t
    used = shutil.disk_usage(drive).used
    print(f"{drive} {fast.root.files:,} files: file table {seconds:.1f} s")
    print(f"size on disk: {fast.root.alloc / 1e9:.2f} GB, Windows says {used / 1e9:.2f} GB, "
          f"of that not in any file: {fast.hidden / 1e9:.2f} GB")
    # the files must explain what Windows calls used, without counting anything twice
    assert fast.method == "table" and abs(fast.root.alloc - used) < 0.02 * used and fast.hidden < 0.1 * used
    if os.environ.get("ZS_BENCH"):               # takes minutes on a large drive
        t = time.monotonic()
        walk = scanner.scan(drive, exact=True)
        print(f"folder by folder: {time.monotonic() - t:.1f} s, {walk.root.files:,} files, "
              f"{walk.root.alloc / 1e9:.2f} GB (counts hard links outside Windows more than once)")
    shutil.rmtree(temp, ignore_errors=True)
else:
    if os.geteuid() or not shutil.which("mkntfs") or not shutil.which("ntfs-3g") or not os.path.exists("/dev/fuse"):
        skip("needs root and ntfs-3g")
    for cluster in (4096, 512, 65536):
        work = tempfile.mkdtemp(prefix="zsfast-")
        image, mount = f"{work}/disk.ntfs", f"{work}/mnt"
        os.mkdir(mount)
        with open(image, "wb") as f:
            f.truncate(700 * 1024 ** 2)
        subprocess.run(["mkntfs", "-F", "-Q", "-q", "-c", str(cluster), image], check=True, capture_output=True)
        if subprocess.run(["ntfs-3g", image, mount], capture_output=True).returncode:
            skip("can't mount an NTFS image here")
        try:
            top = f"{mount}/data"
            fill(top)
            slow = scanner.scan(top).root
        finally:
            subprocess.run(["umount", mount], check=True)

        def full(exact):
            res = fastscan.scan_device(image, mount, exact=exact)
            return res, res.root.find(top)
        print(f"-- {cluster} byte clusters")
        check(slow, full, top, "/")

        # one flipped byte per run, all over the file table: never a crash
        size = os.path.getsize(image)
        for seed in range(12):
            hurt = f"{work}/hurt.ntfs"
            subprocess.run(["cp", "--sparse=always", image, hurt], check=True)
            rng = random.Random(seed)
            with open(hurt, "r+b") as f:
                f.seek(48)
                mft = int.from_bytes(f.read(8), "little") * cluster
                for _ in range(400):
                    f.seek(mft + rng.randrange(3_000_000))
                    f.write(bytes([rng.randrange(256)]))
            try:
                fastscan.scan_device(hurt, mount)
            except OSError as ex:
                assert "ended with" not in str(ex) and "panicked" not in str(ex), ex
            except ValueError:
                pass
        shutil.rmtree(work)
    print("damaged tables never crash the helper")
print("fast scan checks passed")
