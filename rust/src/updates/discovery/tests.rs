use super::*;
use schedule::{Policy, Schedule, Skip};
use serde_json::{Value, json};
use std::{collections::VecDeque, sync::Mutex};
use uuid::Uuid;

type Step = (Endpoint, Option<&'static str>, Result<Reply, Failure>);

struct Fixture(Mutex<VecDeque<Step>>);

impl Fixture {
    fn new(steps: impl IntoIterator<Item = Step>) -> Self {
        Self(Mutex::new(steps.into_iter().collect()))
    }

    fn done(&self) {
        assert!(self.0.lock().unwrap().is_empty());
    }
}

impl Source for Fixture {
    async fn fetch(&self, endpoint: Endpoint, etag: Option<&str>) -> Result<Reply, Failure> {
        let (expected, validator, reply) =
            self.0.lock().unwrap().pop_front().expect("extra request");
        assert_eq!((endpoint, etag), (expected, validator));
        reply
    }
}

fn feed(tags: &[&str]) -> String {
    let mut xml =
        String::from(r#"<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">"#);
    for tag in tags {
        xml.push_str(&format!(
            "<entry><link rel='alternate' href='{TAG_PREFIX}{tag}'/></entry>"
        ));
    }
    xml + "</feed>"
}

fn data(raw: impl Into<Vec<u8>>, etag: &str) -> Result<Reply, Failure> {
    Ok(Reply::Data {
        body: raw.into(),
        etag: Some(etag.to_owned()),
    })
}

fn row(tag: &str) -> Value {
    json!({"tag_name":format!("v{tag}"),"draft":false,"prerelease":false,"assets":[]})
}

fn cases() -> Value {
    serde_json::from_str(include_str!("cases.json")).unwrap()
}

#[test]
fn release_order() {
    let vectors = cases();
    let tags: Vec<String> = serde_json::from_value(vectors["versions"].clone()).unwrap();
    let mut unsorted = tags.clone();
    unsorted.reverse();
    unsorted.sort_by_key(|tag| release_version(tag).unwrap());
    assert_eq!(unsorted, tags);
    for bad in vectors["invalid"].as_array().unwrap() {
        assert_eq!(release_version(bad.as_str().unwrap()), None, "{bad}");
    }
    assert_eq!(
        release_version("1.2.3-rc.000000"),
        release_version("1.2.3-rc")
    );
}

#[tokio::test]
async fn stable_cross_check_even_on_atom_304() {
    let feed = feed(&["2.0.0", "3.0.0-rc.2", "1.0.0"]);
    let mut flagged = row("2.0.0");
    flagged["prerelease"] = json!(true);
    let fallback = json!([flagged, row("1.0.0")]).to_string();
    let source = Fixture::new([
        (Endpoint::Atom, None, data(feed, "atom")),
        (Endpoint::Atom, Some("atom"), Ok(Reply::NotModified)),
        (
            Endpoint::Latest,
            None,
            Ok(Reply::Location(format!("{TAG_PREFIX}1.0.0"))),
        ),
        (Endpoint::Page(1), None, data(fallback, "api")),
        (Endpoint::Atom, Some("atom"), Ok(Reply::NotModified)),
        (
            Endpoint::Latest,
            None,
            Ok(Reply::Location(format!("{TAG_PREFIX}2.0.0"))),
        ),
        (Endpoint::Atom, Some("atom"), Ok(Reply::NotModified)),
    ]);
    let a = discover_with(&source, Channel::Preview, "0.0.3", &Cache::default())
        .await
        .unwrap();
    assert_eq!(a.latest(), Some("3.0.0-rc.2"));
    let b = discover_with(&source, Channel::Stable, "0.0.3", &a.cache)
        .await
        .unwrap();
    assert_eq!(b.latest(), Some("1.0.0"));
    let c = discover_with(&source, Channel::Stable, "0.0.3", &b.cache)
        .await
        .unwrap();
    assert_eq!(c.latest(), Some("2.0.0"));
    assert_eq!(c.candidates.len(), 1);
    assert_eq!(c.candidates[0].assets, None);
    let d = discover_with(&source, Channel::Stable, "2.0.0", &c.cache)
        .await
        .unwrap();
    assert_eq!(d.latest(), None);
    source.done();
}

#[tokio::test]
async fn shared_release_vectors() {
    let vectors = cases();
    let tags: Vec<&str> = vectors["feed"]
        .as_array()
        .unwrap()
        .iter()
        .map(|v| v.as_str().unwrap())
        .collect();
    let current = vectors["current"].as_str().unwrap();
    for (key, channel) in [("Stable", Channel::Stable), ("Preview", Channel::Preview)] {
        for method in ["atom", "api"] {
            let mut steps = Vec::new();
            if method == "atom" {
                steps.push((Endpoint::Atom, None, data(feed(&tags), "atom")));
                if matches!(channel, Channel::Stable) {
                    steps.push((
                        Endpoint::Latest,
                        None,
                        Ok(Reply::Location(format!("{TAG_PREFIX}0.1.0"))),
                    ));
                }
            } else {
                steps.push((Endpoint::Atom, None, Err(Failure::Unavailable)));
                steps.push((
                    Endpoint::Page(1),
                    None,
                    // Python and Rust share versions, but each binary uses its own
                    // attachment namespace. Check the unmodified vector below too.
                    data(
                        vectors["api"]
                            .to_string()
                            .replace("codex-rc-linux-amd64", "codex-rc-rust-linux-amd64"),
                        "api",
                    ),
                ));
            }
            let source = Fixture::new(steps);
            let result = discover_with(&source, channel, current, &Cache::default())
                .await
                .unwrap();
            let versions: Vec<_> = result.candidates.iter().map(|v| &v.version).collect();
            assert_eq!(json!(versions), vectors[format!("{method}{key}")]);
            for candidate in &result.candidates {
                let assets = (method == "api").then_some(candidate.version == "0.0.4");
                assert_eq!(candidate.assets, assets);
            }
            source.done();
        }
    }
}

#[test]
fn require_the_exact_rust_asset_set() {
    let api = cases()["api"].to_string();
    let valid = api.replace("codex-rc-linux-amd64", "codex-rc-rust-linux-amd64");
    assert!(
        api_rows(api.as_bytes())
            .unwrap()
            .0
            .iter()
            .all(|r| r.assets == Some(false))
    );
    let mut rows: Value = serde_json::from_str(&valid).unwrap();
    let release = rows
        .as_array_mut()
        .unwrap()
        .iter_mut()
        .find(|r| r["tag_name"] == "v0.0.4")
        .unwrap();
    let assets = release["assets"].as_array_mut().unwrap();
    assets.push(assets[0].clone());
    assert!(
        api_rows(rows.to_string().as_bytes())
            .unwrap()
            .0
            .iter()
            .all(|r| r.assets == Some(false))
    );
}

#[test]
fn atom_requires_direct_repository_links_and_complete_document() {
    let link = format!("<link rel='alternate' href='{TAG_PREFIX}9.0.0'/>");
    let root = "<feed xmlns='http://www.w3.org/2005/Atom'>";
    let valid = feed(&["1.0.0"]);
    for malformed in [
        "<feed/>".to_owned(),
        format!("<!DOCTYPE feed>{valid}"),
        format!("{valid}\0"),
        format!("{valid}{valid}"),
        format!("{root}<entry>{link}</link></feed>"),
        format!("{root}<entry>{link}"),
        format!("{root}<!--<entry>{link}</entry>--></feed>"),
        format!("{root}<entry><![CDATA[{link}]]></entry></feed>"),
        format!("{root}<entry><content>{link}</content></entry></feed>"),
        format!("{root}<entry xmlns='urn:wrong'>{link}</entry></feed>"),
        valid.replace("github.com/", "github.com.evil.invalid/"),
        valid.replace("/wanguo99/", "/different/"),
        valid.replace("alternate", "self"),
        valid.replace("https:", "http:"),
        valid.replace("1.0.0", "1.0.0?query"),
        valid.replace("<entry>", "<entry><title>&undefined;</title>"),
        valid.replace("<entry>", "<entry><title>&#0;</title>"),
        valid.replace("href=", "href='other' href="),
    ] {
        assert!(atom::parse(malformed.as_bytes()).is_err(), "{malformed}");
    }
    let prefixed = format!(
        "<a:feed xmlns:a='http://www.w3.org/2005/Atom'><a:entry><a:link href = \"{TAG_PREFIX}1.0.0\" rel='alternate'></a:link></a:entry></a:feed>"
    );
    assert_eq!(
        atom::parse(prefixed.as_bytes()).unwrap()[0].version,
        "1.0.0"
    );
    assert!(atom::parse(&[0xff]).is_err());
    let escaped = valid.replace("<entry>", "<entry><title>R&amp;D &#x4e2d;&#25991;</title>");
    assert!(atom::parse(escaped.as_bytes()).is_ok());
}

fn full_page() -> String {
    // Pagination depends on the raw row count, even if no tag is usable.
    serde_json::to_string(&vec![row("invalid"); PER_PAGE]).unwrap()
}

#[tokio::test]
async fn per_page_304_partial_failure_and_shorter_listing() {
    let source = Fixture::new([
        (Endpoint::Atom, None, data(feed(&["2.0.0-rc"]), "atom")),
        (Endpoint::Page(1), None, data(full_page(), "a")),
        (
            Endpoint::Page(2),
            None,
            data(json!([row("1.0.0"), row("3.0.0-rc.2")]).to_string(), "b"),
        ),
        (Endpoint::Atom, None, Err(Failure::Unavailable)),
        (Endpoint::Page(1), Some("a"), Ok(Reply::NotModified)),
        (Endpoint::Page(2), Some("b"), Ok(Reply::NotModified)),
        (Endpoint::Atom, None, data("<feed/>", "bad-feed")),
        (
            Endpoint::Page(1),
            Some("a"),
            data(full_page(), "uncommitted"),
        ),
        (Endpoint::Page(2), Some("b"), Err(Failure::Unavailable)),
        (Endpoint::Atom, None, Err(Failure::Unavailable)),
        (Endpoint::Page(1), Some("a"), data("[]", "new")),
    ]);
    let first = discover_with(&source, Channel::Stable, "0.0.3", &Cache::default())
        .await
        .unwrap();
    assert_eq!(first.latest(), Some("1.0.0"));
    let saved = serde_json::to_string(&first.cache).unwrap();
    let cache = serde_json::from_str(&saved).unwrap();
    let next = discover_with(&source, Channel::Preview, "0.0.3", &cache)
        .await
        .unwrap();
    assert_eq!(next.latest(), Some("3.0.0-rc.2"));
    assert_eq!(
        discover_with(&source, Channel::Stable, "0.0.3", &cache)
            .await
            .unwrap_err(),
        Failure::Unavailable
    );
    assert_eq!(serde_json::to_string(&cache).unwrap(), saved);
    let short = discover_with(&source, Channel::Stable, "0.0.3", &cache)
        .await
        .unwrap();
    assert_eq!(short.latest(), None);
    assert_eq!(short.cache.pages.len(), 1);
    source.done();
}

#[tokio::test]
async fn pagination_cap_and_unsolicited_304() {
    let steps = std::iter::once((Endpoint::Atom, None, Ok(Reply::NotModified)))
        .chain((1..=5).map(|n| (Endpoint::Page(n), None, data(full_page(), "page"))));
    let source = Fixture::new(steps);
    let mut cache = discover_with(&source, Channel::Stable, "0.0.3", &Cache::default())
        .await
        .unwrap()
        .cache;
    assert_eq!(cache.pages.len(), 5);
    source.done();
    for damaged in [false, true] {
        if damaged {
            cache.pages[0].etag = Some("bad\r\nheader: injected".to_owned());
        } else {
            cache.pages.swap(0, 1);
        }
        let source = Fixture::new([
            (Endpoint::Atom, None, Err(Failure::Unavailable)),
            (Endpoint::Page(1), None, Ok(Reply::NotModified)),
        ]);
        assert_eq!(
            discover_with(&source, Channel::Stable, "0.0.3", &cache)
                .await
                .unwrap_err(),
            Failure::Invalid
        );
        source.done();
        cache.pages[0].number = 1;
    }
    assert!(api_rows(b"{}").is_err());
    assert!(api_rows(br#"[{"tag_name":"v2.0.0","draft":false,"prerelease":"false"}]"#).is_err());
    assert!(api_rows(&serde_json::to_vec(&vec![row("2.0.0"); 31]).unwrap()).is_err());
}

#[tokio::test]
async fn bounded_fallback_and_rate_limit() {
    let limit = Failure::RateLimited {
        retry_after: Some(30),
        reset: None,
    };
    let source = Fixture::new([
        (Endpoint::Atom, None, Err(limit)),
        (Endpoint::Atom, None, data(feed(&["1.0.0"]), "tag")),
        (Endpoint::Latest, None, Err(limit)),
        (
            Endpoint::Atom,
            None,
            data(vec![b'x'; https::MAX_BODY + 1], "big"),
        ),
        (Endpoint::Page(1), None, Err(limit)),
    ]);
    for _ in 0..3 {
        assert_eq!(
            discover_with(&source, Channel::Stable, "0.0.3", &Cache::default())
                .await
                .unwrap_err(),
            limit
        );
    }
    source.done();
    // Invalid installed version must fail before consulting any source.
    assert_eq!(
        discover_with(&source, Channel::Stable, "bad", &Cache::default())
            .await
            .unwrap_err(),
        Failure::Invalid
    );
}

const COMMIT: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";

fn portable(period: &str, channel: &str, revision: &str) -> Option<Policy> {
    Policy::portable(
        Some(COMMIT),
        None,
        Some(&json!({
            "portable":true,"managed":false,"period":period,"channel":channel,
            "strategy":"ignore","revision":revision,
        })),
    )
}

fn managed() -> Option<Policy> {
    Policy::managed(
        COMMIT,
        &json!({"managed":true,"admins":["user"],"channel":"stable","strategy":"auto"}),
    )
}

fn success() -> Result<Discovery, Failure> {
    Ok(Discovery {
        candidates: vec![Candidate {
            version: "1.0.0".to_owned(),
            preview: false,
            assets: Some(true),
        }],
        cache: Cache::default(),
    })
}

#[test]
fn no_implicit_check_in_source_disabled_or_managed_mode() {
    for policy in [
        Policy::portable(None, None, None),
        Policy::portable(Some("unverified"), None, None),
        Policy::portable(Some(COMMIT), Some("0"), None),
        Policy::portable(Some(COMMIT), None, Some(&json!({}))),
        Policy::portable(
            Some(COMMIT),
            None,
            Some(&json!({"managed":true,"portable":true})),
        ),
        Policy::portable(
            Some(COMMIT),
            None,
            Some(&json!({"managed":false,"portable":true,"strategy":"auto"})),
        ),
        portable("bogus", "stable", "x"),
        portable("daily", "unknown", "x"),
        Policy::managed(COMMIT, &json!({"managed":true, "admins":[]})),
        Policy::managed(
            COMMIT,
            &json!({"managed":true,"portable":true,"admins":["user"]}),
        ),
    ] {
        assert!(policy.is_none());
        let mut s = Schedule::default();
        s.reload(policy);
        assert_eq!(s.next_check(), None);
        assert_eq!(
            s.begin(100, Some(Uuid::new_v4())).err(),
            Some(Skip::Disabled)
        );
        assert!(s.view().is_none());
    }
}

#[cfg(target_os = "linux")]
#[test]
fn periodic_jitter_off_and_manual_throttle() {
    for (period, seconds) in cases()["periods"].as_object().unwrap() {
        let mut s = Schedule::default();
        s.reload(portable(period, "stable", "rev"));
        let manual = Uuid::new_v4();
        let at = 1000;
        let check = if period == "off" {
            assert_eq!(s.begin(at, None).err(), Some(Skip::Disabled));
            s.begin(at, Some(manual)).unwrap()
        } else {
            s.begin(at, None).unwrap()
        };
        assert_eq!(s.begin(at, None).err(), Some(Skip::Busy));
        assert!(s.finish(check, at, success()));
        let view = s.view().unwrap();
        assert_eq!(view["installable"], false);
        assert_eq!(view["latest"], "1.0.0");
        assert_eq!(view["checkedAt"], at);
        assert_eq!(view["currentCommit"], COMMIT);
        if period == "off" {
            assert_eq!(s.next_check(), None);
            assert_eq!(s.begin(at, Some(manual)).err(), Some(Skip::Duplicate));
            assert_eq!(
                s.begin(at + 14, Some(Uuid::new_v4())).err(),
                Some(Skip::WaitUntil(at + 15))
            );
            assert!(s.begin(at + 15, Some(Uuid::new_v4())).is_ok());
        } else {
            let due = s.next_check().unwrap();
            let start = at + seconds.as_u64().unwrap();
            assert!((start..=start + 600).contains(&due));
            assert_eq!(s.begin(due - 1, None).err(), Some(Skip::WaitUntil(due)));
            assert!(s.begin(due, None).is_ok());
        }
    }
}

#[cfg(target_os = "linux")]
#[test]
fn failure_keeps_last_success_and_defers_further_checks() {
    let mut s = Schedule::default();
    s.reload(Policy::portable(Some(COMMIT), None, None));
    let check = s.begin(100, None).unwrap();
    assert!(s.finish(check, 100, success()));
    let check = s.begin(102, Some(Uuid::new_v4())).unwrap();
    assert!(s.finish(check, 103, Err(Failure::Unavailable)));
    let view = s.view().unwrap();
    assert!(view["error"].is_string());
    assert_eq!(view["checkedAt"], 100);
    assert_eq!(view["latest"], "1.0.0");
    assert_eq!(s.next_check(), Some(403));
    s.reload(portable("weekly", "stable", "new"));
    assert_eq!(s.next_check(), Some(403));
    let check = s.begin(403, None).unwrap();
    let limit = Failure::RateLimited {
        retry_after: Some(5),
        reset: None,
    };
    assert!(s.finish(check, 405, Err(limit)));
    s.reload(portable("daily", "preview", "next"));
    assert_eq!(s.next_check(), Some(4005));
    assert_eq!(
        s.begin(4004, Some(Uuid::new_v4())).err(),
        Some(Skip::WaitUntil(4005))
    );
    let check = s.begin(4005, None).unwrap();
    assert!(s.finish(check, 4006, success()));
    let view = s.view().unwrap();
    assert!(view["error"].is_null());
    assert_eq!(view["checkedAt"], 4006);
    assert_eq!(view["retryAt"], 0);
}

#[cfg(target_os = "linux")]
#[test]
fn changed_policy_recomputes_period_and_discards_late_results() {
    let mut s = Schedule::default();
    s.reload(portable("daily", "stable", "first"));
    let check = s.begin(100, None).unwrap();
    assert!(s.finish(check, 100, success()));
    s.reload(portable("weekly", "stable", "second"));
    assert_eq!(s.next_check(), Some(604900));
    let late = s.begin(101, Some(Uuid::new_v4())).unwrap();
    s.reload(portable("weekly", "stable", "third"));
    assert!(!s.finish(late, 102, Err(Failure::Invalid)));
    assert!(s.view().unwrap()["error"].is_null());
    let old = s.begin(604900, None).unwrap();
    s.reload(portable("weekly", "preview", "fourth"));
    let active = s.begin(604901, None).unwrap();
    assert!(!s.finish(old, 604902, success()));
    assert_eq!(s.begin(604903, None).err(), Some(Skip::Busy));
    let view = s.view().unwrap();
    assert!(view["checkedAt"].is_null() && view["latest"].is_null());
    assert_eq!(view["channel"], "preview");
    s.reload(None);
    assert!(!s.finish(active, 604904, success()));
    assert!(s.view().is_none());
}

#[test]
fn managed_deadlines_and_manual_checks_survive_serialization() {
    for (retry_after, reset, deadline) in [
        (Some(20), Some(250), 120),
        (None, Some(120), 120),
        (None, Some(80), 3700),
        (None, None, 3700),
    ] {
        let mut s = Schedule::default();
        s.reload(managed());
        let job = s.begin(95, Some(Uuid::new_v4())).unwrap();
        let limit = Failure::RateLimited { retry_after, reset };
        assert!(s.finish(job, 100, Err(limit)));
        let mut restored: Schedule =
            serde_json::from_value(serde_json::to_value(s).unwrap()).unwrap();
        assert!(restored.next_check().is_none());
        assert!(restored.view().is_none());
        assert_eq!(restored.begin(deadline, None).err(), Some(Skip::Disabled));
        restored.reload(managed());
        assert_eq!(restored.next_check(), Some(deadline.max(400)));
        assert_eq!(
            restored.begin(deadline - 1, Some(Uuid::new_v4())).err(),
            Some(Skip::WaitUntil(deadline))
        );
        let manual = restored.begin(deadline, Some(Uuid::new_v4())).unwrap();
        assert!(restored.finish(manual, deadline, success()));
        assert_eq!(restored.view().unwrap()["installable"], false);
        assert!(restored.begin(deadline, Some(Uuid::new_v4())).is_ok());
    }
}

#[test]
fn background_task_is_send_and_cancel_before_poll_is_side_effect_free() {
    fn sendable(_: impl Future<Output = Result<Discovery, Failure>> + Send) {}
    let mut s = Schedule::default();
    s.reload(managed());
    let check = s.begin(100, None).unwrap();
    let before = s.view();
    // Drop the production future without polling or opening any connection.
    sendable(check.run());
    s.cancel(check);
    assert_eq!(s.view(), before);
    let late = s.begin(101, None).unwrap();
    s.reload(None);
    s.reload(managed());
    let current = s.begin(102, None).unwrap();
    s.cancel(late);
    assert_eq!(s.begin(103, None).err(), Some(Skip::Busy));
    assert!(s.finish(current, 104, success()));
}

#[test]
fn numeric_ties_and_non_string_tags() {
    let invalid = json!({"tag_name":null,"draft":false,"prerelease":false});
    let mut entries = vec![
        invalid,
        row("1.0.0-rc.002"),
        row("1.0.0-rc.2"),
        row("1.0.0-rc.0"),
        row("1.0.0-rc"),
    ];
    for _ in 0..2 {
        let (items, _) = api_rows(&serde_json::to_vec(&entries).unwrap()).unwrap();
        let candidates = newer(
            ordered(&items, Channel::Preview),
            release_version("0.0.3").unwrap(),
        );
        assert_eq!(candidates.len(), 2);
        assert_eq!(candidates[0].version, "1.0.0-rc.2");
        assert_eq!(candidates[1].version, "1.0.0-rc");
        entries.reverse();
    }
}
