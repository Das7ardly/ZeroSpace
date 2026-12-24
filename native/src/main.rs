//! zs-mft: reads the file table ($MFT) of an NTFS drive and prints the folder tree
//! with sizes, for ZeroSpace. Read-only: the drive is opened for reading and nothing
//! else on it is ever opened.
//!
//!   zs-mft \\.\C:        needs administrator rights
//!   zs-mft image.ntfs    a disk image, used by the tests
//!
//! stdin:  "<big_file> <top_files> <once|all>", then one line per file type:
//!         "E <category> <.ext>" or "N <category> <file name>"
//! stderr: "P <records read> <records in all>" while reading, or "ERROR <text>"
//! stdout: the binary result described in `write_result`; fastscan.py reads it.

mod ntfs;
mod tree;

use std::io::{self, Read, Write};

fn run() -> Result<(), String> {
    let device = std::env::args().nth(1).ok_or("usage: zs-mft <drive or image>")?;
    let mut text = String::new();
    io::stdin().read_to_string(&mut text).map_err(|e| format!("reading options: {e}"))?;
    let options = tree::Options::parse(&text)?;
    let file = std::fs::File::open(&device).map_err(|e| format!("opening {device}: {e}"))?;
    let mut last = std::time::Instant::now();
    let table = ntfs::read_table(file, |done, total| {
        if last.elapsed().as_millis() >= 100 {
            last = std::time::Instant::now();
            // the reader closing the pipe means "stop"
            return writeln!(io::stderr(), "P {done} {total}").is_ok();
        }
        true
    })?;
    let tree = tree::build(&table, &options);
    let mut out = io::BufWriter::with_capacity(1 << 20, io::stdout().lock());
    tree.write_result(&mut out).and_then(|_| out.flush()).map_err(|e| format!("writing the result: {e}"))
}

fn main() {
    if let Err(e) = run() {
        let _ = writeln!(io::stderr(), "ERROR {e}");
        std::process::exit(1);
    }
}
