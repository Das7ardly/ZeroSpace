//! The NTFS side: boot sector, $MFT extents and file records.
//! Every offset read from the disk is checked before use: a damaged record is
//! counted and skipped, it can never crash the scan or read outside its buffer.

use std::io::{Read, Seek, SeekFrom};

pub const ROOT: u32 = 5;
/// Records below this are NTFS' own files ($MFT, $LogFile, $Extend ...).
pub const FIRST_USER: u32 = 24;
const NONE: u32 = u32::MAX;
const CHUNK: usize = 4 << 20;

const IN_USE: u16 = 1;
const IS_DIR: u16 = 2;
const TAG_JUNCTION: u32 = 0xA000_0003;
const TAG_SYMLINK: u32 = 0xA000_000C;

/// One file or folder.
#[derive(Clone, Copy)]
pub struct Entry {
    pub size: u64,
    pub alloc: u64,
    /// Windows FILETIME: 100 ns since 1601.
    pub modified: u64,
    pub first_link: u32,
    pub seq: u16,
    pub in_use: bool,
    pub is_dir: bool,
    /// Junction or symbolic link: its target is counted where it really is.
    pub is_link: bool,
}

/// One name of a file. A hard-linked file has several.
#[derive(Clone, Copy)]
pub struct Link {
    pub entry: u32,
    pub parent: u32,
    pub parent_seq: u16,
    name_len: u16,
    name_at: u32,
    pub next: u32,
}

pub struct Table {
    pub entries: Vec<Entry>,
    pub links: Vec<Link>,
    names: Vec<u16>,
    pub damaged: u32,
}

impl Table {
    pub fn name(&self, l: &Link) -> &[u16] {
        &self.names[l.name_at as usize..][..l.name_len as usize]
    }

    pub fn links_of(&self, entry: u32) -> impl Iterator<Item = u32> + '_ {
        let mut at = self.entries[entry as usize].first_link;
        std::iter::from_fn(move || {
            if at == NONE {
                return None;
            }
            let this = at;
            at = self.links[at as usize].next;
            Some(this)
        })
    }
}

fn u16_at(b: &[u8], at: usize) -> Option<u16> {
    Some(u16::from_le_bytes(b.get(at..at + 2)?.try_into().ok()?))
}
fn u32_at(b: &[u8], at: usize) -> Option<u32> {
    Some(u32::from_le_bytes(b.get(at..at + 4)?.try_into().ok()?))
}
fn u64_at(b: &[u8], at: usize) -> Option<u64> {
    Some(u64::from_le_bytes(b.get(at..at + 8)?.try_into().ok()?))
}

struct Volume<R> {
    disk: R,
    cluster: u64,
    record: usize,
    /// Where $MFT lies on the disk: (first cluster in the file, disk cluster, clusters).
    runs: Vec<(u64, u64, u64)>,
}

impl<R: Read + Seek> Volume<R> {
    /// Read `buf` from byte `at` of $MFT. Both must be whole clusters or records.
    fn read_mft(&mut self, at: u64, buf: &mut [u8]) -> Result<(), String> {
        let mut done = 0usize;
        while done < buf.len() {
            let pos = at + done as u64;
            let vcn = pos / self.cluster;
            let i = self.runs.partition_point(|r| r.0 <= vcn);
            let run = i.checked_sub(1).map(|i| self.runs[i]).filter(|r| vcn < r.0 + r.2);
            let (first, lcn, len) = run.ok_or("part of the file table was not found")?;
            let inside = pos - first * self.cluster;
            let n = ((len * self.cluster - inside) as usize).min(buf.len() - done);
            let from = lcn.checked_mul(self.cluster).and_then(|b| b.checked_add(inside)).ok_or("bad disk address")?;
            self.disk.seek(SeekFrom::Start(from)).map_err(|e| format!("seek: {e}"))?;
            self.disk.read_exact(&mut buf[done..done + n]).map_err(|e| format!("reading the file table: {e}"))?;
            done += n;
        }
        Ok(())
    }

    fn read_record(&mut self, index: u64) -> Result<Vec<u8>, String> {
        // whole 4 KB blocks: a raw drive can't be read in smaller pieces
        let block = 4096u64.max(self.record as u64);
        let at = index * self.record as u64;
        let mut buf = vec![0u8; block as usize];
        self.read_mft(at / block * block, &mut buf)?;
        let start = (at % block) as usize;
        let mut rec = buf[start..start + self.record].to_vec();
        if !fix_up(&mut rec) {
            return Err("a file table record is damaged".into());
        }
        Ok(rec)
    }
}

/// NTFS replaces the last two bytes of every 512-byte sector with a check number
/// and keeps the originals in the record's header. Put them back; false = damaged.
fn fix_up(rec: &mut [u8]) -> bool {
    if rec.get(..4) != Some(b"FILE") {
        return false;
    }
    let (Some(at), Some(count)) = (u16_at(rec, 4), u16_at(rec, 6)) else { return false };
    let (at, count) = (at as usize, count as usize);
    if count != rec.len() / 512 + 1 || at + count * 2 > 510 {
        return false;
    }
    let check = [rec[at], rec[at + 1]];
    for i in 1..count {
        let end = i * 512 - 2;
        if rec[end..end + 2] != check {
            return false;
        }
        rec[end] = rec[at + i * 2];
        rec[end + 1] = rec[at + i * 2 + 1];
    }
    true
}

struct Attr<'a> {
    kind: u32,
    raw: &'a [u8],
    resident: bool,
    flags: u16,
}

impl<'a> Attr<'a> {
    fn content(&self) -> Option<&'a [u8]> {
        if !self.resident {
            return None;
        }
        let (len, at) = (u32_at(self.raw, 16)? as usize, u16_at(self.raw, 20)? as usize);
        self.raw.get(at..at.checked_add(len)?)
    }

    fn name_is(&self, wanted: &str) -> bool {
        let (Some(&len), Some(at)) = (self.raw.get(9), u16_at(self.raw, 10)) else { return false };
        let name = self.raw.get(at as usize..at as usize + len as usize * 2);
        name.is_some_and(|n| n.chunks_exact(2).map(|c| u16::from_le_bytes([c[0], c[1]])).eq(wanted.encode_utf16()))
    }

    /// (size, size on disk). None for the later pieces of a file in many extents:
    /// only the first piece carries the totals.
    fn data_sizes(&self) -> Option<(u64, u64)> {
        if self.resident {
            return Some((u32_at(self.raw, 16)? as u64, 0)); // lives inside the file table
        }
        if u64_at(self.raw, 16)? != 0 {
            return None;
        }
        let packed = self.flags & 0x80FF != 0 && u16_at(self.raw, 32)? >= 72; // compressed or sparse
        let alloc = u64_at(self.raw, if packed { 64 } else { 40 })?;
        Some((u64_at(self.raw, 48)?, alloc))
    }

    /// Add this piece's extents: (cluster in the file, cluster on disk, clusters).
    fn extents(&self, out: &mut Vec<(u64, u64, u64)>) -> Option<()> {
        let mut vcn = u64_at(self.raw, 16)?;
        let mut at = u16_at(self.raw, 32)? as usize;
        let mut lcn = 0i64;
        loop {
            let head = *self.raw.get(at)?;
            if head == 0 {
                return Some(());
            }
            let (nl, no) = ((head & 15) as usize, (head >> 4) as usize);
            if nl == 0 || nl > 8 || no > 8 {
                return None;
            }
            let mut len = [0u8; 8];
            len[..nl].copy_from_slice(self.raw.get(at + 1..at + 1 + nl)?);
            let len = u64::from_le_bytes(len);
            let off = self.raw.get(at + 1 + nl..at + 1 + nl + no)?;
            if no > 0 {
                let mut v = [if off[no - 1] & 0x80 != 0 { 0xFF } else { 0 }; 8];
                v[..no].copy_from_slice(off);
                lcn = lcn.checked_add(i64::from_le_bytes(v))?;
                out.push((vcn, u64::try_from(lcn).ok()?, len));
            }
            vcn = vcn.checked_add(len)?;
            at += 1 + nl + no;
        }
    }
}

fn attributes(rec: &[u8]) -> impl Iterator<Item = Attr<'_>> {
    let mut at = u16_at(rec, 20).unwrap_or(0) as usize;
    let end = (u32_at(rec, 24).unwrap_or(0) as usize).min(rec.len());
    std::iter::from_fn(move || {
        let kind = u32_at(rec, at)?;
        let len = u32_at(rec, at + 4)? as usize;
        if at < 24 || kind == u32::MAX || len < 24 || at + len > end {
            return None;
        }
        let raw = &rec[at..at + len];
        at += len;
        Some(Attr { kind, raw, resident: raw[8] == 0, flags: u16::from_le_bytes([raw[12], raw[13]]) })
    })
}

fn open<R: Read + Seek>(mut disk: R) -> Result<(Volume<R>, u64), String> {
    let mut boot = [0u8; 4096];
    disk.seek(SeekFrom::Start(0)).and_then(|_| disk.read_exact(&mut boot)).map_err(|e| format!("reading the drive: {e}"))?;
    if &boot[3..11] != b"NTFS    " {
        return Err("not an NTFS drive".into());
    }
    let sector = u16::from_le_bytes([boot[11], boot[12]]) as u64;
    let per = boot[13];
    let cluster = sector * if per > 128 { 1u64 << (256 - per as u32).min(31) } else { per as u64 };
    let size = boot[64] as i8;
    let record = if size < 0 { 1u64 << (-(size as i32)).min(31) } else { size as u64 * cluster };
    if !(512..=4096).contains(&sector) || !(512..=(2 << 20)).contains(&cluster) || !cluster.is_power_of_two()
        || !(1024..=65536).contains(&record) || !record.is_power_of_two()
    {
        return Err("unknown NTFS layout".into());
    }
    let mft = u64_at(&boot, 48).unwrap();
    // $MFT describes itself in record 0: start with enough of it to read that record
    let need = record.max(4096).div_ceil(cluster);
    let mut v = Volume { disk, cluster, record: record as usize, runs: vec![(0, mft, need)] };
    let first = v.read_record(0)?;
    let (mut runs, mut total, mut list) = (Vec::new(), None, None);
    for a in attributes(&first) {
        match a.kind {
            0x20 => list = Some(attribute_list(&mut v, &a)?),
            0x80 if a.raw[9] == 0 && !a.resident => {
                a.extents(&mut runs).ok_or("bad file table extents")?;
                if let Some((size, _)) = a.data_sizes() {
                    total = Some(size);
                }
            }
            _ => {}
        }
    }
    let total = total.ok_or("the file table has no size")?;
    runs.sort_unstable();
    v.runs = runs;
    // a very fragmented $MFT: the rest of its extents are in other records of itself
    if let Some(list) = list {
        let mut at = 0;
        let mut seen = vec![0u64];
        while let (Some(kind), Some(len)) = (u32_at(&list, at), u16_at(&list, at + 4)) {
            let Some(r) = u64_at(&list, at + 16) else { break };
            let r = r & 0xFFFF_FFFF_FFFF;
            if kind == 0x80 && !seen.contains(&r) {
                seen.push(r);
                let rec = v.read_record(r)?;
                let mut more = Vec::new();
                for a in attributes(&rec).filter(|a| a.kind == 0x80 && a.raw[9] == 0 && !a.resident) {
                    a.extents(&mut more).ok_or("bad file table extents")?;
                }
                v.runs.extend(more);
                v.runs.sort_unstable();
            }
            if len < 26 {
                break;
            }
            at += len as usize;
        }
    }
    Ok((v, total / record))
}

fn attribute_list<R: Read + Seek>(v: &mut Volume<R>, a: &Attr) -> Result<Vec<u8>, String> {
    if let Some(c) = a.content() {
        return Ok(c.to_vec());
    }
    let mut runs = Vec::new();
    a.extents(&mut runs).ok_or("bad attribute list")?;
    let size = u64_at(a.raw, 48).filter(|s| *s < 16 << 20).ok_or("bad attribute list")? as usize;
    let mut out = Vec::new();
    for (_, lcn, len) in runs {
        let from = lcn.checked_mul(v.cluster).ok_or("bad attribute list")?;
        let mut part = vec![0u8; (len.min((16 << 20) / v.cluster + 1) * v.cluster) as usize];
        v.disk.seek(SeekFrom::Start(from)).and_then(|_| v.disk.read_exact(&mut part)).map_err(|e| format!("attribute list: {e}"))?;
        out.extend(part);
    }
    out.truncate(size);
    Ok(out)
}

/// Read every record. `progress(done, total)` returning false stops the scan.
pub fn read_table<R: Read + Seek>(disk: R, mut progress: impl FnMut(u64, u64) -> bool) -> Result<Table, String> {
    let (mut v, total) = open(disk)?;
    if total >= NONE as u64 {
        return Err("the file table is too large".into());
    }
    let empty = Entry { size: 0, alloc: 0, modified: 0, first_link: NONE, seq: 0, in_use: false, is_dir: false, is_link: false };
    let mut t = Table {
        entries: vec![empty; total as usize],
        links: Vec::with_capacity(total as usize),
        names: Vec::with_capacity(total as usize * 20),
        damaged: 0,
    };
    let size = v.record;
    // read whole 4 KB blocks up to the end of the last one
    let bytes = (total * size as u64).div_ceil(4096) * 4096;
    let mut buf = vec![0u8; CHUNK];
    let mut at = 0u64;
    while at < bytes {
        let n = (CHUNK as u64).min(bytes - at) as usize;
        v.read_mft(at, &mut buf[..n])?;
        for (i, rec) in buf[..n].chunks_exact_mut(size).enumerate() {
            let index = at / size as u64 + i as u64;
            // free records are skipped before the check: old ones are often half overwritten
            if index < total && rec.starts_with(b"FILE") && u16_at(rec, 22).unwrap_or(0) & IN_USE != 0 {
                if fix_up(rec) {
                    t.add(index as u32, rec);
                } else {
                    t.damaged += 1;
                }
            }
        }
        at += n as u64;
        if !progress(at / size as u64, total) {
            return Err("stopped".into());
        }
    }
    Ok(t)
}

impl Table {
    fn add(&mut self, index: u32, rec: &[u8]) {
        let base = u64_at(rec, 32).unwrap_or(0) & 0xFFFF_FFFF_FFFF;
        // a file with many names or extents continues in extra records: they add to the first
        let owner = if base == 0 { index } else { base as u32 };
        if base >= self.entries.len() as u64 {
            self.damaged += 1;
            return;
        }
        if base == 0 {
            let e = &mut self.entries[index as usize];
            e.in_use = true;
            e.is_dir = u16_at(rec, 22).unwrap_or(0) & IS_DIR != 0;
            e.seq = u16_at(rec, 16).unwrap_or(0);
        }
        for a in attributes(rec) {
            match a.kind {
                0x10 => {
                    if let Some(m) = a.content().and_then(|c| u64_at(c, 8)) {
                        self.entries[owner as usize].modified = m;
                    }
                }
                0x30 => {
                    if let Some(c) = a.content() {
                        self.add_name(owner, c);
                    }
                }
                0x80 if a.raw[9] == 0 => {
                    if let Some((size, alloc)) = a.data_sizes() {
                        self.entries[owner as usize].size = size;
                        self.entries[owner as usize].alloc += alloc;
                    }
                }
                // CompactOS and compact.exe /EXE keep the packed data in this stream;
                // the normal one is then empty on disk
                0x80 if a.name_is("WofCompressedData") => {
                    if let Some((_, alloc)) = a.data_sizes() {
                        self.entries[owner as usize].alloc += alloc;
                    }
                }
                0xC0 => {
                    let tag = a.content().and_then(|c| u32_at(c, 0));
                    if matches!(tag, Some(TAG_JUNCTION | TAG_SYMLINK)) {
                        self.entries[owner as usize].is_link = true;
                    }
                }
                _ => {}
            }
        }
    }

    fn add_name(&mut self, entry: u32, c: &[u8]) {
        let (Some(parent), Some(&len), Some(&space)) = (u64_at(c, 0), c.get(64), c.get(65)) else { return };
        let Some(name) = c.get(66..66 + len as usize * 2) else { return };
        let index = parent & 0xFFFF_FFFF_FFFF;
        if space == 2 || index >= self.entries.len() as u64 {
            return; // 2 = the short 8.3 name of a file that also has its real one
        }
        let e = &mut self.entries[entry as usize];
        self.links.push(Link {
            entry,
            parent: index as u32,
            parent_seq: (parent >> 48) as u16,
            name_len: len as u16,
            name_at: self.names.len() as u32,
            next: e.first_link,
        });
        e.first_link = self.links.len() as u32 - 1;
        self.names.extend(name.chunks_exact(2).map(|b| u16::from_le_bytes([b[0], b[1]])));
    }
}
