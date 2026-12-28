//! Explicit item-only history reads. Searching and timestamp lookup share
//! authorization and adaptive page limits but neither creates a subscription.
use super::*;
use crate::web::Fault;
use axum::http::StatusCode;
use icu_normalizer::ComposingNormalizer;
use std::{borrow::Cow, time::Duration};

const CURSOR: Fault = Fault(
    StatusCode::CONFLICT,
    "HTTP_409",
    "搜索游标过期或不属于当前查询，请重新搜索。",
);
const EMPTY: Fault = Fault(
    StatusCode::CONFLICT,
    "HTTP_409",
    "请输入 1–300 字的搜索词。",
);
const REPEATED: Fault = Fault(StatusCode::CONFLICT, "HTTP_409", "历史搜索游标未推进。");
const TIMEOUT: Fault = Fault(
    StatusCode::CONFLICT,
    "HTTP_409",
    "历史搜索超时，请稍后继续。",
);

async fn empty_probe(l: &Live, id: &str) -> Api<bool> {
    let params = json!({"threadId":id,"limit":1,"itemsView":"notLoaded","sortDirection":"desc"});
    let (result, reason) = reads::observe(l.rpc.call("thread/turns/list", params)).await;
    if reason
        == Some(reads::Reason::Rpc(
            crate::rpc::Rejection::HistoryNotMaterialized,
        ))
    {
        return Ok(true);
    }
    let data = result?;
    let (turns, next) = page(&data)?;
    Ok(turns.is_empty() && next.is_none())
}

use history::Budget;

enum Index {
    Search,
    Clock,
}

impl Budget {
    async fn read_index(
        &mut self,
        l: &Live,
        id: &str,
        scope: &history::Scope<'_>,
        index: Index,
        cursor: Option<&str>,
        mut limit: usize,
    ) -> Api<(Vec<Value>, Option<String>)> {
        self.begin()?;
        let mut result = loop {
            scope.check()?;
            let mut params = json!({
                "threadId":id,"limit":limit,"sortDirection":"desc","deferImages":true
            });
            // The first message-time read omits cursor. The search API sends
            // an explicit null for its initial page.
            if cursor.is_some() || matches!(index, Index::Search) {
                params["cursor"] = json!(cursor);
            }
            let request = HistoryRead::new("thread/items/list", params)?;
            let (reply, failure) = reads::observe(l.history.read(l, request, scope.removals)).await;
            scope.check()?;
            match reply {
                Err(HISTORY_TOO_LARGE) if limit > 1 => limit /= 2,
                Err(NATIVE)
                    if failure == Some(reads::Reason::ItemsUnavailable)
                        && cursor.is_none()
                        && scope.empty()? =>
                {
                    // Some native versions do not materialize history before
                    // the first input. Only an independent probe proves empty.
                    if empty_probe(l, id).await? && scope.empty()? {
                        return Ok((Vec::new(), None));
                    }
                    reads::note(failure);
                    return Err(NATIVE);
                }
                other => break other?,
            }
        };
        let (data, next) = page(&result)?;
        if data.len() > limit || data.iter().any(|row| !row["item"].is_object()) {
            return Err(NATIVE);
        }
        self.charge(history::projection::bytes(&result)?, data.len());
        // Do not discard half a native page: the cursor advances as one unit.
        Ok((
            std::mem::take(result["data"].as_array_mut().ok_or(NATIVE)?),
            next,
        ))
    }
}

pub(super) fn text(item: &Value) -> Cow<'_, str> {
    if item["type"] == "userMessage" {
        let mut result = String::new();
        for (i, part) in item["content"].as_array().into_iter().flatten().enumerate() {
            if i > 0 {
                result.push('\n');
            }
            match part["type"].as_str() {
                Some("text") => result.push_str(part["text"].as_str().unwrap_or_default()),
                other => {
                    result.push('[');
                    result.push_str(other.unwrap_or("附件"));
                    result.push(']');
                }
            }
        }
        Cow::Owned(result)
    } else {
        Cow::Borrowed(item["text"].as_str().unwrap_or_default())
    }
}

fn timing(row: &Value, key: &str) -> Option<u64> {
    [row, &row["item"]]
        .into_iter()
        .find_map(|source| history::projection::timestamp(&source[key]))
}

type Times = (Option<f64>, Option<f64>);

#[derive(Default)]
struct Clocks {
    // A seen but untimed item must not inherit an older item's time.
    message: Option<Option<f64>>,
    input: Option<Option<f64>>,
}

impl Clocks {
    fn observe(&mut self, row: &Value) {
        let item = &row["item"];
        let user = match item["type"].as_str() {
            Some("userMessage") => true,
            Some("agentMessage") => false,
            _ => return,
        };
        let start = timing(row, "startedAtMs");
        let end = timing(row, "completedAtMs");
        let time = if user { start.or(end) } else { end.or(start) }.map(|ms| ms as f64 / 1000.);
        if user {
            self.input.get_or_insert(time);
        }
        if self.message.is_none() && !text(item).is_empty() {
            self.message = Some(time);
        }
    }

    fn times(self) -> Times {
        (self.message.flatten(), self.input.flatten())
    }
}

pub(crate) async fn times(l: &Live, id: &str, archived: bool) -> Api<Times> {
    let access = history::authorize(l, id, history::Purpose::Transcript, archived).await?;
    if let Some(key) = access.attached {
        let book = l.book()?;
        let t = book
            .threads
            .get(id)
            .filter(|t| t.instance == key)
            .ok_or(STALE)?;
        let view = t.summary();
        if let Some(at) = view["lastMessageAt"].as_f64() {
            return Ok((Some(at), view["lastInputAt"].as_f64()));
        }
    }
    let mut clocks = Clocks::default();
    let mut budget = Budget::new(3);
    let mut cursor = None;
    let mut seen = HashSet::new();
    for _ in 0..3 {
        let (rows, next) = budget
            .read_index(
                l,
                id,
                &access,
                Index::Clock,
                cursor.as_deref(),
                budget.batch,
            )
            .await?;
        for row in &rows {
            clocks.observe(row);
            if clocks.message.is_some() && clocks.input.is_some() {
                return Ok(clocks.times());
            }
        }
        if !budget.more() || (access.indexed && clocks.message.is_some()) {
            break;
        }
        let Some(next) = next else { break };
        if !seen.insert(next.clone()) {
            break;
        }
        cursor = Some(next);
    }
    Ok(clocks.times())
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Request {
    query: String,
    cursor: Option<String>,
    #[serde(default)]
    archived: bool,
    #[serde(default)]
    keywords: bool,
}

fn whitespace(c: char) -> bool {
    c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c)
}

fn nfc(value: &str) -> Cow<'_, str> {
    ComposingNormalizer::new_nfc().normalize(value)
}

// Match literal characters case-insensitively without changing the number
// of code points. An expansion such as ß -> SS must not shift the excerpt.
fn simple(c: char) -> char {
    // CPython re.IGNORECASE also pairs the two ST ligatures. Both
    // expand to two letters in uppercase but occupy one source position.
    if c == 'ﬅ' {
        return 'ﬆ';
    }
    let lower = c.to_lowercase().next().unwrap_or(c);
    let mut upper = lower.to_uppercase();
    let head = upper.next().unwrap_or(lower);
    if upper.next().is_some() { lower } else { head }
}

pub(crate) fn fold(s: &str) -> String {
    let mut out = String::new();
    for c in s.chars().flat_map(char::to_lowercase) {
        // Extra keywords use full case folding. Dotless i stays distinct
        // and Cherokee folds to capitals even when the input is lowercase.
        match c {
            'ı' => out.push(c),
            '\u{13f8}'..='\u{13fd}' | '\u{ab70}'..='\u{abbf}' => out.extend(c.to_uppercase()),
            _ => out.extend(c.to_uppercase().flat_map(char::to_lowercase)),
        }
    }
    out
}

struct Pattern {
    literal: String,
    others: Vec<String>,
}

impl Pattern {
    fn new(needle: &str, keywords: bool) -> Self {
        let mut terms = if keywords {
            needle
                .split(whitespace)
                .filter(|s| !s.is_empty())
                .collect::<Vec<_>>()
        } else {
            vec![needle]
        };
        terms.sort_by_key(|s| std::cmp::Reverse(s.chars().count()));
        let mut seen = HashSet::new();
        terms.retain(|term| seen.insert(*term));
        Self {
            literal: terms[0].chars().map(simple).collect(),
            others: terms[1..].iter().map(|s| fold(s)).collect(),
        }
    }

    fn excerpt(&self, source: &str) -> Option<String> {
        let value = nfc(source);
        let normalized: String = value.chars().map(simple).collect();
        let start = normalized.find(&self.literal)?;
        if !self.others.is_empty() {
            let folded = fold(&value);
            if self.others.iter().any(|term| !folded.contains(term)) {
                return None;
            }
        }
        let hit = normalized[..start].chars().count();
        let from = hit.saturating_sub(100);
        Some(
            value
                .chars()
                .skip(from)
                .take(hit - from + self.literal.chars().count() + 100)
                .collect(),
        )
    }

    fn matches(&self, entries: &[Value]) -> (Vec<Value>, usize) {
        let mut found = Vec::new();
        let mut seen = HashSet::new();
        let mut partial = 0;
        for row in entries {
            let item = &row["item"];
            let (Some(turn), Some(id)) = (row["turnId"].as_str(), item["id"].as_str()) else {
                continue;
            };
            let role = match item["type"].as_str() {
                Some("agentMessage" | "plan") => "agent",
                Some("userMessage") => "user",
                _ => continue,
            };
            if turn.is_empty() || id.is_empty() || !seen.insert((turn, id)) {
                continue;
            }
            let source = text(item);
            let bounded = if let Some((end, _)) = source.char_indices().nth(100_000) {
                partial += 1;
                &source[..end]
            } else {
                &source
            };
            if let Some(excerpt) = self.excerpt(bounded) {
                found.push(json!({"turnId":turn,"itemId":id,"role":role,"excerpt":excerpt,
                    "startedAtMs":timing(row,"startedAtMs"),"completedAtMs":timing(row,"completedAtMs")}));
            }
        }
        (found, partial)
    }
}

async fn scan_items(
    l: &Live,
    id: &str,
    scope: &history::Scope<'_>,
    mut cursor: Option<String>,
) -> Api<(Vec<Value>, Option<String>)> {
    let mut budget = Budget::new(2);
    let mut entries = Vec::new();
    let mut seen: HashSet<_> = cursor.iter().cloned().collect();
    for _ in 0..2 {
        let limit = budget.batch.min(20 - entries.len());
        let (mut rows, next) = budget
            .read_index(l, id, scope, Index::Search, cursor.as_deref(), limit)
            .await?;
        let short = rows.len() < limit;
        entries.append(&mut rows);
        cursor = next;
        let Some(anchor) = &cursor else { break };
        if !seen.insert(anchor.clone()) {
            return Err(REPEATED);
        }
        if short || !budget.more() {
            break;
        }
    }
    Ok((entries, cursor))
}

pub(super) async fn history_search(
    State(app): State<App>,
    user: User,
    Path((target, id)): Path<(String, String)>,
    Json(request): Json<Request>,
) -> ReadResponse {
    let l = live(&app, &user, &target, None).await?;
    l.thread_scope.require(&id)?;
    reads::run(&app, &user, &l, Kind::Native, async {
        if !(1..=300).contains(&request.query.chars().count())
            || request
                .cursor
                .as_ref()
                .is_some_and(|v| v.chars().count() > 16384)
        {
            return Err(BAD);
        }
        let scope =
            history::authorize(&l, &id, history::Purpose::Transcript, request.archived).await?;
        let needle = nfc(request.query.trim_matches(whitespace));
        if needle.is_empty() || needle.chars().count() > 300 {
            return Err(EMPTY);
        }
        let purpose = json!([
            "history-search",
            id,
            request.archived,
            request.keywords,
            needle
        ]);
        let cursor = request.cursor.as_deref().filter(|s| !s.is_empty());
        let position =
            crate::tokens::history_read(&app, &user, &l, &purpose, cursor).map_err(|_| CURSOR)?;
        let (anchor, pages) = if let Some(value) = position {
            let (token, n): (String, u8) = serde_json::from_str(&value).map_err(|_| CURSOR)?;
            if token.is_empty() || !(1..100).contains(&n) {
                return Err(CURSOR);
            }
            (Some(token), n)
        } else {
            (None, 0)
        };
        let (entries, next) =
            tokio::time::timeout(Duration::from_secs(8), scan_items(&l, &id, &scope, anchor))
                .await
                .map_err(|_| TIMEOUT)??;
        let limit_reached = next.is_some() && pages + 1 >= 100;
        let next = next
            .filter(|_| !limit_reached)
            .map(|cursor| json!([cursor, pages + 1]).to_string());
        let next = crate::tokens::history_issue(&app, &user, &l, &purpose, next, 900)?;
        let (matches, partial) = Pattern::new(&needle, request.keywords).matches(&entries);
        scope.check()?;
        Ok(Json(
            json!({"matches":matches,"partialCount":partial,"scanned":entries.len(),
            "nextCursor":next,"limitReached":limit_reached}),
        ))
    })
    .await
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn item_clocks_prefer_envelope_and_never_guess_from_an_older_message() {
        let mut clocks = Clocks::default();
        clocks.observe(&json!({"item":{"type":"plan","text":"no","completedAtMs":1000}}));
        clocks.observe(
            &json!({"item":{"type":"agentMessage","text":"latest","startedAtMs":-10},
            "completedAtMs":8_640_000_000_000_001_u64}),
        );
        clocks.observe(&json!({"item":{"type":"agentMessage","text":"old","completedAtMs":1234}}));
        clocks.observe(&json!({"item":{"type":"userMessage","content":[],"startedAtMs":23,"completedAtMs":1200},"startedAtMs":750}));
        assert_eq!(clocks.times(), (None, Some(0.75)));
    }

    #[test]
    fn normalized_literal_keeps_excerpt_offsets_and_case_insensitive_keywords() {
        let prefix = "数".repeat(120);
        let suffix = "🟢".repeat(200);
        let input = format!("{prefix}Cafe\u{301}.*{suffix}");
        let expected = format!("{}Café.*{}", "数".repeat(100), "🟢".repeat(100));
        let literal = Pattern::new("CAFÉ.*", false);
        assert_eq!(literal.excerpt(&input), Some(expected));
        assert_eq!(literal.excerpt("café x"), None);
        let words = Pattern::new("schedule Straße schedule", true);
        assert!(words.excerpt("STRASSE, then SCHEDULE").is_some());
        assert!(words.excerpt("schedule only").is_none());
    }

    #[test]
    fn literal_equivalence_is_distinct_from_full_keyword_folding() {
        let source = "ﬅ K ſ İ ς ΰ";
        assert_eq!(
            Pattern::new(&nfc("ﬆ K S ı Σ ΰ"), false).excerpt(source),
            Some(nfc(source).into_owned())
        );
        assert_eq!(Pattern::new("SS", false).excerpt("ß"), None);
        assert_eq!(
            fold("ẞ ß ﬃ ς ſ İ ı ꭰ Ꭰ ᏸ"),
            "ss ss ffi σ s i\u{307} ı Ꭰ Ꭰ Ᏸ"
        );
    }

    #[test]
    fn count_partial_once_per_distinct_turn_item_and_hide_non_chat_output() {
        let long = "字".repeat(100_000);
        let result = Pattern::new("needle",false).matches(&[
            json!({"turnId":"t","item":{"type":"plan","id":"a","text": format!("{long}needle")}}),
            json!({"turnId":"t","item":{"type":"agentMessage","id":"a","text":"needle"}}),
            json!({"turnId":"t","item":{"type":"commandExecution","id":"cmd","text":"needle"}}),
            json!({"turnId":"u","item":{"type":"userMessage","id":"a","content":[{"type":"image"},{"type":"text","text":"needle"}]}}),
            json!({"turnId":"v","item":{"type":"plan","id":"a","text":"needle","startedAtMs":12}, "completedAtMs":30}),
        ]);
        assert_eq!(result.1, 1);
        assert_eq!(result.0.len(), 2);
        assert_eq!(result.0[0]["role"], "user");
        assert_eq!(result.0[0]["excerpt"], "[image]\nneedle");
        assert_eq!(
            result.0[1],
            json!({"role":"agent","turnId":"v","itemId":"a","excerpt":"needle","startedAtMs":12,"completedAtMs":30})
        );
    }
}
