//! A native home proves a path is addressable. Opening a goal file also needs a scoped receipt.
use super::*;
use crate::{crypto, web::Fault};
use icu_properties::{
    CodePointMapData,
    props::{GeneralCategory, GeneralCategoryGroup as G},
};
use uuid::Uuid;
pub(crate) mod files;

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

pub(crate) async fn get(l: &Live, id: &str, guard: Guard) -> Api<Option<Value>> {
    let before = stamp(l, id)?;
    let r = l
        .rpc
        .guarded("thread/goal/get", json!({"threadId":id}), Some(guard))
        .await?;
    let after = stamp(l, id)?;
    if before.0 != after.0 {
        return Err(STALE);
    }
    if before.1 != after.1 {
        return Err(CHANGED);
    }
    let current = decode(r, id)?;
    if current.is_none() {
        let mut book = l.book()?;
        let t = book
            .threads
            .get_mut(id)
            .filter(|t| (t.instance, t.goal_seq) == before && t.attached)
            .ok_or(CHANGED)?;
        if t.reconcile_proposal(None) {
            book.changed();
            drop(book);
            l.wake();
        }
    }
    Ok(current)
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

pub(crate) async fn verify(
    l: &Live,
    id: &str,
    expected: Option<&Value>,
    guard: Guard,
) -> Api<Option<Value>> {
    let current = get(l, id, guard).await?;
    match (expected, current.as_ref()) {
        (None, None) => (),
        (Some(a), Some(b))
            if a["updatedAt"] == b["updatedAt"]
                && a["objective"] == b["objective"]
                && revision(a) == revision(b) => {}
        _ => return Err(CHANGED),
    }
    Ok(current)
}

async fn read_detail(
    app: &App,
    user: &User,
    l: &std::sync::Arc<Live>,
    id: &str,
) -> Api<(Value, Value, u64)> {
    let before = stamp(l, id)?;
    let guard = || {
        let (app, actor, entry) = (app.clone(), user.clone(), l.clone());
        let (target, key) = (l.clone(), id.to_owned());
        let identity = l.clone();
        Guard::checked(
            async move { entry.recheck(&app, &actor).await },
            move || {
                if stamp(&target, &key)? != before {
                    return Err(CHANGED);
                }
                Ok(())
            },
        )
        .with_preflight(async move { identity.identity().await })
    };
    let current = get(l, id, guard()).await?;
    let home = l.rpc.codex_home.as_deref().and_then(Home::parse);
    let mut displayed = current.as_ref().map(view);
    if let (Some(home), Some(g)) = (&home, &current)
        && let Some(reference) = g["objective"].as_str().filter(|s| home.key(s).is_some())
    {
        let read = files::Files::new(app, l, id, &guard)?.read(reference).await;
        if stamp(l, id)? != before {
            return Err(CHANGED);
        }
        match read {
            Ok(text) => {
                l.recheck(app, user).await?;
                let verified = verify(l, id, Some(g), guard()).await?.ok_or(CHANGED)?;
                l.identity().await?;
                if stamp(l, id)? != before {
                    return Err(CHANGED);
                }
                let mut v = view(&verified);
                v["objective"] = json!(text);
                v["attachment"] = json!("file");
                displayed = Some(v);
            }
            Err(INVALID) => (),
            Err(e) => return Err(e),
        }
    }
    let mut book = l.book()?;
    let t = book
        .threads
        .get_mut(id)
        .filter(|t| (t.instance, t.goal_seq) == before && t.attached)
        .ok_or(CHANGED)?;
    let identity = current.as_ref().and_then(|g| t.goal_identity(g));
    let changed = t.reconcile_proposal(identity.as_deref());
    let adopted = t.adopted_proposal();
    if changed {
        book.changed();
        drop(book);
        l.wake();
    }
    Ok((
        json!({"goal":displayed,"attachmentSupported":home.is_some(),"creationModes":true}),
        adopted,
        before.1,
    ))
}

pub(super) async fn present_goal(
    app: &App,
    user: &User,
    l: &std::sync::Arc<Live>,
    id: &str,
) -> Api<Option<(Value, Value, u64)>> {
    match reads::observe(read_detail(app, user, l, id)).await {
        (Err(CHANGED), _) | (Err(NATIVE), Some(reads::Reason::Rpc(_))) => Ok(None),
        (other, _) => other.map(Some),
    }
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
