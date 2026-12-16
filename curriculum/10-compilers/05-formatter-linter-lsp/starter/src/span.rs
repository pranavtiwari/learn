use std::fmt;

/// Byte-offset half-open source span `[start, end)`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct Span {
    pub start: usize,
    pub end: usize,
}

impl Span {
    pub fn new(start: usize, end: usize) -> Self {
        Self { start, end }
    }

    pub fn len(&self) -> usize {
        self.end.saturating_sub(self.start)
    }

    pub fn is_empty(&self) -> bool {
        self.start >= self.end
    }

    pub fn contains(&self, offset: usize) -> bool {
        self.start <= offset && offset < self.end
    }

    pub fn contains_inclusive(&self, offset: usize) -> bool {
        self.start <= offset && offset <= self.end
    }

    pub fn overlaps(&self, other: &Span) -> bool {
        let _ = other;
        todo!("implement Span::overlaps")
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
    pub fn new(_src: &str) -> Self {
        todo!("implement LineIndex::new")
    }

    pub fn line_count(&self) -> usize {
        let _ = (&self.line_starts, &self.text);
        todo!("implement LineIndex::line_count")
    }

    pub fn line_of(&self, _offset: usize) -> u32 {
        todo!("implement LineIndex::line_of")
    }

    pub fn position(&self, _offset: usize) -> Position {
        todo!("implement LineIndex::position")
    }

    pub fn offset(&self, _pos: Position) -> Option<usize> {
        todo!("implement LineIndex::offset")
    }

    pub fn range(&self, _span: Span) -> Range {
        todo!("implement LineIndex::range")
    }

    pub fn span(&self, _range: Range) -> Option<Span> {
        todo!("implement LineIndex::span")
    }
}
