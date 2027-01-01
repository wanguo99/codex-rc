//! Allowlist the public fields before measuring the escaped response. Never
//! expose native image URLs, local paths from images, private reasoning or
//! opaque MCP arguments/results in history.
use super::*;
use std::io::{self, Write};

const PAGE_BYTES: usize = 256 * 1024;
const RESERVED: usize = 48 * 1024;
const ITEM_TOO_LONG: crate::web::Fault = crate::web::Fault(
    axum::http::StatusCode::CONFLICT,
    "HTTP_409",
    "会话项目元数据超出读取预算。",
);
const TOO_LONG: crate::web::Fault = crate::web::Fault(
    axum::http::StatusCode::CONFLICT,
    "HTTP_409",
    "历史记录超出响应预算，请降低页大小。",
);

#[derive(Default)]
struct Counter(usize);
impl Write for Counter {
    fn write(&mut self, data: &[u8]) -> io::Result<usize> {
        self.0 += data.len();
        Ok(data.len())
    }
    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

pub(crate) fn bytes(value: &impl serde::Serialize) -> Api<usize> {
    let mut counter = Counter::default();
    serde_json::to_writer(&mut counter, value).map_err(|_| NATIVE)?;
    Ok(counter.0)
}

pub(super) fn check_page(value: &impl serde::Serialize) -> Api<()> {
    if bytes(value)? > PAGE_BYTES {
        return Err(TOO_LONG);
    }
    Ok(())
}

pub(crate) fn timestamp(value: &Value) -> Option<u64> {
    value.as_u64().filter(|n| *n <= 8_640_000_000_000_000)
}

pub(crate) fn is_tool(value: &Value) -> bool {
    matches!(
        value["type"].as_str(),
        Some("commandExecution" | "fileChange" | "mcpToolCall")
    )
}

pub(crate) fn turn(meta: &Value) -> Value {
    let start = meta["startedAt"].as_i64();
    let end = meta["completedAt"].as_i64();
    let duration = if meta["status"] == "completed" && end.is_some_and(|v| v > 0) {
        meta["durationMs"].as_u64().or_else(|| {
            let elapsed = end?.checked_sub(start.filter(|n| *n > 0)?)?;
            u64::try_from(elapsed).ok()?.checked_mul(1000)
        })
    } else {
        None
    };
    json!({"id":meta["id"],"status":meta["status"].as_str().unwrap_or("unknown"),
        "startedAt":start,"completedAt":end,"durationMs":duration})
}

fn field(row: &mut Value, name: &str, text: &str, max: usize) {
    let end = text
        .char_indices()
        .nth(max)
        .map_or(text.len(), |(index, _)| index);
    row[name] = json!(&text[..end]);
    if end < text.len() {
        row[if name == "text" {
            "truncatedText"
        } else {
            "truncatedOutput"
        }] = json!(true);
        row["truncated"] = json!(true);
    }
}

fn actions(item: &Value) -> Vec<Value> {
    item["commandActions"]
        .as_array()
        .into_iter()
        .flatten()
        .take(6)
        .filter_map(|a| {
            let key = match a["type"].as_str()? {
                "read" => "name",
                "search" => "query",
                "listFiles" => "path",
                _ => return None,
            };
            let text: String = a[key]
                .as_str()
                .unwrap_or_default()
                .chars()
                .take(100)
                .collect();
            Some(json!({"type":a["type"],"text":text}))
        })
        .collect()
}

/// Keep native roles and stream placeholders in the cache. Only a client
/// projection may turn a plan into a reply or divide a page's byte budget.
pub(crate) fn cached(item: &Value) -> Api<Option<Value>> {
    let Ok(id) = ident(&item["id"]) else {
        return Ok(None);
    };
    let kind = item["type"].as_str().unwrap_or_default();
    let mut row = json!({"id":id,"type":kind,"status":item["status"].as_str()});
    for key in ["startedAtMs", "completedAtMs"] {
        if let Some(time) = timestamp(&item[key]) {
            row[key] = json!(time);
        }
    }
    match kind {
        "agentMessage" | "plan" => {
            let text = item["text"].as_str().unwrap_or_default();
            field(&mut row, "text", text, 30000);
            if kind == "agentMessage" {
                row["contentVersion"] = json!(sessions::content_version(id, text));
            }
        }
        "userMessage" => {
            let Some(parts) = item["content"].as_array() else {
                return Ok(None);
            };
            let mut text = String::new();
            let mut images = Vec::new();
            let mut line = 0;
            for (n, part) in parts.iter().enumerate() {
                if n > 0 {
                    text.push('\n');
                    line += 1;
                }
                if part["type"] == "text" {
                    let value = part["text"].as_str().unwrap_or_default();
                    line += value.matches('\n').count();
                    text.push_str(value);
                } else {
                    if part["type"] == "image" && images.len() < 10 {
                        images.push(line);
                    }
                    text.push('[');
                    text.push_str(part["type"].as_str().unwrap_or("附件"));
                    text.push(']');
                }
            }
            if let Some(answer) = sessions::answer_preview(item) {
                text = answer;
            }
            field(&mut row, "text", &text, 30000);
            if !images.is_empty() {
                row["imageLines"] = json!(images);
            }
            if let Some(client) = item["clientId"]
                .as_str()
                .or_else(|| item["clientUserMessageId"].as_str())
            {
                row["clientId"] = json!(client);
            }
        }
        "commandExecution" => {
            field(
                &mut row,
                "text",
                item["command"].as_str().unwrap_or_default(),
                6000,
            );
            field(
                &mut row,
                "output",
                item["aggregatedOutput"].as_str().unwrap_or_default(),
                30000,
            );
            if item["outputDeferred"] == true {
                row["truncated"] = json!(true);
                row["truncatedOutput"] = json!(true);
            }
            for key in ["exitCode", "durationMs"] {
                row[key] = json!(item[key].as_i64());
            }
            let actions = actions(item);
            if !actions.is_empty() {
                row["activityActions"] = Value::Array(actions);
            }
        }
        "fileChange" => {
            let Some(changes) = item["changes"]
                .as_array()
                .filter(|v| v.iter().all(Value::is_object))
            else {
                return Ok(None);
            };
            for (field_name, key) in [("text", "path"), ("output", "diff")] {
                let value = changes
                    .iter()
                    .map(|change| change[key].as_str().unwrap_or_default())
                    .collect::<Vec<_>>()
                    .join("\n");
                field(&mut row, field_name, &value, 30000);
            }
        }
        "mcpToolCall" => {
            let label = |key: &str| {
                item[key]
                    .as_str()
                    .unwrap_or_default()
                    .chars()
                    .take(100)
                    .collect::<String>()
            };
            row["text"] = json!(format!("{}/{}", label("server"), label("tool")));
        }
        _ => return Ok(None),
    }
    Ok(Some(row))
}

pub(super) fn candidate(item: &Value) -> Api<Option<Value>> {
    Ok(cached(item)?.filter(|row| is_tool(row) || row["text"] != ""))
}

/// The effective text, output and timestamps are known only after merging
/// the complete native page with the verified attachment.
pub(super) fn render(row: &mut Value, limit: usize) -> Api<()> {
    if row["type"] == "plan" {
        row["type"] = json!("agentMessage");
    }
    fit(row, (PAGE_BYTES - RESERVED) / limit.max(1))
}

// Divide free space between text and output, reallocating a short field's
// unused share to its sibling. Escaped control characters cost up to 6 bytes.
pub(crate) fn fit(row: &mut Value, limit: usize) -> Api<()> {
    if bytes(row)? <= limit {
        return Ok(());
    }
    let mut fields = Vec::new();
    for key in ["text", "output"] {
        if row[key].as_str().is_some_and(|s| !s.is_empty()) {
            let size = bytes(&row[key])?;
            let original = std::mem::replace(&mut row[key], json!(""));
            fields.push((size, key, original));
        }
    }
    fields.sort_by_key(|(size, ..)| *size);
    let mut left = limit.saturating_sub(bytes(row)? + 128);
    let count = fields.len();
    for (index, (_, key, original)) in fields.into_iter().enumerate() {
        let value = original.as_str().ok_or(NATIVE)?;
        let share = left / (count - index);
        let mut used = 0;
        let length = value
            .chars()
            .take_while(|c| {
                let cost = match c {
                    '"' | '\\' | '\t' | '\n' | '\r' | '\u{8}' | '\u{c}' => 2,
                    '\u{0}'..='\u{1f}' => 6,
                    _ => c.len_utf8(),
                };
                if used + cost > share {
                    return false;
                }
                used += cost;
                true
            })
            .count();
        field(row, key, value, length);
        left -= used;
    }
    if bytes(row)? > limit {
        return Err(ITEM_TOO_LONG);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn display(item: &Value, limit: usize) -> Api<Option<Value>> {
        let mut result = candidate(item)?;
        if let Some(row) = &mut result {
            render(row, limit)?;
        }
        Ok(result)
    }

    #[test]
    fn previews_keep_native_identity_and_only_shorten_the_rendered_copy() {
        let raw = json!({"type":"plan","id":"t","text":"汉🙂".repeat(20000)});
        let cache = cached(&raw).unwrap().unwrap();
        assert_eq!(cache["type"], "plan");
        assert_eq!(cache["text"].as_str().unwrap().chars().count(), 30000);
        let view = display(&raw, 30).unwrap().unwrap();
        assert_eq!(view["type"], "agentMessage");
        assert!(view.get("contentVersion").is_none());
        assert!(view["text"].as_str().unwrap().len() < cache["text"].as_str().unwrap().len());
        let pending = json!({"type":"agentMessage","id":"stream","text":""});
        assert!(cached(&pending).unwrap().is_some());
        assert!(display(&pending, 30).unwrap().is_none());
        let agent = json!({"type":"agentMessage","id":"m","text":"x".repeat(32000)});
        let shown = display(&agent, 30).unwrap().unwrap();
        assert_eq!(
            shown["contentVersion"],
            sessions::content_version("m", &"x".repeat(32000))
        );
        assert!(shown.get("startedAtMs").is_none());
    }

    #[test]
    fn missing_or_bad_ids_are_not_anchors_and_echoes_never_override_native_ids() {
        let mut user = json!({"id":"native","type":"userMessage","clientUserMessageId":"echo",
            "content":[{"type":"text","text":"[image]"},{"type":"image","url":"private"}]});
        let cache = cached(&user).unwrap().unwrap();
        assert_eq!(cache["id"], "native");
        assert_eq!(cache["clientId"], "echo");
        assert_eq!(cache["imageLines"], json!([1]));
        user["clientId"] = json!("explicit");
        assert_eq!(cached(&user).unwrap().unwrap()["clientId"], "explicit");
        for bad in [
            json!(null),
            json!("x".repeat(129)),
            json!(""),
            json!(false),
            json!(
                "line
break"
            ),
        ] {
            user["id"] = bad;
            assert!(cached(&user).unwrap().is_none());
        }
    }

    #[test]
    fn metadata_errors_do_not_consume_an_anchor() {
        let mut item = json!({"id":"i","type":"agentMessage","text":"a","status":"z".repeat(9000)});
        assert_eq!(display(&item, 30), Err(ITEM_TOO_LONG));
        item["status"] = json!("completed");
        assert_eq!(display(&item, 30).unwrap().unwrap()["id"], "i");
        let page = json!({"turns":[],"padding":"x".repeat(PAGE_BYTES-64)});
        assert!(check_page(&page).is_ok());
        let mut full = page;
        full["nextCursor"] = json!("cursor".repeat(50));
        assert_eq!(check_page(&full), Err(TOO_LONG));
    }

    #[test]
    fn escaped_utf8_is_counted_after_projection() {
        let original = "繁體📖\u{1}\n\"\\".repeat(2000);
        let raw = json!({"id":"item","type":"commandExecution","command":"list","aggregatedOutput":original,
            "commandActions":[{"type":"read","name":"example","path":"private"},{"type":"unrelated","other":"private"}]});
        let item = display(&raw, 50).unwrap().unwrap();
        assert_eq!(item["text"], "list");
        assert_eq!(item["truncatedOutput"], true);
        assert!(original.starts_with(item["output"].as_str().unwrap()));
        assert_eq!(
            item["activityActions"],
            json!([{"type":"read","text":"example"}])
        );
        assert!(!item.to_string().contains("private"));
        assert_eq!(
            bytes(&item).unwrap(),
            serde_json::to_vec(&item).unwrap().len()
        );
        assert!(bytes(&item).unwrap() <= (PAGE_BYTES - RESERVED) / 50);
        assert!(check_page(&vec![item; 50]).is_ok());
        assert!(check_page(&"a".repeat(PAGE_BYTES)).is_err());
    }

    #[test]
    fn only_displayable_fields_and_image_placeholders_are_returned() {
        let user = json!({"id":"u","type":"userMessage","content":[
            {"type":"text","text":"A\nB"},{"type":"image","url":"private"},{"type":"localImage","path":"private"}]});
        let item = display(&user, 30).unwrap().unwrap();
        assert_eq!(item["text"], "A\nB\n[image]\n[localImage]");
        assert_eq!(item["imageLines"], json!([2]));
        assert!(!item.to_string().contains("private"));
        let mcp = json!({"id":"m","type":"mcpToolCall","server":"x","tool":"y","arguments":"private","result":{"content":"private"}});
        let tool = display(&mcp, 30).unwrap().unwrap();
        assert_eq!(tool["text"], "x/y");
        assert!(!tool.to_string().contains("private"));
        assert!(
            display(&json!({"id":"r","type":"reasoning","text":"private"}), 30)
                .unwrap()
                .is_none()
        );
        assert!(
            display(&json!({"id":"a","type":"agentMessage","text":""}), 30)
                .unwrap()
                .is_none()
        );
        assert!(timestamp(&json!(-1)).is_none());
        assert!(timestamp(&json!(8640000000000001u64)).is_none());
    }
}
