//! Native pages are indivisible. Only a verified turn position, never a
//! rendered message or a failure description, may become a continuation.
use super::*;
use crate::web::Fault;
use axum::http::StatusCode;
use std::time::Duration;

const CHAT_LIMIT: usize = 30;
const CONFLICT: Fault = Fault(
    StatusCode::CONFLICT,
    "HTTP_409",
    "历史记录分页位置已变化，请重新打开会话。",
);

impl Budget {
    async fn read(
        &mut self,
        scope: &Scope<'_>,
        turn: &str,
        cursor: Option<&str>,
        room: usize,
        defer: bool,
    ) -> Api<(Vec<Value>, Option<String>)> {
        self.begin()?;
        let mut limit = self.batch.min(room);
        let mut result = loop {
            scope.check()?;
            let mut params = json!({"threadId":scope.id,"turnId":turn,"cursor":cursor,"limit":limit,
                "sortDirection":"desc","deferImages":true});
            if defer {
                params["deferOutput"] = json!({"commandExecution":true,"mcpToolCall":true});
            }
            let request = HistoryRead::new("thread/items/list", params)?;
            match scope
                .entry
                .history
                .read(scope.entry, request, scope.removals)
                .await
            {
                Err(HISTORY_TOO_LARGE) if limit > 1 => limit /= 2,
                response => break response?,
            }
        };
        scope.check()?;
        let (rows, next) = page(&result)?;
        if rows.len() > limit {
            return Err(NATIVE);
        }
        self.charge(projection::bytes(&result)?, rows.len());
        let mut items = Vec::with_capacity(rows.len());
        for entry in result["data"].as_array_mut().ok_or(NATIVE)? {
            if !entry["item"].is_object() {
                return Err(NATIVE);
            }
            if entry["turnId"] != turn {
                return Err(CONFLICT);
            }
            let mut item = entry["item"].take();
            ident(&item["id"])?;
            for key in ["startedAtMs", "completedAtMs"] {
                if projection::timestamp(&entry[key]).is_some() {
                    item[key] = entry[key].take();
                }
            }
            if entry["outputDeferred"] == true {
                item["outputDeferred"] = json!(true);
            }
            items.push(item);
        }
        Ok((items, next))
    }
}

fn metadata(result: &Value, previous: Option<&str>) -> Api<(Option<Value>, Option<String>)> {
    let (rows, next) = page(result)?;
    if rows.len() > 1
        || next
            .as_deref()
            .is_some_and(|s| Some(s) == previous || rows.is_empty())
    {
        return Err(CONFLICT);
    }
    let Some(row) = rows.first() else {
        return Ok((None, None));
    };
    sessions::thread_id(&row["id"])?;
    if row
        .get("items")
        .is_some_and(|v| v.as_array().is_none_or(|a| !a.iter().all(Value::is_object)))
    {
        return Err(NATIVE);
    }
    Ok((Some(row.clone()), next))
}

/// A successful resume already registered the live receiver. Failures on
/// the optional history channel must not invalidate buffered approvals.
pub(in crate::catalog) async fn latest(
    l: &Live,
    id: &str,
    initial: Option<Value>,
) -> (Api<Option<Value>>, Option<u64>) {
    let mut sequence = None;
    let result = async {
        let scope = Scope {
            entry: l,
            id,
            attached: None,
            indexed: false,
            removals: l.book()?.removals,
        };
        let data = match initial {
            Some(data) => data,
            None => {
                let args = json!({
                    "threadId":id, "limit":1, "itemsView":"notLoaded", "sortDirection":"desc"
                });
                let (page, seq) = l.rpc.request("thread/turns/list", args, None).await?;
                sequence = Some(seq);
                page
            }
        };
        scope.check()?;
        let (Some(mut first), _) = metadata(&data, None)? else {
            return Ok(None);
        };
        if first["items"]
            .as_array()
            .is_some_and(|items| !items.is_empty())
        {
            return Ok(Some(first));
        }
        let turn = ident(&first["id"])?;
        let mut budget = Budget::new(12);
        budget.charge(projection::bytes(&data)?, 0);
        let mut seen = HashSet::new();
        let mut ids = HashSet::new();
        let mut rows = Vec::new();
        let fill = async {
            let mut cursor = None;
            while budget.more() {
                let (batch, next) = budget
                    .read(&scope, turn, cursor.as_deref(), 16, true)
                    .await?;
                for item in batch {
                    if ids.insert(ident(&item["id"])?.to_owned()) {
                        rows.push(item);
                    }
                }
                let Some(next) = next else {
                    return Ok::<_, Fault>(true);
                };
                cursor = Some(advance(&mut seen, next)?);
            }
            Ok(false)
        };
        let complete = matches!(
            tokio::time::timeout(Duration::from_secs(2), fill).await,
            Ok(Ok(true))
        );
        scope.check()?;
        first["truncatedItems"] = json!(!complete);
        rows.reverse();
        first["items"] = Value::Array(rows);
        Ok(Some(first))
    }
    .await;
    (result, sequence)
}

#[derive(Default, Deserialize, serde::Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Position {
    turns: Option<String>,
    within: Option<(String, String)>,
}
impl Position {
    pub(super) fn parse(cursor: Option<&str>) -> Api<Self> {
        let Some(raw) = cursor else {
            return Ok(Self::default());
        };
        let pos: Self = serde_json::from_str(raw).map_err(|_| CONFLICT)?;
        let valid = |s: &str| !s.trim().is_empty() && s.chars().count() <= 4096;
        if (pos.turns.is_none() && pos.within.is_none())
            || pos.turns.as_deref().is_some_and(|s| !valid(s))
            || pos.within.as_ref().is_some_and(|(id, part)| {
                !valid(part) || id.trim() != id || id.is_empty() || id.chars().count() > 128
            })
        {
            return Err(CONFLICT);
        }
        Ok(pos)
    }

    // A new turn may displace the original anchor. Re-find it within the
    // small metadata window before applying any saved item cursor.
    async fn locate(
        &mut self,
        scope: &Scope<'_>,
        seen: &mut HashSet<String>,
    ) -> Api<Option<(Value, Option<String>)>> {
        for _ in 0..3 {
            scope.check()?;
            let args = json!({"threadId":scope.id,"limit":1,"itemsView":"notLoaded","cursor":self.turns,"sortDirection":"desc"});
            let (result, reason) =
                reads::observe(scope.entry.rpc.call("thread/turns/list", args)).await;
            scope.check()?;
            if result.is_err()
                && reason
                    == Some(reads::Reason::Rpc(
                        crate::rpc::Rejection::HistoryNotMaterialized,
                    ))
                && self.turns.is_none()
                && self.within.is_none()
                && scope.empty()?
            {
                return Ok(None);
            }
            let (row, next) = metadata(&result?, self.turns.as_deref())?;
            if let Some(c) = &next
                && !seen.insert(c.clone())
            {
                return Err(CONFLICT);
            }
            if self
                .within
                .as_ref()
                .is_none_or(|(id, _)| row.as_ref().is_some_and(|r| r["id"] == *id))
            {
                let start = std::mem::replace(&mut self.turns, next);
                return Ok(row.map(|meta| (meta, start)));
            }
            self.turns = Some(next.ok_or(CONFLICT)?);
        }
        Err(CONFLICT)
    }
}

struct Batch {
    items: Vec<Value>,
    has_activity: bool,
    next: Option<String>,
}

async fn collect(
    scope: &Scope<'_>,
    turn: &str,
    mut cursor: Option<String>,
    budget: &mut Budget,
    room: usize,
    limit: usize,
    chat: bool,
) -> Api<Batch> {
    let mut items = Vec::new();
    let mut seen: HashSet<String> = cursor.iter().cloned().collect();
    let mut ids = HashSet::new();
    let mut has_activity = false;
    loop {
        let (batch, next) = budget
            .read(scope, turn, cursor.as_deref(), room - items.len(), chat)
            .await?;
        for item in batch {
            let tool = projection::is_tool(&item);
            has_activity |= tool;
            if tool == chat || ids.contains(ident(&item["id"])?) {
                continue;
            }
            if let Some(view) = projection::display(&item, limit)? {
                ids.insert(ident(&item["id"])?.to_owned());
                items.push(view);
            }
        }
        cursor = next;
        if let Some(key) = &cursor
            && !seen.insert(key.clone())
        {
            return Err(CONFLICT);
        }
        if cursor.is_none() || !budget.more() || items.len() == room {
            break;
        }
    }
    items.reverse();
    Ok(Batch {
        items,
        has_activity,
        next: cursor,
    })
}

pub(super) async fn transcript(
    scope: &Scope<'_>,
    mut pos: Position,
) -> Api<(Value, Option<String>)> {
    let opening = pos.turns.is_none() && pos.within.is_none();
    let count = if !opening && pos.within.is_none() {
        2
    } else {
        1
    };
    let mut budget = Budget::new(24);
    let mut room = CHAT_LIMIT;
    let mut seen = HashSet::new();
    let mut cursors = pos.turns.iter().cloned().collect();
    let mut turns = Vec::new();
    for _ in 0..count {
        let Some((meta, start)) = pos.locate(scope, &mut cursors).await? else {
            break;
        };
        let key = sessions::thread_id(&meta["id"])?;
        if !seen.insert(key.to_owned()) {
            return Err(CONFLICT);
        }
        budget.charge(projection::bytes(&meta)?, 0);
        let cursor = pos.within.take().map(|(_, item)| item);
        let batch = collect(scope, key, cursor, &mut budget, room, CHAT_LIMIT, true).await?;
        room -= batch.items.len();
        if !batch.items.is_empty() {
            let cached = if let Some(instance) = scope.attached {
                scope
                    .entry
                    .book()?
                    .threads
                    .get(scope.id)
                    .filter(|t| t.instance == instance)
                    .and_then(|t| t.activity_count(key))
            } else {
                None
            };
            let mut row = projection::turn(&meta);
            row["items"] = Value::Array(batch.items);
            row["hasActivity"] =
                json!(batch.has_activity || cached.is_none_or(|(n, partial)| n > 0 || partial));
            row["cachedActivityCount"] = json!(cached.map(|(count, _)| count));
            turns.push(row);
        }
        if let Some(next) = batch.next {
            pos.turns = start;
            pos.within = Some((key.to_owned(), next));
            break;
        }
        if pos.turns.is_none() || !budget.more() || room == 0 {
            break;
        }
    }
    turns.reverse();
    let prefetch = opening && pos.turns.is_some() && pos.within.is_none() && budget.more();
    let next = (pos.turns.is_some() || pos.within.is_some()).then(|| json!(pos).to_string());
    let view = json!({"turns":turns,"prefetchOlder":prefetch});
    projection::check_page(&view)?;
    Ok((view, next))
}

pub(super) async fn activity(
    scope: &Scope<'_>,
    turn: &str,
    cursor: Option<String>,
    limit: usize,
) -> Api<(Vec<Value>, Option<String>)> {
    let batch = collect(
        scope,
        turn,
        cursor,
        &mut Budget::new(12),
        limit,
        limit,
        false,
    )
    .await?;
    projection::check_page(&batch.items)?;
    Ok((batch.items, batch.next))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn one_large_indivisible_page_stops_later_reads() {
        let mut b = Budget::new(24);
        assert_eq!(b.batch, 4);
        b.charge(10, 1);
        assert_eq!(b.batch, 16);
        b.charge(1024 * 1024, 12);
        assert_eq!(b.batch, 3);
        b.charge(HISTORY_BYTES, 9);
        assert_eq!(b.batch, 1);
        assert!(!b.more());
        assert!(!Budget::new(0).more());
    }

    #[test]
    fn continuation_requires_a_native_position_and_advancing_turns() {
        for bad in [
            r#"{}"#,
            r#"{"within":["","x"]}"#,
            r#"{"within":["id",""]}"#,
            r#"{"turns":" "}"#,
            r#"{"turns":"x","foreign":true}"#,
        ] {
            assert!(Position::parse(Some(bad)).is_err());
        }
        assert!(Position::parse(Some(r#"{"turns":"a","within":["id","b"]}"#)).is_ok());
        assert!(metadata(&json!({"data":[],"nextCursor":"p"}), None).is_err());
        assert!(metadata(&json!({"data":[{"id":"t"}],"nextCursor":"p"}), Some("p")).is_err());
        assert!(metadata(&json!({"data":[{"id":"x"},{"id":"y"}]}), None).is_err());
        assert!(metadata(&json!({"data":[{"id":"x","items":[false]}]}), None).is_err());
    }
}
