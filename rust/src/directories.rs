//! Two sources of workspace authority: a fresh account-scoped catalog match
//! or an SFTP selection bound to the device, connection epoch and exact path.
use crate::{
    auth::User,
    catalog::{catalog_page, listing},
    connections::{Live, live},
    crypto, reads, sessions,
    ssh::SFTP,
    tokens,
    trust::Os,
    web::{Api, App, BAD, DENIED, Fault, STALE},
};
use axum::{
    Json, Router,
    extract::{Path, Query, State},
    http::StatusCode,
    routing::{get, post},
};
use icu_properties::{
    CodePointMapData,
    props::{GeneralCategory, GeneralCategoryGroup},
};
use russh_sftp::{
    client::{RawSftpSession as Sftp, error::Error},
    protocol::{FileAttributes, StatusCode as SftpCode},
};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{collections::BTreeSet, time::Duration};

pub(crate) fn safe_name(s: &str, win: bool) -> bool {
    if s.trim().is_empty()
        || s.len() > 255
        || matches!(
            crate::catalog::search::fold(s).as_str(),
            "." | ".." | ".git" | ".ssh" | ".codex" | ".codex-rc"
        )
        || s.chars().any(|c| {
            matches!(c, '/' | '\\')
                || GeneralCategoryGroup::Other
                    .contains(CodePointMapData::<GeneralCategory>::new().get(c))
        })
    {
        return false;
    }
    if win {
        let base = s
            .split('.')
            .next()
            .unwrap_or("")
            .trim_end_matches(' ')
            .replace('İ', "I")
            .to_uppercase();
        let numbered = base
            .strip_prefix("COM")
            .or_else(|| base.strip_prefix("LPT"))
            .is_some_and(|n| n.chars().count() == 1 && "123456789¹²³".contains(n));
        if s.ends_with(['.', ' '])
            || s.contains([':', '<', '>', '"', '|', '?', '*'])
            || numbered
            || matches!(
                base.as_str(),
                "CON" | "CONIN$" | "CONOUT$" | "PRN" | "AUX" | "NUL"
            )
        {
            return false;
        }
    }
    true
}
fn drive(s: &str) -> bool {
    let b = s.as_bytes();
    b.len() >= 4 && b[0] == b'/' && b[1].is_ascii_alphabetic() && &b[2..4] == b":/"
}
pub(crate) fn normalize(s: &str, win: bool) -> Api<String> {
    let mut path = s.to_owned();
    if win {
        path = path.replace('\\', "/");
        if !path.starts_with('/') {
            path.insert(0, '/');
        }
        if path.len() == 3 && path.ends_with(':') {
            path.push('/');
        }
    }
    if path == "/" {
        return Ok(path);
    }
    if !path.starts_with('/') || path.len() > 4096 || (win && !drive(&path)) {
        return Err(BAD);
    }
    let rest = if win { &path[4..] } else { &path[1..] };
    if !rest.is_empty()
        && (rest.split('/').count() > 64 || !rest.split('/').all(|part| safe_name(part, win)))
    {
        return Err(BAD);
    }
    Ok(path)
}
fn native(path: &str, win: bool) -> String {
    if win && drive(path) {
        path[1..].replace('/', "\\")
    } else {
        path.to_owned()
    }
}
fn selectable(path: &str, win: bool) -> bool {
    path != "/" && !(win && drive(path) && path.len() == 4)
}

// Saved paths are native account metadata. SFTP's virtual /C:/ spelling
// must never be accepted as a drive-qualified Windows workspace.
fn candidate(cwd: &str, win: bool) -> bool {
    if !win {
        return cwd.starts_with('/');
    }
    let bytes = cwd.as_bytes();
    bytes.len() > 3
        && bytes[0].is_ascii_alphabetic()
        && bytes[1] == b':'
        && matches!(bytes[2], b'/' | b'\\')
        && cwd[3..].split(['/', '\\']).all(|part| {
            !part.is_empty()
                && !part.ends_with(['.', ' '])
                && !part.chars().any(|c| c < ' ' || ":<>\"|?*".contains(c))
        })
}

pub(crate) fn workspace(cwd: &str, win: bool) -> bool {
    candidate(cwd, win)
        && !cwd.contains('\0')
        && (win
            || cwd[1..]
                .split('/')
                .all(|part| !matches!(part, "" | "." | "..")))
}

async fn canonical(sftp: &Sftp, path: &str, win: bool, remote: fn(Error) -> Fault) -> Api<String> {
    let result = sftp.realpath(path).await.map_err(remote)?;
    if result.files.len() != 1 {
        return Err(SFTP);
    }
    normalize(&result.files[0].filename, win)
}

pub(crate) async fn verify(sftp: &Sftp, path: &str, win: bool) -> Api<()> {
    verify_with(sftp, path, win, |_| SFTP).await
}

// Browsing and upload use the same path checks but expose different faults.
pub(crate) async fn verify_with(
    sftp: &Sftp,
    path: &str,
    win: bool,
    remote: fn(Error) -> Fault,
) -> Api<()> {
    let actual = canonical(sftp, path, win, remote).await?;
    if actual != path && !(win && actual.eq_ignore_ascii_case(path)) {
        return Err(STALE);
    }
    let attrs = sftp.lstat(path).await.map_err(remote)?.attrs;
    if !attrs.file_type().is_dir() {
        return Err(DENIED);
    }
    Ok(())
}

// A stat or even a successful OPENDIR does not establish permission to list.
// An empty directory has permission too, as evidenced by READDIR returning EOF.
async fn probe(sftp: &Sftp, path: &str) -> Api<()> {
    let handle = sftp.opendir(path).await.map_err(|_| STALE)?.handle;
    let first = sftp.readdir(handle.clone()).await;
    sftp.close(handle).await.map_err(|_| STALE)?;
    match first {
        Ok(page) if !page.files.is_empty() => Ok(()),
        Err(Error::Status(s)) if s.status_code == SftpCode::Eof => Ok(()),
        _ => Err(STALE),
    }
}

fn selection(app: &App, user: &User, l: &Live, cwd: &str) -> String {
    app.store.keys.digest(
        "directory-selection",
        &json!([
            user.id,
            user.workspace,
            user.device,
            l.target.id,
            l.epoch,
            l.revision(),
            cwd
        ])
        .to_string(),
    )
}

pub async fn selected(
    app: &App,
    user: &User,
    l: &Live,
    cwd: &str,
    token: Option<&str>,
) -> Api<String> {
    if l.thread_scope.restricted() || l.book()?.scan.stale() {
        return Err(STALE);
    }
    let win = l.target.binding.pin.os == Os::Windows;
    if !workspace(cwd, win) || !l.usable() {
        return Err(BAD);
    }
    if let Some(token) = token {
        let path = normalize(cwd, win)?;
        if selection(app, user, l, cwd) != token || native(&path, win) != cwd {
            return Err(STALE);
        }
        let sftp = l.ssh.sftp().await.map_err(|_| STALE)?;
        verify(&sftp, &path, win).await.map_err(|_| STALE)?;
        probe(&sftp, &path).await?;
    } else {
        let mut params = listing(100, None);
        params["cwd"] = json!(cwd);
        params["useStateDbOnly"] = json!(true);
        let response = l.rpc.call("thread/list", params).await?;
        let (rows, _) = catalog_page(&response)?;
        if rows.len() > 100 {
            return Err(crate::rpc::NATIVE);
        }
        if !rows
            .iter()
            .any(|v| l.thread_scope.eligible(v, None) && v["cwd"] == cwd)
        {
            let fresh = |t: &sessions::Thread| {
                t.attached
                    && t.created_here
                    && sessions::root(&t.meta)
                    && matches!(t.meta["status"]["type"].as_str(), Some("idle" | "active"))
                    && t.meta["cwd"] == cwd
            };
            let (id, instance) = l
                .book()?
                .threads
                .iter()
                .find(|(_, t)| fresh(t))
                .map(|(id, t)| (id.clone(), t.instance))
                .ok_or(DENIED)?;
            l.recheck(app, user).await?;
            let row = crate::catalog::read(l, &id).await?;
            if row["cwd"] != cwd
                || !matches!(row["status"]["type"].as_str(), Some("idle" | "active"))
                || !l
                    .book()?
                    .threads
                    .get(&id)
                    .is_some_and(|t| fresh(t) && t.instance == instance)
            {
                return Err(DENIED);
            }
        }
    }
    l.recheck(app, user).await?;
    let info = l.rpc.call("fs/getMetadata", json!({"path":cwd})).await?;
    if info["isDirectory"] != true || info["isFile"] != false || info["isSymlink"] != false {
        return Err(STALE);
    }
    l.recheck(app, user).await?;
    Ok(cwd.to_owned())
}

#[derive(Deserialize)]
struct Cursor {
    cursor: Option<String>,
}
async fn candidates(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
    Query(form): Query<Cursor>,
) -> reads::Read {
    let l = live(&app, &user, &target, None).await?;
    if form
        .cursor
        .as_ref()
        .is_some_and(|s| s.chars().count() > 4200)
    {
        return Err(crate::web::INVALID_BODY.into());
    }
    reads::run(
        &app,
        &user,
        &l,
        reads::Kind::Native,
        candidate_page(&app, &user, &l, form.cursor.as_deref()),
    )
    .await
}

async fn candidate_page(app: &App, user: &User, l: &Live, token: Option<&str>) -> Api {
    l.identity().await?;
    let (walk, cursor) = tokens::Walk::directories(app, user, l, token)?;
    let mut params = listing(100, cursor.clone());
    params["sortKey"] = json!("recency_at");
    l.thread_scope.constrain(&mut params);
    params["useStateDbOnly"] = json!(true);
    let response = l.rpc.call("thread/list", params).await?;
    let (rows, next) = catalog_page(&response)?;
    let win = l.target.binding.pin.os == Os::Windows;
    if rows.len() > 100 || (next.is_some() && next == cursor) {
        return Err(crate::rpc::NATIVE);
    }
    let mut paths = BTreeSet::new();
    for row in rows {
        if l.thread_scope.eligible(row, None)
            && let Some(cwd) = row["cwd"].as_str()
            && candidate(cwd, win)
        {
            paths.insert(cwd.to_owned());
        }
    }
    if token.is_none() {
        let book = l.book()?;
        for (id, t) in &book.threads {
            if t.attached
                && t.created_here
                && !book.scan.stale()
                && matches!(t.meta["status"]["type"].as_str(), Some("idle" | "active"))
                && l.thread_scope.allows(id)
                && sessions::root(&t.meta)
                && let Some(cwd) = t.meta["cwd"].as_str()
                && candidate(cwd, win)
            {
                paths.insert(cwd.to_owned());
            }
        }
    }
    let cursor = walk.successor(next)?;
    Ok(Json(
        json!({"targetId":l.target.id,"epoch":l.epoch,"paths":paths,"nextCursor":cursor}),
    ))
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Browse {
    connection_epoch: String,
    directory: Option<String>,
    cursor: Option<String>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Create {
    connection_epoch: String,
    parent: String,
    name: String,
}

async fn children(sftp: &Sftp, path: &str, win: bool) -> Api<Vec<String>> {
    let drives = win && path == "/";
    let mut names = BTreeSet::new();
    if drives {
        let home = canonical(sftp, ".", win, |_| SFTP).await?;
        if drive(&home) {
            names.insert(home[1..4].to_ascii_uppercase());
        }
    }
    let handle = sftp.opendir(path).await.map_err(|_| SFTP)?.handle;
    let mut count = 0;
    let result = loop {
        let page = match sftp.readdir(handle.clone()).await {
            Ok(rows) => rows,
            Err(Error::Status(s)) if s.status_code == SftpCode::Eof => break Ok(()),
            _ => break Err(STALE),
        };
        count += page.files.len();
        if count > 8192 || page.files.is_empty() {
            break Err(STALE);
        }
        for entry in page.files {
            if !entry.attrs.file_type().is_dir() {
                continue;
            }
            let name = entry.filename.as_str();
            if drives {
                let name = name.trim_end_matches('/');
                if name.len() == 2
                    && name.as_bytes()[0].is_ascii_alphabetic()
                    && name.ends_with(':')
                {
                    names.insert(format!("{}/", name.to_ascii_uppercase()));
                }
            } else if safe_name(name, win) && path.trim_end_matches('/').len() + name.len() < 4096 {
                names.insert(name.to_owned());
            }
        }
    };
    sftp.close(handle).await.map_err(|_| SFTP)?;
    result?;
    let mut names = names.into_iter().collect::<Vec<_>>();
    names.sort_by_cached_key(|v| v.to_lowercase());
    Ok(names)
}

async fn tree(
    app: &App,
    user: &User,
    l: &Live,
    directory: Option<&str>,
    cursor: Option<&str>,
    create: Option<&str>,
) -> Api {
    let win = l.target.binding.pin.os == Os::Windows;
    let purpose = json!("directory-navigate");
    let navigation = tokens::read(app, user, l, &purpose, directory)?;
    l.identity().await?;
    let sftp = l.ssh.sftp().await?;
    let mut path = match navigation {
        Some(p) => normalize(&p, win)?,
        None => canonical(&sftp, ".", win, |_| SFTP).await?,
    };
    if !win || path != "/" {
        verify(&sftp, &path, win).await?;
    }
    let inaccessible = Fault(
        StatusCode::CONFLICT,
        "HTTP_409",
        "目录已创建，但无法进入，请刷新上级目录核对。",
    );
    if let Some(name) = create {
        if !selectable(&path, win) {
            return Err(STALE);
        }
        if !safe_name(name, win) {
            return Err(BAD);
        }
        probe(&sftp, &path).await?;
        verify(&sftp, &path, win).await?;
        path = normalize(&format!("{path}/{name}"), win)?;
        let mut attrs = FileAttributes::empty();
        attrs.permissions = Some(0o700);
        l.recheck(app, user).await?;
        l.require_writable()?;
        sftp.mkdir(path.as_str(), attrs).await.map_err(|error| {
            let reason = match error {
                Error::Status(s) if s.status_code == SftpCode::PermissionDenied => {
                    "当前 SSH 账号无权在此目录下新建目录。"
                }
                _ => "未能确认创建结果，请刷新目录检查是否重名或无写入权限。",
            };
            Fault(StatusCode::CONFLICT, "HTTP_409", reason)
        })?;
        l.recheck(app, user).await?;
        verify(&sftp, &path, win).await.map_err(|_| inaccessible)?;
    }
    let names = children(&sftp, &path, win).await.map_err(|error| {
        if create.is_some() {
            inaccessible
        } else {
            error
        }
    })?;
    let pages = json!([
        "directory-page",
        path,
        crypto::sha256(names.join("\0").as_bytes()),
        80
    ]);
    let offset = tokens::read(app, user, l, &pages, cursor)?
        .map(|s| s.parse::<usize>())
        .transpose()
        .map_err(|_| BAD)?
        .unwrap_or(0);
    if offset > names.len() {
        return Err(STALE);
    }
    let end = (offset + 80).min(names.len());
    let next = tokens::issue(
        app,
        user,
        l,
        &pages,
        (end < names.len()).then(|| end.to_string()),
    )?;
    let node = |p: &str| -> Api<Value> {
        let name = if p == "/" {
            if win { "此电脑".into() } else { "/".into() }
        } else if win && p.len() == 4 && drive(p) {
            native(p, win)
        } else {
            p.rsplit('/').next().ok_or(BAD)?.to_owned()
        };
        Ok(json!({"name":name,"token":tokens::issue(app,user,l,&purpose,Some(p.to_owned()))?}))
    };
    let mut crumbs = vec![node("/")?];
    let mut current = String::new();
    for part in path.split('/').filter(|v| !v.is_empty()) {
        current.push('/');
        current.push_str(part);
        crumbs.push(node(&normalize(&current, win)?)?);
    }
    let mut items = Vec::new();
    for name in &names[offset..end] {
        items.push(node(&format!("{}/{name}", path.trim_end_matches('/')))?);
    }
    let cwd = native(&path, win);
    let token = selectable(&path, win).then(|| selection(app, user, l, &cwd));
    l.check(app, user).await?;
    Ok(Json(
        json!({"targetId":l.target.id,"epoch":l.epoch,"cwd":cwd,"selectionToken":token,"breadcrumbs":crumbs,"items":items,"nextCursor":next}),
    ))
}

fn invalid(value: &str, limit: usize) -> bool {
    value.is_empty() || value.chars().count() > limit
}

async fn browse(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
    Json(form): Json<Browse>,
) -> Api {
    if invalid(&form.connection_epoch, 128)
        || form.directory.as_deref().is_some_and(|v| invalid(v, 4200))
        || form.cursor.as_deref().is_some_and(|v| invalid(v, 128))
    {
        return Err(crate::web::INVALID_BODY);
    }
    let l = live(&app, &user, &target, Some(&form.connection_epoch)).await?;
    if l.thread_scope.restricted() {
        return Err(STALE);
    }
    tokio::time::timeout(
        Duration::from_secs(20),
        tree(
            &app,
            &user,
            &l,
            form.directory.as_deref(),
            form.cursor.as_deref(),
            None,
        ),
    )
    .await
    .map_err(|_| SFTP)?
}
async fn create(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
    Json(form): Json<Create>,
) -> Api<(StatusCode, Json<Value>)> {
    if invalid(&form.connection_epoch, 128)
        || invalid(&form.parent, 4200)
        || invalid(&form.name, 255)
    {
        return Err(crate::web::INVALID_BODY);
    }
    let l = live(&app, &user, &target, Some(&form.connection_epoch)).await?;
    if l.thread_scope.restricted() {
        return Err(STALE);
    }
    let view = tokio::time::timeout(
        Duration::from_secs(20),
        tree(&app, &user, &l, Some(&form.parent), None, Some(&form.name)),
    )
    .await
    .map_err(|_| SFTP)??;
    crate::vault::audit(
        &mut *app.store.db.acquire().await?,
        &user,
        &target,
        "directory.create",
    )
    .await?;
    Ok((StatusCode::CREATED, view))
}
pub fn routes() -> Router<App> {
    Router::new()
        .route(
            "/targets/{target}/directories",
            get(candidates).post(create),
        )
        .route("/targets/{target}/directory-tree", post(browse))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn directory_names_limit_encoded_bytes_and_reject_unicode_other() {
        for bad in [".ßh", ".ſſh", ".gIt"] {
            assert!(!safe_name(bad, false));
        }
        for bad in ["conİn$.txt", "CONın$ .txt"] {
            assert!(!safe_name(bad, true));
        }
        assert!(safe_name("CON .txt", true));
        assert!(safe_name(&"界".repeat(85), false));
        assert!(!safe_name(&"界".repeat(86), false));
        for c in ['\u{feff}', '\u{ad}', '\u{e000}', '\u{e0001}', '\u{0007}'] {
            assert!(!safe_name(&format!("file{c}"), false));
        }
    }
    #[test]
    fn native_workspaces_do_not_accept_sftp_aliases_or_roots() {
        assert!(candidate("/", false));
        for bad in ["/", "relative", "/a/.", "/a/../b", "/a//b", "/a/", "/a\0"] {
            assert!(!workspace(bad, false));
        }
        assert!(workspace("/用户/开发", false));
        for bad in [
            r"C:\",
            "/C:/work",
            r"\\server\dir",
            "D:work",
            "D:/..",
            "E:/dir.",
            "E:/dir /a",
            "E:/x:stream",
        ] {
            assert!(!workspace(bad, true));
        }
        assert!(workspace(r"C:\项目\code", true));
        assert!(workspace("D:/work", true));
    }
    #[test]
    fn windows_only_local_drives_and_safe_single_names() {
        let cwd = r"D:\Work\项目";
        assert_eq!(native(&normalize(cwd, true).unwrap(), true), cwd);
        for path in [
            r"\\server\share",
            r"C:\..\x",
            r"C:\work\.SSH",
            r"C:\aux.txt",
            r"C:\x:stream",
            r"C:\COM1",
            r"/C:/etc/.git",
        ] {
            assert!(normalize(path, true).is_err());
        }
        for path in ["/a/../b", "/a//b", "/.codex/data", "private", "/a/./b"] {
            assert!(normalize(path, false).is_err());
        }
    }
}
