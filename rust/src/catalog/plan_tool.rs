//! A profile or project override must not be mistaken for the user's own plan-tool preference.
use super::*;
use icu_properties::{
    CodePointMapData,
    props::{GeneralCategory, GeneralCategoryGroup as G},
};
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Q {
    epoch: String,
}
pub(crate) fn file(l: &Live) -> Option<String> {
    let h = l.rpc.codex_home.as_deref()?;
    let m = CodePointMapData::<GeneralCategory>::new();
    if l.rpc.server_version? < (0, 180, 0)
        || h.chars()
            .any(|c| c != ' ' && (G::Other.contains(m.get(c)) || G::Separator.contains(m.get(c))))
    {
        return None;
    }
    let (d, r) = if let Some(r) = h.strip_prefix('/') {
        ('/', r)
    } else if h.as_bytes().first()?.is_ascii_alphabetic() {
        ('\\', h.get(1..)?.strip_prefix(":\\")?)
    } else {
        return None;
    };
    if (d == '\\' && r.contains('/')) || r.split(d).any(|p| matches!(p, "" | "." | "..")) {
        return None;
    }
    Some(format!("{h}{d}config.toml"))
}
#[derive(Default)]
pub(crate) struct Config {
    pub(crate) user: Option<bool>,
    pub(super) effective: Option<bool>,
    pub(crate) version: Option<String>,
    reason: Option<&'static str>,
}
fn reason(s: &'static str) -> Config {
    Config {
        reason: Some(s),
        ..Default::default()
    }
}
pub(crate) fn valid_version(s: &str) -> bool {
    s.len() == 71
        && s.strip_prefix("sha256:").is_some_and(|hex| {
            hex.bytes()
                .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
        })
}

fn parse(v: Value, path: String) -> Option<Config> {
    let Some(rows) = v["layers"].as_array() else {
        return Some(reason("unsupported"));
    };
    let mut c = Config::default();
    for row in rows {
        let n = &row["name"];
        let k = n["type"].as_str()?;
        let high = match k {
            "user" if !n["profile"].is_null() => return Some(reason("profile")),
            "user" | "packagedDefaults" | "mdm" | "system" | "enterpriseManaged" => false,
            "project"
            | "sessionFlags"
            | "legacyManagedConfigTomlFromFile"
            | "legacyManagedConfigTomlFromMdm" => true,
            _ => return None,
        };
        if !row["disabledReason"].is_null() {
            if k == "user" || row["disabledReason"].as_str()?.is_empty() {
                return None;
            }
            continue;
        }
        let mut x = &row["config"];
        let mut value = None;
        for key in ["tools", "update_plan", "enabled"] {
            let Some(f) = x.as_object()?.get(key) else {
                break;
            };
            x = f;
            if key == "enabled" {
                value = Some(x.as_bool()?)
            }
        }
        if k == "user" {
            let s = row["version"].as_str()?;
            if c.version.is_some() || n["file"] != path || !valid_version(s) {
                return None;
            }
            c.user = value;
            c.version = Some(s.into());
        } else if high == c.version.is_some() {
            return None;
        } else if high && value.is_some() {
            c.reason = Some("overridden")
        }
        c.effective = c.effective.or(value);
    }
    c.version.as_ref()?;
    c.effective.get_or_insert(false);
    Some(c)
}
pub(crate) async fn read_config(
    l: &Live,
    check: impl Future<Output = Api<()>> + Send + 'static,
) -> Api<Config> {
    let Some(path) = file(l) else {
        return Ok(reason("unsupported"));
    };
    let req = HistoryRead::new(
        "config/read",
        json!({"includeLayers":true,"excludeOrigins":true}),
    )?
    .with_check(check);
    let n = l.book()?.removals;
    Ok(match reads::observe(l.history.read(l, req, n)).await {
        (Ok(v), _) => parse(v, path).unwrap_or_else(|| reason("unverified")),
        (Err(NATIVE), Some(reads::Reason::Rpc(e))) => reason(
            if matches!(
                e,
                crate::rpc::Rejection::InvalidMethodOrParams
                    | crate::rpc::Rejection::MethodNotFound
            ) {
                "unsupported"
            } else {
                "unverified"
            },
        ),
        (Err(e), _) => return Err(e),
    })
}
pub(super) async fn show(
    State(a): State<App>,
    u: User,
    Path(t): Path<String>,
    q: Result<Query<Q>, axum::extract::rejection::QueryRejection>,
) -> ReadResponse {
    let e = q.map_err(|_| BAD)?.0.epoch;
    if !(1..=128).contains(&e.chars().count()) {
        return Err(BAD.into());
    }
    let l = live(&a, &u, &t, Some(&e)).await?;
    reads::run(&a, &u, &l, Kind::Native, preference(&a, &u, &l)).await
}

pub(crate) fn revision(app: &App, user: &User, l: &Live, config: &Config) -> Option<String> {
    config.reason.is_none().then(|| {
        app.store.keys.json_digest(&json!([
            "codex-rc:plan-tool:v1",
            user.id,
            user.workspace,
            user.device,
            if user.admin { "admin" } else { "user" },
            l.target.id,
            l.epoch,
            l.operation_scope,
            l.rpc.codex_home,
            config.version,
            config.user,
            config.effective
        ]))
    })
}

pub(super) async fn pending(
    app: &App,
    user: &User,
    l: &Live,
    id: &str,
    action: &str,
) -> Api<Option<String>> {
    Ok(sqlx::query_scalar(
        "SELECT operation_id FROM central_operations
         WHERE target_id=? AND workspace_id=? AND user_id=? AND account_scope=?
         AND thread_id=? AND action=?
         AND (state IN ('submitting','awaiting_confirmation')
              OR (state='unknown' AND reviewed_at IS NULL))
         ORDER BY updated_at DESC,operation_id DESC LIMIT 1",
    )
    .bind(&l.target.id)
    .bind(&user.workspace)
    .bind(&user.id)
    .bind(&l.operation_scope)
    .bind(id)
    .bind(action)
    .fetch_optional(&app.store.db)
    .await?)
}

async fn preference(app: &App, user: &User, l: &std::sync::Arc<Live>) -> Api {
    l.identity().await?;
    let (entry, a, u) = (l.clone(), app.clone(), user.clone());
    let config = read_config(l, async move { entry.recheck(&a, &u).await }).await?;
    l.identity().await?;
    let pending = pending(app, user, l, "", "plan_tool").await?;
    let writable = config.reason.is_none();
    let revision = revision(app, user, l, &config);
    Ok(Json(json!({
        "targetId":l.target.id,"epoch":l.epoch,"enabled":config.user,"effective":config.effective,
        "writable":writable,"reason":config.reason,"revision":revision,"pendingOperationId":pending
    })))
}
