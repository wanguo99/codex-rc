//! Validate the stored representation without submitting a preference change.
//! Older documents may contain inline layout fields or just a pixel margin.
use super::INVALID;
use anyhow::{Result, ensure};
use serde::{Deserialize, Deserializer};
use std::collections::HashSet;

const MENU: &[&str] = &[
    "pin",
    "rename",
    "mute",
    "copyId",
    "search",
    "details",
    "plan",
    "goal",
    "children",
    "copyResume",
    "unarchive",
    "delete",
];
const STATUS: &[&str] = &[
    "model",
    "effort",
    "permission",
    "resetTime",
    "resetCountdown",
    "git",
    "context",
    "quota",
    "connection",
];
const BUTTONS: &[&str] = &["plan", "terminal", "planMode"];

fn choices(values: &[String], allowed: &[&str], all: bool) -> Result<()> {
    ensure!(
        (!all || values.len() == allowed.len())
            && values.len() <= allowed.len()
            && values.iter().all(|v| allowed.contains(&v.as_str()))
            && values.iter().collect::<HashSet<_>>().len() == values.len(),
        INVALID
    );
    Ok(())
}

// A missing optional setting has a legacy default. A JSON null does not.
fn field<'de, D: Deserializer<'de>, T: Deserialize<'de>>(d: D) -> Result<Option<T>, D::Error> {
    T::deserialize(d).map(Some)
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Exception {
    target: String,
    thread_id: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Document {
    revision: i64,
    settings: Settings,
    #[serde(default, deserialize_with = "field")]
    status_fields_version: Option<u8>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Settings {
    theme: String,
    #[serde(default, deserialize_with = "field")]
    chat_width: Option<u8>,
    #[serde(default, deserialize_with = "field")]
    chat_margin: Option<i64>,
    status_fields: Vec<String>,
    #[serde(rename = "renderAllMessages")]
    _render: bool,
    auto_interaction_popup: bool,
    #[serde(rename = "terminalPasteEnter")]
    _paste: bool,
    #[serde(rename = "confirmSystemPaste")]
    _confirm: bool,
    #[serde(default, rename = "pushFollowsPopup")]
    _push: bool,
    #[serde(default, rename = "syncReading")]
    _sync: bool,
    #[serde(default)]
    notifications: Vec<String>,
    #[serde(default)]
    popup_exceptions: Vec<Exception>,
    #[serde(default, deserialize_with = "field")]
    muted_sessions: Option<Vec<Exception>>,
    #[serde(default, deserialize_with = "field")]
    session_menu_actions: Option<Vec<String>>,
    #[serde(default, deserialize_with = "field")]
    session_menu_order: Option<Vec<String>>,
    #[serde(default, deserialize_with = "field")]
    plan_stage_order: Option<String>,
    #[serde(default, deserialize_with = "field")]
    chat_swipe_left: Option<String>,
    #[serde(default, deserialize_with = "field")]
    chat_buttons: Option<Vec<String>>,
}

pub(super) struct SideRows {
    pub shortcuts: Option<String>,
    pub order: Option<String>,
    pub stage: Option<String>,
    pub swipe: Option<String>,
    pub buttons: Option<String>,
}

pub(super) fn appearance(raw: &str, rows: SideRows) -> Result<Vec<(String, String)>> {
    let doc: Document = serde_json::from_str(raw)?;
    let s = doc.settings;
    ensure!(
        doc.revision >= 0 && matches!(doc.status_fields_version, None | Some(1 | 2)),
        INVALID
    );
    ensure!(
        matches!(s.theme.as_str(), "system" | "light" | "dark"),
        INVALID
    );
    ensure!(
        s.chat_width
            .map_or(s.chat_margin.is_some(), |w| (50..=100).contains(&w)),
        INVALID
    );
    choices(&s.status_fields, STATUS, false)?;
    ensure!(
        s.notifications.len() <= 4
            && s.notifications.iter().all(|v| {
                matches!(v.as_str(), "approval" | "question" | "complete" | "failure")
            }),
        INVALID
    );
    // Side rows override older inline values, as in read_appearance and appearance_for.
    for (stored, inline, allowed, all) in [
        (rows.shortcuts, s.session_menu_actions, MENU, false),
        (rows.order, s.session_menu_order, MENU, true),
        (rows.buttons, s.chat_buttons, BUTTONS, false),
    ] {
        let values: Option<Vec<String>> = stored
            .as_deref()
            .map(serde_json::from_str)
            .transpose()?
            .or(inline);
        if let Some(values) = values {
            choices(&values, allowed, all)?;
        }
    }
    ensure!(
        matches!(
            rows.stage.or(s.plan_stage_order).as_deref(),
            None | Some("reverse" | "forward" | "unfinished")
        ),
        INVALID
    );
    ensure!(
        matches!(
            rows.swipe.or(s.chat_swipe_left).as_deref(),
            None | Some("plan" | "menu")
        ),
        INVALID
    );
    for item in s
        .popup_exceptions
        .iter()
        .chain(s.muted_sessions.iter().flatten())
    {
        ensure!(
            [&item.target, &item.thread_id]
                .iter()
                .all(|v| (1..=512).contains(&v.chars().count()) && !v.contains('\0')),
            INVALID
        );
    }
    let mutes = s.muted_sessions.unwrap_or_else(|| {
        if s.auto_interaction_popup {
            s.popup_exceptions
        } else {
            vec![]
        }
    });
    Ok(mutes.into_iter().map(|m| (m.target, m.thread_id)).collect())
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Mark {
    turn: String,
    item: String,
    offset: f64,
    pages: u64,
    #[serde(rename = "width")]
    _width: u64,
    block: i64,
    fraction: f64,
}

pub(super) fn mark(raw: &str) -> Result<()> {
    let mark: Mark = serde_json::from_str(raw)?;
    ensure!(
        mark.turn.chars().count() <= 512
            && mark.item.chars().count() <= 512
            && mark.offset.is_finite()
            && mark.pages > 0
            && mark.block >= -1
            && (0.0..=1.0).contains(&mark.fraction),
        INVALID
    );
    Ok(())
}
