//! The tree side: which file belongs where, sizes per folder, and the result format.
//! Same rules as scanner.py, so both kinds of scan can be compared.

use crate::ntfs::{Link, Table, FIRST_USER, ROOT};
use std::cmp::Reverse;
use std::collections::{BinaryHeap, HashMap};
use std::io::{self, Write};

const NONE: u32 = u32::MAX;
const CATS: usize = 16;

pub struct Options {
    big_file: u64,
    top_files: usize,
    /// Count a hard-linked file once (true) or under each of its names.
    once: bool,
    by_ext: HashMap<String, u8>,
    by_name: HashMap<String, u8>,
    other: u8,
}

impl Options {
    pub fn parse(text: &str) -> Result<Options, String> {
        let mut lines = text.lines();
        let head: Vec<&str> = lines.next().unwrap_or("").split(' ').collect();
        let [big, top, links] = head[..] else { return Err("bad options".into()) };
        let mut o = Options {
            big_file: big.parse().map_err(|_| "bad big_file")?,
            top_files: top.parse().map_err(|_| "bad top_files")?,
            once: links == "once",
            by_ext: HashMap::new(),
            by_name: HashMap::new(),
            other: 0,
        };
        for l in lines {
            let mut p = l.splitn(3, ' ');
            let (Some(kind), Some(cat), Some(key)) = (p.next(), p.next(), p.next()) else { return Err(format!("bad line: {l}")) };
            let cat = cat.parse::<u8>().ok().filter(|c| (*c as usize) < CATS).ok_or("bad category")?;
            match kind {
                "E" => o.by_ext.insert(key.into(), cat),
                "N" => o.by_name.insert(key.into(), cat),
                _ => { o.other = cat; None }
            };
        }
        Ok(o)
    }

    fn category(&self, name: &[u16], buf: &mut String) -> u8 {
        buf.clear();
        buf.extend(char::decode_utf16(name.iter().copied()).map(|c| c.unwrap_or('\u{FFFD}').to_ascii_lowercase()));
        if let Some(c) = self.by_name.get(buf.as_str()) {
            return *c;
        }
        match buf.rfind('.') {
            None | Some(0) => self.other,
            Some(dot) => self.by_ext.get(&buf[dot..]).copied().unwrap_or(self.other),
        }
    }
}

#[derive(Clone, Copy, Default)]
struct Sum {
    size: u64,
    alloc: u64,
    files: u32,
    dirs: u32,
    modified: u64,
    cats: [u64; CATS],
}

impl Sum {
    fn add(&mut self, size: u64, alloc: u64, modified: u64, cat: u8) {
        self.size += size;
        self.alloc += alloc;
        self.files += 1;
        self.modified = self.modified.max(modified);
        self.cats[cat as usize] += size;
    }
}

struct Dir {
    link: u32,
    parent: u32,
    in_winsxs: bool,
    all: Sum,
    small: Sum,
    dirs: Vec<u32>,
    big: Vec<Big>,
}

#[derive(Clone, Copy)]
struct Big {
    link: u32,
    size: u64,
    alloc: u64,
    modified: u64,
    cat: u8,
}

#[derive(Clone, Copy)]
enum Item {
    Dir(u32),
    File(Big),
    Group,
}

pub struct Tree<'a> {
    table: &'a Table,
    dirs: Vec<Dir>,
    top: Vec<(u32, Big)>,
    hardlink_bytes: u64,
    files: u64,
}

fn is(name: &[u16], text: &str) -> bool {
    name.len() == text.len() && name.iter().zip(text.bytes()).all(|(a, b)| *a < 128 && (*a as u8).eq_ignore_ascii_case(&b))
}

pub fn build<'a>(t: &'a Table, o: &Options) -> Tree<'a> {
    // a name counts only when its folder still is the folder it was given in
    let valid = |l: &Link| t.entries[l.parent as usize].in_use && t.entries[l.parent as usize].seq == l.parent_seq;
    let mut kids: Vec<(u32, u32)> = Vec::new(); // (parent record, link) of folders
    for (i, l) in t.links.iter().enumerate() {
        let e = &t.entries[l.entry as usize];
        if e.in_use && e.is_dir && !e.is_link && l.entry >= FIRST_USER && valid(l) {
            kids.push((l.parent, i as u32));
        }
    }
    kids.sort_unstable();

    // folders from the root down; what can't be reached from there is not a file of the user's
    let mut index = vec![NONE; t.entries.len()];
    let new = |link, parent, in_winsxs| Dir { link, parent, in_winsxs, all: Sum::default(), small: Sum::default(), dirs: vec![], big: vec![] };
    let mut dirs = vec![new(NONE, NONE, false)];
    if let Some(root) = index.get_mut(ROOT as usize) {
        *root = 0;
    }
    let mut records = vec![ROOT];
    let mut at = 0;
    while at < dirs.len() {
        let rec = records[at];
        let from = kids.partition_point(|k| k.0 < rec);
        for &(_, link) in kids[from..].iter().take_while(|k| k.0 == rec) {
            let l = &t.links[link as usize];
            if index[l.entry as usize] != NONE {
                continue;
            }
            let winsxs = dirs[at].in_winsxs
                || (is(t.name(l), "WinSxS") && dirs[at].parent == 0 && dirs[at].link != NONE
                    && is(t.name(&t.links[dirs[at].link as usize]), "Windows"));
            let id = dirs.len() as u32;
            index[l.entry as usize] = id;
            records.push(l.entry);
            dirs[at].dirs.push(id);
            dirs.push(new(link, at as u32, winsxs));
        }
        at += 1;
    }

    let mut heap: BinaryHeap<Reverse<(u64, u32)>> = BinaryHeap::new();
    let mut top: HashMap<u32, (u32, Big)> = HashMap::new();
    let (mut hardlink_bytes, mut files) = (0, 0);
    let mut buf = String::new();
    for (rec, e) in t.entries.iter().enumerate().skip(FIRST_USER as usize) {
        if !e.in_use || e.is_dir || e.is_link {
            continue;
        }
        let home = |l: u32| {
            let link = &t.links[l as usize];
            if valid(link) { index[link.parent as usize] } else { NONE }
        };
        // Windows' component store holds a second name for most system files: count
        // them where people know them (System32), not in WinSxS
        let mut owner = NONE;
        for l in t.links_of(rec as u32) {
            let d = home(l);
            if d != NONE && (owner == NONE || (dirs[home(owner) as usize].in_winsxs && !dirs[d as usize].in_winsxs)) {
                owner = l;
            }
        }
        for l in t.links_of(rec as u32) {
            let d = home(l);
            if d == NONE {
                continue;
            }
            let counted = !o.once || l == owner;
            let (size, mut alloc) = if counted { (e.size, e.alloc) } else { (0, 0) };
            if !counted {
                hardlink_bytes += e.size;
            }
            if !o.once {
                alloc = size;
            }
            files += 1;
            let cat = o.category(t.name(&t.links[l as usize]), &mut buf);
            let dir = &mut dirs[d as usize];
            let b = Big { link: l, size, alloc, modified: e.modified, cat };
            dir.all.add(size, alloc, e.modified, cat);
            if size >= o.big_file {
                dir.big.push(b);
            } else {
                dir.small.add(size, alloc, e.modified, cat);
            }
            if size > 0 && o.top_files > 0 && (heap.len() < o.top_files || size > heap.peek().unwrap().0 .0) {
                if heap.len() == o.top_files {
                    let Reverse((_, old)) = heap.pop().unwrap();
                    top.remove(&old);
                }
                heap.push(Reverse((size, l)));
                top.insert(l, (d, b));
            }
        }
    }

    for i in (1..dirs.len()).rev() {
        let (sum, parent) = (dirs[i].all, dirs[i].parent as usize);
        let p = &mut dirs[parent].all;
        p.size += sum.size;
        p.alloc += sum.alloc;
        p.files += sum.files;
        p.dirs += sum.dirs + 1;
        p.modified = p.modified.max(sum.modified);
        for (a, b) in p.cats.iter_mut().zip(sum.cats) {
            *a += b;
        }
    }
    let mut top: Vec<(u32, Big)> = top.into_values().collect();
    top.sort_unstable_by_key(|(_, b)| (Reverse(b.size), b.link));
    Tree { table: t, dirs, top, hardlink_bytes, files }
}

fn seconds(filetime: u64) -> f64 {
    if filetime == 0 { 0.0 } else { filetime as f64 / 1e7 - 11_644_473_600.0 }
}

/// Column buffers of the result, written one after the other.
#[derive(Default)]
struct Columns {
    kind: Vec<u8>,
    parent: Vec<u8>,
    size: Vec<u8>,
    alloc: Vec<u8>,
    files: Vec<u8>,
    dirs: Vec<u8>,
    modified: Vec<u8>,
    cat_count: Vec<u8>,
    cat_id: Vec<u8>,
    cat_size: Vec<u8>,
    names: Vec<u8>,
}

impl Columns {
    fn row(&mut self, kind: u8, parent: u32, s: &Sum, cats: &[(u8, u64)], name: &[u16]) {
        self.kind.push(kind);
        self.parent.extend(parent.to_le_bytes());
        self.size.extend(s.size.to_le_bytes());
        self.alloc.extend(s.alloc.to_le_bytes());
        self.files.extend(s.files.to_le_bytes());
        self.dirs.extend(s.dirs.to_le_bytes());
        self.modified.extend(seconds(s.modified).to_le_bytes());
        self.cat_count.push(cats.len() as u8);
        for (id, size) in cats {
            self.cat_id.push(*id);
            self.cat_size.extend(size.to_le_bytes());
        }
        push_name(&mut self.names, name);
    }
}

/// UTF-16 with a zero after each name (NTFS names can't contain one).
fn push_name(out: &mut Vec<u8>, name: &[u16]) {
    out.extend(name.iter().flat_map(|c| c.to_le_bytes()));
    out.extend([0, 0]);
}

impl Tree<'_> {
    /// All numbers little-endian. Rows come parents first, and the children of one
    /// folder largest first, so the reader only has to append them.
    ///   "ZSM1", u32 rows, u32 category entries, u32 name bytes, u32 top files,
    ///   u32 top name bytes, u32 damaged records, u64 files, u64 hard link bytes
    ///   u8 kind[] (0 folder, 1 file, 2 group of small files), u32 parent[], u64 size[],
    ///   u64 alloc[], u32 files[], u32 dirs[], f64 modified[], u8 category count[],
    ///   u8 category[], u64 category size[], names
    ///   top files: u32 folder row[], u64 size[], f64 modified[], names
    pub fn write_result(&self, out: &mut impl Write) -> io::Result<()> {
        let name = |link: u32| self.table.name(&self.table.links[link as usize]);
        let cats = |s: &Sum| s.cats.iter().enumerate().filter(|c| *c.1 > 0).map(|c| (c.0 as u8, *c.1)).collect::<Vec<_>>();
        let mut c = Columns::default();
        let mut row_of = vec![0u32; self.dirs.len()];
        c.row(0, NONE, &self.dirs[0].all, &cats(&self.dirs[0].all), &[]);
        let mut queue = vec![0u32];
        let mut at = 0;
        while at < queue.len() {
            let d = &self.dirs[queue[at] as usize];
            let parent = row_of[queue[at] as usize];
            at += 1;
            let mut items: Vec<(u64, Item)> = d.dirs.iter().map(|&i| (self.dirs[i as usize].all.size, Item::Dir(i))).collect();
            items.extend(d.big.iter().map(|b| (b.size, Item::File(*b))));
            if d.small.size > 0 {
                items.push((d.small.size, Item::Group));
            }
            items.sort_by_key(|i| Reverse(i.0));
            for (_, item) in items {
                match item {
                    Item::Dir(i) => {
                        let k = &self.dirs[i as usize];
                        row_of[i as usize] = c.kind.len() as u32;
                        c.row(0, parent, &k.all, &cats(&k.all), name(k.link));
                        queue.push(i);
                    }
                    Item::File(b) => {
                        let s = Sum { size: b.size, alloc: b.alloc, files: 1, modified: b.modified, ..Default::default() };
                        c.row(1, parent, &s, &[(b.cat, b.size)], name(b.link));
                    }
                    Item::Group => {
                        let main = d.small.cats.iter().enumerate().max_by_key(|x| (x.1, Reverse(x.0))).unwrap();
                        c.row(2, parent, &d.small, &[(main.0 as u8, *main.1)], &[]);
                    }
                }
            }
        }
        let (mut tf, mut ts, mut tm, mut tn) = (vec![], vec![], vec![], vec![]);
        for (dir, b) in &self.top {
            tf.extend(row_of[*dir as usize].to_le_bytes());
            ts.extend(b.size.to_le_bytes());
            tm.extend(seconds(b.modified).to_le_bytes());
            push_name(&mut tn, name(b.link));
        }
        out.write_all(b"ZSM1")?;
        for n in [c.kind.len(), c.cat_id.len(), c.names.len(), self.top.len(), tn.len(), self.table.damaged as usize] {
            out.write_all(&(n as u32).to_le_bytes())?;
        }
        out.write_all(&self.files.to_le_bytes())?;
        out.write_all(&self.hardlink_bytes.to_le_bytes())?;
        for col in [&c.kind, &c.parent, &c.size, &c.alloc, &c.files, &c.dirs, &c.modified, &c.cat_count, &c.cat_id, &c.cat_size,
                    &c.names, &tf, &ts, &tm, &tn] {
            out.write_all(col)?;
        }
        Ok(())
    }
}
