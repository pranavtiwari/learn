use crate::parser::ParseError;

/// Wadler-Lindig pretty-printing document algebra.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Doc {
    Nil,
    Text(String),
    Line,
    SoftLine,
    HardLine,
    Concat(Vec<Doc>),
    Nest(usize, Box<Doc>),
    Group(Box<Doc>),
}

impl Doc {
    pub fn nil() -> Self {
        Doc::Nil
    }

    pub fn text(s: impl Into<String>) -> Self {
        Doc::Text(s.into())
    }

    pub fn line() -> Self {
        Doc::Line
    }

    pub fn softline() -> Self {
        Doc::SoftLine
    }

    pub fn hardline() -> Self {
        Doc::HardLine
    }

    pub fn concat(docs: Vec<Doc>) -> Self {
        Doc::Concat(docs)
    }

    pub fn nest(indent: usize, doc: Doc) -> Self {
        Doc::Nest(indent, Box::new(doc))
    }

    pub fn group(doc: Doc) -> Self {
        Doc::Group(Box::new(doc))
    }

    pub fn join(sep: Doc, items: Vec<Doc>) -> Self {
        let mut out = Vec::with_capacity(items.len() * 2);
        for (idx, item) in items.into_iter().enumerate() {
            if idx > 0 {
                out.push(sep.clone());
            }
            out.push(item);
        }
        Doc::Concat(out)
    }

    /// Renders this `Doc` within `max_width` columns using Wadler-Lindig layout.
    pub fn render(&self, _max_width: usize) -> String {
        todo!("implement Doc::render")
    }
}

/// Formats `src` cleanly within `max_width` columns, preserving comments idempotently.
pub fn format(_src: &str, _max_width: usize) -> Result<String, Vec<ParseError>> {
    todo!("implement format")
}
