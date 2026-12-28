//! A native home proves a path is addressable. Opening a goal file also needs a scoped receipt.
use super::*;
use crate::{crypto, web::Fault};
use icu_properties::{
    CodePointMapData,
    props::{GeneralCategory, GeneralCategoryGroup as G},
};
use uuid::Uuid;

const DIRECT: usize = 4000;
const PREFIX: &str = "Read the Codex goal objective file at ";
const SUFFIX: &str = " before continuing.";
const NAME: &str = "goal-objective.md";
const fn conflict(text: &'static str) -> Fault {
    Fault(axum::http::StatusCode::CONFLICT, "HTTP_409", text)
}
const CHANGED: Fault = conflict("任务目标已变化，请刷新核对。");
const INVALID: Fault = conflict("无法核对任务目标。");

pub(crate) fn is_reference(s: &str) -> bool {
    s.starts_with(PREFIX) && s.ends_with(SUFFIX)
}

fn windows_name(s: &str) -> bool {
    if s.ends_with([' ', '.']) || s.contains([':', '<', '>', '"', '|', '?', '*']) {
        return false;
    }
    let stem = s
        .split('.')
        .next()
        .unwrap_or_default()
        .trim_end_matches(' ')
        .to_uppercase();
    !matches!(
        stem.as_str(),
        "CON" | "PRN" | "AUX" | "NUL" | "CONIN$" | "CONOUT$"
    ) && !stem
        .strip_prefix("COM")
        .or_else(|| stem.strip_prefix("LPT"))
        .is_some_and(|n| n.chars().count() == 1 && "123456789¹²³".contains(n))
}

struct Home<'a>(&'a str, char);
impl<'a> Home<'a> {
    fn parse(raw: &'a str) -> Option<Self> {
        let m = CodePointMapData::<GeneralCategory>::new();
        if raw.len() >= 4096
            || raw.trim() != raw
            || raw.chars().any(|c| {
                c != ' ' && (G::Other.contains(m.get(c)) || G::Separator.contains(m.get(c)))
            })
        {
            return None;
        }
        let (sep, rest) = if let Some(s) = raw.strip_prefix('/') {
            ('/', s)
        } else if raw.as_bytes().first()?.is_ascii_alphabetic() {
            ('\\', raw.get(1..)?.strip_prefix(":\\")?)
        } else {
            return None;
        };
        if rest.split(sep).any(|s| {
            matches!(s, "" | "." | "..")
                || s.contains(['/', '\\'])
                || (sep == '\\' && !windows_name(s))
        }) {
            return None;
        }
        let home = Self(raw, sep);
        let path = home.path(Uuid::nil());
        (path.len() < 4096 && path.chars().count() + PREFIX.len() + SUFFIX.len() <= DIRECT)
            .then_some(home)
    }
    fn path(&self, id: Uuid) -> String {
        let Self(h, s) = self;
        format!("{h}{s}attachments{s}{id}{s}{NAME}")
    }
    fn key(&self, text: &str) -> Option<Uuid> {
        let path = text.strip_prefix(PREFIX)?.strip_suffix(SUFFIX)?;
        let id = Uuid::try_parse(path.rsplit(self.1).nth(1)?).ok()?;
        (id.get_version_num() == 4
            && id.get_variant() == uuid::Variant::RFC4122
            && self.path(id) == path)
            .then_some(id)
    }
}

pub(crate) fn revision(g: &Value) -> String {
    let wire = json!([
        g["threadId"],
        g["createdAt"],
        g["objective"],
        g["status"],
        g["tokenBudget"]
    ]);
    crypto::sha256(crypto::ascii_json(&wire.to_string()).as_bytes())
}

fn stamp(l: &Live, id: &str) -> Api<(Uuid, u64)> {
    l.thread_scope.require(id)?;
    if !l.usable() {
        return Err(STALE);
    }
    let b = l.book()?;
    let t = b.attached_root(id).ok_or(STALE)?;
    Ok((t.instance, t.goal_seq))
}

fn decode(mut result: Value, id: &str) -> Api<Option<Value>> {
    let mut g = result.get_mut("goal").ok_or(INVALID)?.take();
    if g.is_null() {
        return Ok(None);
    }
    let text = g["objective"].as_str().ok_or(INVALID)?;
    if g["threadId"] != id {
        return Err(conflict("目标会话不匹配。"));
    }
    // Recognize the complete wrapper before clipping, but never authorize a clipped goal.
    if text.chars().count() > DIRECT {
        g["updatedAt"] = Value::Null
    }
    Ok(Some(g))
}

pub(crate) async fn get(l: &Live, id: &str) -> Api<Option<Value>> {
    let before = stamp(l, id)?;
    let r = l
        .rpc
        .call("thread/goal/get", json!({"threadId":id}))
        .await?;
    let after = stamp(l, id)?;
    if before.0 != after.0 {
        return Err(STALE);
    }
    if before.1 != after.1 {
        return Err(CHANGED);
    }
    decode(r, id)
}

fn view(g: &Value) -> Value {
    let text = g["objective"].as_str().unwrap_or_default();
    let hidden = is_reference(text);
    let updated = g["updatedAt"].as_i64();
    let objective = if hidden {
        String::new()
    } else {
        text.chars().take(DIRECT).collect()
    };
    json!({
        "objective":objective,"attachment":hidden.then_some("unavailable"),
        "status":g["status"].as_str(),"updatedAt":updated,"revision":updated.map(|_|revision(g)),
        "tokenBudget":g["tokenBudget"].as_i64(),"tokensUsed":g["tokensUsed"].as_i64(),
        "timeUsedSeconds":g.get("timeUsedSeconds").filter(|n|n.is_number())
    })
}

pub(super) async fn present_goal(l: &Live, id: &str) -> Api<Value> {
    let before = stamp(l, id)?;
    let (result, reason) = reads::observe(get(l, id)).await;
    let current = match result {
        Err(CHANGED) => return Ok(Value::Null),
        Err(NATIVE) if matches!(reason, Some(reads::Reason::Rpc(_))) => return Ok(Value::Null),
        other => other?,
    };
    let home = l.rpc.codex_home.as_deref().and_then(Home::parse);
    if let (Some(home), Some(g)) = (&home, &current)
        && home.key(g["objective"].as_str().ok_or(INVALID)?).is_some()
    {
        l.identity().await?;
        let after = stamp(l, id)?;
        if before.0 != after.0 {
            return Err(STALE);
        }
        if before.1 != after.1 {
            return Ok(Value::Null);
        }
    }
    Ok(
        json!({"goal":current.as_ref().map(view),"attachmentSupported":home.is_some(),"creationModes":true}),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    const KEY: &str = "abc01234-1234-4567-babc-0123456789ab";
    #[test]
    fn native_locations_and_exact_reference_only() {
        for root in ["/synthetic/.codex", r"C:\Test User\.codex"] {
            let h = Home::parse(root).unwrap();
            let id = Uuid::try_parse(KEY).unwrap();
            let file = h.path(id);
            let wrapper = format!("{PREFIX}{file}{SUFFIX}");
            assert_eq!(h.key(&wrapper), Some(id));
            assert!(h.key(&file).is_none());
            for altered in [
                wrapper.replace(KEY, &KEY.to_uppercase()),
                wrapper.replace("4567", "1567"),
                wrapper.replace("babc", "4abc"),
                wrapper.replace(root, "/other"),
                wrapper.replace(NAME, "other.md"),
                wrapper.replace("attachments", "attachments/../attachments"),
                format!("{wrapper}\n"),
            ] {
                assert!(h.key(&altered).is_none());
            }
        }
        for raw in [
            "",
            "/",
            "//host/a",
            "./.codex",
            "/a//b",
            "/a/../b",
            "/a/./b",
            "/a/",
            "/a\0b",
            "/a\nb",
            "/a\u{a0}b",
            r"/a\b",
            r"C:\",
            r"C:relative",
            r"\\host\share\.codex",
            r"C:\home\..",
            r"C:\home\CON",
            r"C:\home\nul.txt",
            r"C:\COM¹",
            r"C:\dir.",
            r"C:\a:b",
            r"C:\*.txt",
        ] {
            assert!(Home::parse(raw).is_none())
        }
        for raw in ["a".repeat(3960), "文".repeat(1350)] {
            assert!(Home::parse(&format!("/{raw}")).is_none())
        }
    }
    #[test]
    fn intent_revision_omits_counters_and_hides_references() {
        assert!(decode(json!({}), "t").is_err());
        assert!(decode(json!({"goal":null}), "t").unwrap().is_none());
        let mut g = json!({"threadId":"t","createdAt":1,"objective":"文😀","status":"active","updatedAt":2,"tokensUsed":10,"private":"omit"});
        let digest = crypto::sha256(br#"["t",1,"\u6587\ud83d\ude00","active",null]"#);
        assert_eq!(revision(&g), digest);
        assert!(!view(&g).to_string().contains("omit"));
        g["tokensUsed"] = json!(20);
        g["updatedAt"] = json!(3);
        assert_eq!(revision(&g), digest);
        g["tokenBudget"] = json!(70);
        assert_ne!(revision(&g), digest);
        assert!(decode(json!({"goal":g}), "other").is_err());
        for len in [10, DIRECT] {
            g["objective"] = json!(format!("{PREFIX}{}{SUFFIX}", "x".repeat(len)));
            let native = decode(json!({"goal":g}), "t").unwrap().unwrap();
            let v = view(&native);
            assert_eq!(v["attachment"], "unavailable");
            assert_eq!(v["objective"], "");
            assert_eq!(v["updatedAt"].is_null(), len == DIRECT);
            assert_eq!(v["revision"].is_null(), len == DIRECT);
        }
    }
}
