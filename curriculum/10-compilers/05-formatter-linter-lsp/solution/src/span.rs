use std::fmt;

/// Byte-offset half-open source span `[start, end)`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct Span {
    pub start: usize,
    pub end: usize,
}

impl Span {
    /// Constructs a new `Span` from `[start, end)`.
    pub fn new(start: usize, end: usize) -> Self {
        Self { start, end }
    }

    /// Length in bytes.
    pub fn len(&self) -> usize {
        self.end.saturating_sub(self.start)
    }

    /// Returns `true` when `start >= end`.
    pub fn is_empty(&self) -> bool {
        self.start >= self.end
    }

    /// Returns `true` when `offset` lies inside `[start, end)`.
    pub fn contains(&self, offset: usize) -> bool {
        self.start <= offset && offset < self.end
    }

    /// Returns `true` when `offset` lies inside `[start, end]`.
    pub fn contains_inclusive(&self, offset: usize) -> bool {
        self.start <= offset && offset <= self.end
    }

    /// Returns `true` when two spans overlap (or share the same non-empty region / same point).
    pub fn overlaps(&self, other: &Span) -> bool {
        if self.is_empty() && other.is_empty() {
            self.start == other.start
        } else if self.is_empty() {
            other.start <= self.start && self.start < other.end
        } else if other.is_empty() {
            self.start <= other.start && other.start < self.end
        } else {
            self.start < other.end && other.start < self.end
        }
    }
}

impl fmt::Display for Span {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}..{}", self.start, self.end)
    }
}

/// 0-based LSP line and UTF-16 code-unit column.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct Position {
    pub line: u32,
    pub character: u32,
}

impl Position {
    pub fn new(line: u32, character: u32) -> Self {
        Self { line, character }
    }
}

/// Half-open LSP range `[start, end)`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub struct Range {
    pub start: Position,
    pub end: Position,
}

impl Range {
    pub fn new(start: Position, end: Position) -> Self {
        Self { start, end }
    }
}

/// Converts between UTF-8 byte offsets and LSP `(line, utf16_character)` positions.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LineIndex {
    line_starts: Vec<usize>,
    text: String,
}

impl LineIndex {
    /// Builds a `LineIndex` for `src`.
    pub fn new(src: &str) -> Self {
        let mut line_starts = vec![0];
        for (idx, b) in src.bytes().enumerate() {
            if b == b'\n' {
                line_starts.push(idx + 1);
            }
        }
        Self {
            line_starts,
            text: src.to_string(),
        }
    }

    /// Number of lines in the indexed document (at least 1).
    pub fn line_count(&self) -> usize {
        self.line_starts.len()
    }

    /// Returns the 0-based line number containing `offset`.
    pub fn line_of(&self, offset: usize) -> u32 {
        let clamped = offset.min(self.text.len());
        match self.line_starts.binary_search(&clamped) {
            Ok(idx) => idx as u32,
            Err(idx) => idx.saturating_sub(1) as u32,
        }
    }

    /// Converts a byte offset to a 0-based LSP `Position` (UTF-16 character column).
    pub fn position(&self, offset: usize) -> Position {
        let clamped = offset.min(self.text.len());
        let line_idx = self.line_of(clamped) as usize;
        let line_start = self.line_starts[line_idx];
        let mut utf16_col = 0u32;
        for (rel_idx, ch) in self.text[line_start..].char_indices() {
            let abs_idx = line_start + rel_idx;
            if abs_idx >= clamped || ch == '\n' {
                break;
            }
            utf16_col += ch.len_utf16() as u32;
        }
        Position::new(line_idx as u32, utf16_col)
    }

    /// Converts an LSP `Position` (0-based line, UTF-16 code units) to a UTF-8 byte offset.
    ///
    /// Returns `None` if `pos.line` is out of range, `pos.character` exceeds the line's
    /// UTF-16 length (excluding `\n` / `\r\n`), or `pos.character` splits a UTF-16 surrogate pair.
    pub fn offset(&self, pos: Position) -> Option<usize> {
        let line_idx = pos.line as usize;
        let line_start = *self.line_starts.get(line_idx)?;
        let raw_line_end = if line_idx + 1 < self.line_starts.len() {
            self.line_starts[line_idx + 1].saturating_sub(1) // exclude '\n'
        } else {
            self.text.len()
        };
        let line_end = if raw_line_end > line_start
            && self.text.as_bytes()[raw_line_end - 1] == b'\r'
        {
            raw_line_end - 1
        } else {
            raw_line_end
        };

        let mut utf16_col = 0u32;
        for (rel_idx, ch) in self.text[line_start..line_end].char_indices() {
            if utf16_col == pos.character {
                return Some(line_start + rel_idx);
            }
            let next_col = utf16_col + ch.len_utf16() as u32;
            if next_col > pos.character {
                // Target points into the middle of a surrogate pair.
                return None;
            }
            utf16_col = next_col;
        }
        if utf16_col == pos.character {
            Some(line_end)
        } else {
            None
        }
    }

    /// Converts a byte `Span` to an LSP `Range`.
    pub fn range(&self, span: Span) -> Range {
        Range::new(self.position(span.start), self.position(span.end))
    }

    /// Converts an LSP `Range` to a byte `Span`, returning `None` if invalid or inverted.
    pub fn span(&self, range: Range) -> Option<Span> {
        let start = self.offset(range.start)?;
        let end = self.offset(range.end)?;
        if start <= end {
            Some(Span::new(start, end))
        } else {
            None
        }
    }
}
