//! One persisted item, independent of transcript pages, bookmarks and live previews.
use super::*;
use crate::web::INVALID_BODY;
use std::{borrow::Cow, collections::HashMap};

const MAX_TEXT: usize = 30_000;

pub(super) fn flag(value: Option<&String>) -> Api<bool> {
    match value.map(|s| s.to_ascii_lowercase()).as_deref() {
        None | Some("0" | "false" | "f" | "n" | "no" | "off") => Ok(false),
        Some("1" | "true" | "t" | "y" | "yes" | "on") => Ok(true),
        _ => Err(INVALID_BODY),
    }
}

pub(super) async fn item(
    State(app): State<App>,
    user: User,
    Path((target, id, item_id)): Path<(String, String, String)>,
    Query(params): Query<HashMap<String, String>>,
) -> ReadResponse {
    let turn = params
        .get("turnId")
        .filter(|s| (1..=128).contains(&s.chars().count()))
        .ok_or(INVALID_BODY)?;
    let field = match params.get("field").map(String::as_str) {
        None | Some("text") => "text",
        Some("output") => "output",
        _ => return Err(INVALID_BODY.into()),
    };
    let offset = params
        .get("offset")
        .map_or(Ok(0), |s| s.trim().parse::<usize>())
        .ok()
        .filter(|&n| n <= 10_000_000)
        .ok_or(INVALID_BODY)?;
    let archived = flag(params.get("archived"))?;
    let images = flag(params.get("images"))?;
    let l = live(&app, &user, &target, None).await?;
    l.thread_scope.require(&id)?;
    let resource = if images { Kind::Image } else { Kind::Item };
    reads::run(&app, &user, &l, resource, async {
        let scope = history::authorize(&l, &id, history::Purpose::Transcript, archived).await?;
        l.recheck(&app, &user).await?;
        scope.check()?;
        if images && offset != 0 {
            return Err(MISSING);
        }
        let mut delays = [150, 400].into_iter();
        let result = loop {
            let request = HistoryRead::new(
                "thread/items/read",
                json!({"threadId":id, "turnId":turn, "itemIds":[item_id]}),
            )?;
            let result = l.history.read(&l, request, scope.removals).await?;
            scope.check()?;
            if !images
                || !result["data"].as_array().is_some_and(Vec::is_empty)
                || scope.attached.is_none()
                || !l
                    .book()?
                    .attached_root(&id)
                    .and_then(|t| t.cached_turn(turn))
                    .and_then(|row| row["items"].as_array())
                    .is_some_and(|items| {
                        items.iter().any(|it| {
                            it["id"] == item_id
                                && it["type"] == "userMessage"
                                && it["imageLines"]
                                    .as_array()
                                    .is_some_and(|lines| !lines.is_empty())
                        })
                    })
            {
                break result;
            }
            let Some(delay) = delays.next() else {
                break result;
            };
            tokio::time::sleep(std::time::Duration::from_millis(delay)).await;
            l.recheck(&app, &user).await?;
            scope.check()?;
        };
        scope.check()?;
        let row = result["data"]
            .as_array()
            .ok_or(NATIVE)?
            .iter()
            .find(|entry| entry["turnId"] == *turn && entry["item"]["id"] == item_id)
            .ok_or(MISSING)?;
        if images {
            if row["item"]["type"] != "userMessage" {
                return Err(MISSING);
            }
            let urls = row["item"]["content"]
                .as_array()
                .ok_or(NATIVE)?
                .iter()
                .filter(|v| v["type"] == "image")
                .take(10)
                .map(|v| {
                    v["url"]
                        .as_str()
                        .filter(|s| s.len() <= 1_350_000)
                        .map(str::to_owned)
                })
                .collect();
            let previews = crate::raster::images(urls, true).await?;
            l.recheck(&app, &user).await?;
            scope.check()?;
            return Ok(Json(
                json!({"images":previews,"text":"","totalLength":0,"nextOffset":null}),
            ));
        }
        let text = content(&row["item"], field)?;
        Ok(Json(chunk(&text, offset)))
    })
    .await
}

// Only project the requested public field. In particular, raw tool results,
// image data and MCP arguments never become text.
fn content<'a>(item: &'a Value, field: &str) -> Api<Cow<'a, str>> {
    let value = |key: &str| item[key].as_str().unwrap_or_default();
    match (item["type"].as_str(), field) {
        (Some("userMessage" | "agentMessage" | "plan"), "text") => Ok(search::text(item)),
        (Some("commandExecution"), "text") => Ok(Cow::Borrowed(value("command"))),
        (Some("commandExecution"), "output") => Ok(Cow::Borrowed(value("aggregatedOutput"))),
        (Some("mcpToolCall"), "text") => Ok(Cow::Owned(format!(
            "{:.100}/{:.100}",
            value("server"),
            value("tool")
        ))),
        (Some("fileChange"), "text" | "output") => {
            let key = if field == "text" { "path" } else { "diff" };
            let mut text = String::new();
            for (n, change) in item["changes"]
                .as_array()
                .ok_or(MISSING)?
                .iter()
                .enumerate()
            {
                if !change.is_object() {
                    return Err(MISSING);
                }
                if n > 0 {
                    text.push('\n');
                }
                text.push_str(change[key].as_str().unwrap_or_default());
            }
            Ok(Cow::Owned(text))
        }
        _ => Err(MISSING),
    }
}

fn chunk(value: &str, offset: usize) -> Value {
    let total = value.chars().count();
    let text = value
        .chars()
        .skip(offset)
        .take(MAX_TEXT)
        .collect::<String>();
    let end = offset + MAX_TEXT;
    json!({"text":text, "totalLength":total, "nextOffset":(end < total).then_some(end)})
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn scalar_positions_continue_across_multibyte_and_combining_marks() {
        let source = "汉".repeat(MAX_TEXT - 1) + "🙂e\u{301}";
        let head = chunk(&source, 0);
        assert_eq!(head["nextOffset"], MAX_TEXT);
        assert_eq!(head["totalLength"], MAX_TEXT + 2);
        let rest = chunk(&source, MAX_TEXT);
        assert_eq!(rest["text"], "e\u{301}");
        assert!(rest["nextOffset"].is_null());
        assert_eq!(
            chunk("x", 10_000_000),
            json!({"text":"","totalLength":1,"nextOffset":null})
        );
        assert!(chunk(&source, 2)["nextOffset"].is_null());
    }

    #[test]
    fn only_public_fields_can_be_projected() {
        let tool = json!({"type":"mcpToolCall", "server":"汉".repeat(101), "tool":"🙂".repeat(101), "result":"private"});
        assert_eq!(
            content(&tool, "text").unwrap(),
            format!("{}/{}", "汉".repeat(100), "🙂".repeat(100))
        );
        assert_eq!(content(&tool, "output"), Err(MISSING));
        for row in [
            json!({"type":"reasoning","text":"hidden"}),
            json!({"type":"fileChange","changes":[null]}),
        ] {
            assert_eq!(content(&row, "text"), Err(MISSING));
        }
    }
}
