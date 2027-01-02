//! Small, bounded subset of Atom used by GitHub. Unsupported XML falls back
//! to the API. No DTDs, entity expansion, external references or URL fetching.
use super::{Candidate, Failure, MAX_TAGS, TAG_PREFIX, release_version};
use std::collections::BTreeMap;

const NS: &str = "http://www.w3.org/2005/Atom";
const SPACE: [char; 4] = [' ', '\n', '\t', '\r'];
type Attributes<'a> = BTreeMap<&'a str, &'a str>;

struct Element<'a> {
    name: &'a str,
    attrs: Attributes<'a>,
}

// Accept the five predefined entities and numeric XML character references
// in release notes. Never decode them into tag names or link destinations.
fn references(text: &str) -> bool {
    text.split('&').skip(1).all(|tail| {
        let Some((entity, _)) = tail.split_once(';') else {
            return false;
        };
        let number = match entity {
            "amp" | "lt" | "gt" | "quot" | "apos" => return true,
            _ if entity.starts_with("#x") => u32::from_str_radix(&entity[2..], 16),
            _ if entity.starts_with('#') => entity[1..].parse(),
            _ => return false,
        };
        matches!(
            number,
            Ok(9 | 10 | 13 | 32..=0xd7ff | 0xe000..=0xfffd | 0x10000..=0x10ffff)
        )
    })
}

fn name<'a>(input: &mut &'a str) -> Option<&'a str> {
    let n = input
        .bytes()
        .take_while(|c| c.is_ascii_alphanumeric() || b"._:-".contains(c))
        .count();
    let word = input.get(..n)?;
    if n > 128 || !word.as_bytes().first()?.is_ascii_alphabetic() {
        return None;
    }
    *input = &input[n..];
    Some(word)
}

fn start<'a>(input: &mut &'a str) -> Option<(Element<'a>, bool)> {
    let name = name(input)?;
    let mut attrs = Attributes::new();
    loop {
        let trimmed = input.trim_start_matches(SPACE);
        if let Some(rest) = trimmed
            .strip_prefix("/>")
            .or_else(|| trimmed.strip_prefix('>'))
        {
            *input = rest;
            return Some((Element { name, attrs }, trimmed.starts_with('/')));
        }
        if input.len() == trimmed.len() || attrs.len() >= 64 {
            return None;
        }
        *input = trimmed;
        let key = self::name(input)?;
        let quoted = input
            .trim_start_matches(SPACE)
            .strip_prefix('=')?
            .trim_start_matches(SPACE);
        let quote = quoted.chars().next().filter(|c| matches!(c, '"' | '\''))?;
        let (value, rest) = quoted[1..].split_once(quote)?;
        if value.contains('<') || !references(value) || attrs.insert(key, value).is_some() {
            return None;
        }
        *input = rest;
    }
}

fn is_atom(stack: &[Element<'_>], local: &str) -> bool {
    let Some(element) = stack.last() else {
        return false;
    };
    let (key, found) = match element.name.split_once(':') {
        Some((prefix, suffix)) => (format!("xmlns:{prefix}"), suffix),
        None => ("xmlns".to_owned(), element.name),
    };
    found == local
        && stack
            .iter()
            .rev()
            .find_map(|e| e.attrs.get(key.as_str()))
            .copied()
            == Some(NS)
}

fn tags(xml: &str) -> Option<Vec<Candidate>> {
    let mut rest = xml.strip_prefix('\u{feff}').unwrap_or(xml);
    if let Some(declaration) = rest.strip_prefix("<?xml") {
        rest = declaration.split_once("?>")?.1;
    }
    let mut stack: Vec<Element<'_>> = Vec::new();
    let mut seen_feed = false;
    let mut tags = BTreeMap::new();
    while !rest.is_empty() {
        let end = rest.find('<').unwrap_or(rest.len());
        let text = &rest[..end];
        if (stack.is_empty() && !text.trim_matches(SPACE).is_empty())
            || text.contains("]]>")
            || !references(text)
        {
            return None;
        }
        if end == rest.len() {
            break;
        }
        rest = &rest[end + 1..];
        if let Some(comment) = rest.strip_prefix("!--") {
            let (text, tail) = comment.split_once("-->")?;
            if text.contains("--") {
                return None;
            }
            rest = tail;
        } else if let Some(text) = rest.strip_prefix("![CDATA[") {
            if stack.is_empty() {
                return None;
            }
            rest = text.split_once("]]>")?.1;
        } else if let Some(close) = rest.strip_prefix('/') {
            rest = close;
            if stack.pop()?.name != name(&mut rest)? {
                return None;
            }
            rest = rest.trim_start_matches(SPACE).strip_prefix('>')?;
        } else {
            let (element, empty) = start(&mut rest)?;
            stack.push(element);
            match stack.len() {
                1 => {
                    if seen_feed || !is_atom(&stack, "feed") {
                        return None;
                    }
                    seen_feed = true;
                }
                3 if is_atom(&stack[..2], "entry") && is_atom(&stack, "link") => {
                    let attrs = &stack[2].attrs;
                    if attrs.get("rel") == Some(&"alternate")
                        && let Some(tag) =
                            attrs.get("href").and_then(|v| v.strip_prefix(TAG_PREFIX))
                        && let Some((_, stable, _)) = release_version(tag)
                    {
                        tags.insert(
                            tag,
                            Candidate {
                                version: tag.to_owned(),
                                preview: !stable,
                                assets: None,
                            },
                        );
                        if tags.len() > MAX_TAGS {
                            return None;
                        }
                    }
                }
                65.. => return None,
                _ => {}
            }
            if empty {
                stack.pop();
            }
        }
    }
    (stack.is_empty() && !tags.is_empty()).then(|| tags.into_values().collect())
}

pub(super) fn parse(body: &[u8]) -> Result<Vec<Candidate>, Failure> {
    let xml = std::str::from_utf8(body).map_err(|_| Failure::Invalid)?;
    if xml.contains("<!DOCTYPE") || xml.bytes().any(|b| b < 32 && !b"\n\r\t".contains(&b)) {
        return Err(Failure::Invalid);
    }
    tags(xml).ok_or(Failure::Invalid)
}
