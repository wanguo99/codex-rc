//! Public failure guidance and transient progress are distinct. Raw errors,
//! response bodies, paths and transport diagnostics never enter a turn.
use serde_json::Value;

fn word(c: char) -> bool {
    c.is_alphanumeric() || c == '_'
}

pub(super) fn retry(message: &Value) -> String {
    let message: String = message
        .as_str()
        .unwrap_or_default()
        .chars()
        .take(256)
        .collect();
    let lower = message.to_ascii_lowercase();
    for (start, _) in lower.match_indices("reconnecting") {
        if lower[..start].chars().next_back().is_some_and(word) {
            continue;
        }
        let raw = lower[start + "reconnecting".len()..].trim_start_matches(['.', ' ', '…']);
        let Some((a, rest)) = raw.split_once('/') else {
            continue;
        };
        let n = rest.bytes().take_while(u8::is_ascii_digit).count();
        if (1..=5).contains(&a.len())
            && a.bytes().all(|b| b.is_ascii_digit())
            && (1..=5).contains(&n)
            && !rest[n..].chars().next().is_some_and(word)
        {
            return raw[..a.len() + 1 + n].to_owned();
        }
    }
    String::new()
}

fn sensitive(text: &str) -> bool {
    let lower = text.to_ascii_lowercase();
    [
        "authorization",
        "bearer",
        "cookie",
        "password",
        "secret",
        "token",
        "api key",
        "api-key",
        "api_key",
        "apikey",
        "sk-",
        "@",
        "密码",
        "密钥",
        "令牌",
    ]
    .iter()
    .any(|s| lower.contains(s))
        || lower
            .split(|c: char| !(c.is_ascii_alphanumeric() || matches!(c, '_' | '-' | '=')))
            .any(|s| s.len() >= 32)
}

fn header(line: &str) -> bool {
    let Some((prefix, _)) = line.split_once(':') else {
        return false;
    };
    let name = prefix.trim().to_ascii_lowercase();
    matches!(
        name.as_str(),
        "authorization"
            | "cookie"
            | "header"
            | "headers"
            | "password"
            | "secret"
            | "token"
            | "apikey"
            | "api key"
            | "api_key"
            | "location"
            | "referer"
            | "host"
    ) || (name.contains('-') && name.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-'))
}

fn help_url(url: &str) -> bool {
    let lower = url.to_ascii_lowercase();
    let Some(rest) = lower.strip_prefix("https://") else {
        return false;
    };
    let (host, path) = rest.split_once('/').unwrap_or((rest, ""));
    matches!(
        host,
        "openai.com"
            | "www.openai.com"
            | "platform.openai.com"
            | "help.openai.com"
            | "developers.openai.com"
            | "chatgpt.com"
    ) && path
        .bytes()
        .all(|b| b.is_ascii_alphanumeric() || b"._~-/".contains(&b))
        && !sensitive(url)
}

fn guidance(line: &str) -> Option<String> {
    let lower = line.to_ascii_lowercase();
    let mut plain = String::new();
    let mut result = String::new();
    let mut offset = 0;
    while let Some(pos) = lower[offset..].find("http") {
        let start = offset + pos;
        plain.push_str(&line[offset..start]);
        result.push_str(&line[offset..start]);
        if !lower[start..].starts_with("https://") && !lower[start..].starts_with("http://") {
            plain.push_str(&line[start..start + 4]);
            result.push_str(&line[start..start + 4]);
            offset = start + 4;
            continue;
        }
        let raw = line[start..]
            .split(|c: char| c.is_whitespace() || "<>\"'()[]{}，。！？；（）".contains(c))
            .next()?;
        let url = raw.trim_end_matches(|c| ".,;:!?。，；：！？".contains(c));
        let public = url.split(['?', '#']).next()?;
        result.push_str(if help_url(public) {
            public
        } else {
            "（地址已隐藏）"
        });
        result.push_str(&raw[url.len()..]);
        offset = start + raw.len();
    }
    plain.push_str(&line[offset..]);
    result.push_str(&line[offset..]);
    (!sensitive(&plain)
        && !plain.contains(['/', '\\'])
        && !plain.chars().any(|c| c.is_control() && c != '\t'))
    .then(|| result.trim().to_owned())
}

pub(crate) fn failure(turn: &Value) -> String {
    const LIMIT: usize = 4096;
    const DEFAULT: &str = "本轮执行失败。";
    let Some(message) = turn["error"]["message"].as_str() else {
        return DEFAULT.into();
    };
    let source: String = message.chars().take(LIMIT * 2).collect();
    let mut lines = Vec::new();
    for line in source.replace("\r\n", "\n").split([
        '\r', '\n', '\u{b}', '\u{c}', '\u{85}', '\u{2028}', '\u{2029}',
    ]) {
        let lower = line.to_ascii_lowercase();
        let end = lower.char_indices().find_map(|(i, c)| {
            let rest = &lower[i + c.len_utf8()..];
            (match c {
                '{' => true,
                '<' => rest.starts_with(|v: char| v.is_ascii_alphabetic() || "!?/".contains(v)),
                '[' => rest.trim_start().starts_with(['"', '{']),
                'u' => rest.starts_with("rl:") && !lower[..i].chars().next_back().is_some_and(word),
                _ => false,
            })
            .then_some(i)
        });
        let line = &line[..end.unwrap_or(line.len())];
        if header(line) {
            break;
        }
        if let Some(text) = guidance(line) {
            lines.push(text)
        }
        if end.is_some() {
            break;
        }
    }
    let joined = lines.join("\n");
    let text = joined.trim().trim_end_matches([' ', ':', ',']);
    if text.is_empty() {
        return DEFAULT.into();
    }
    if message.len() > source.len() || text.chars().count() > LIMIT {
        return text.chars().take(LIMIT - 1).chain(['…']).collect();
    }
    text.to_owned()
}
