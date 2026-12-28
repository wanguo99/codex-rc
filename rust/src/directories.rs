//! Two sources of workspace authority: a fresh account-scoped catalog match
//! or an SFTP selection bound to the device, connection epoch and exact path.
use crate::{
    auth::User,
    catalog::{catalog_page, listing},
    connections::{Live, live},
    crypto, sessions,
    ssh::SFTP,
    tokens,
    trust::Os,
    web::{Api, App, BAD, DENIED, STALE},
};
use axum::{
    Json, Router,
    extract::{Path, Query, State},
    http::StatusCode,
    routing::{get, post},
};
use russh_sftp::{
    client::{RawSftpSession as Sftp, error::Error},
    protocol::{FileAttributes, StatusCode as SftpCode},
};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{collections::BTreeSet, time::Duration};

fn safe_name(s: &str, win: bool) -> bool {
    if s.trim().is_empty()
        || s.len() > 255
        || matches!(
            s.to_ascii_lowercase().as_str(),
            "." | ".." | ".git" | ".ssh" | ".codex" | ".codex-rc"
        )
        || s.chars().any(|c| {
            c.is_control()
                || matches!(c, '/' | '\\' | '\u{200b}'..='\u{200f}'
                | '\u{202a}'..='\u{202e}' | '\u{2060}'..='\u{206f}' | '\u{feff}')
        })
    {
        return false;
    }
    if win {
        let base = s
            .split('.')
            .next()
            .unwrap_or("")
            .trim_end()
            .to_ascii_uppercase();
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
fn normalize(s: &str, win: bool) -> Api<String> {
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

async fn canonical(sftp: &Sftp, path: &str, win: bool) -> Api<String> {
    let result = sftp.realpath(path).await.map_err(|_| SFTP)?;
    if result.files.len() != 1 {
        return Err(SFTP);
    }
    normalize(&result.files[0].filename, win)
}

async fn verify(sftp: &Sftp, path: &str, win: bool) -> Api<()> {
    let actual = canonical(sftp, path, win).await?;
    if actual != path && !(win && actual.eq_ignore_ascii_case(path)) {
        return Err(STALE);
    }
    let attrs = sftp.lstat(path).await.map_err(|_| SFTP)?.attrs;
    if !attrs.file_type().is_dir() {
        return Err(DENIED);
    }
    Ok(())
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
    if l.thread_scope.restricted() {
        return Err(STALE);
    }
    let win = l.target.binding.pin.os == Os::Windows;
    let path = normalize(cwd, win)?;
    if !selectable(&path, win) || cwd.len() > 4096 {
        return Err(BAD);
    }
    if let Some(token) = token {
        if selection(app, user, l, cwd) != token || native(&path, win) != cwd {
            return Err(STALE);
        }
        verify(&l.ssh.sftp().await?, &path, win).await?;
    } else {
        let mut params = listing(100, None);
        params["cwd"] = json!(cwd);
        params["useStateDbOnly"] = json!(true);
        let response = l.rpc.call("thread/list", params).await?;
        if !catalog_page(&response)?
            .0
            .iter()
            .any(|v| sessions::root(v) && v["cwd"] == cwd && sessions::ident(&v["id"]).is_ok())
        {
            return Err(DENIED);
        }
    }
    l.check(app, user).await?;
    let info = l.rpc.call("fs/getMetadata", json!({"path":cwd})).await?;
    if info["isDirectory"] != true || info["isFile"] != false || info["isSymlink"] != false {
        return Err(STALE);
    }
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
) -> Api {
    let l = live(&app, &user, &target, None).await?;
    l.identity().await?;
    let purpose = json!("common-directories");
    let cursor = tokens::read(&app, &user, &l, &purpose, form.cursor.as_deref())?;
    let mut params = listing(100, cursor);
    l.thread_scope.constrain(&mut params);
    params["useStateDbOnly"] = json!(true);
    let response = l.rpc.call("thread/list", params).await?;
    let (rows, next) = catalog_page(&response)?;
    let win = l.target.binding.pin.os == Os::Windows;
    let mut paths = Vec::new();
    for row in rows {
        if sessions::root(row)
            && l.thread_scope.allows(sessions::thread_id(&row["id"])?)
            && let Some(cwd) = row["cwd"].as_str()
            && normalize(cwd, win).is_ok_and(|p| selectable(&p, win))
            && !paths.contains(&cwd)
        {
            paths.push(cwd);
        }
    }
    l.check(&app, &user).await?;
    let cursor = tokens::issue(&app, &user, &l, &purpose, next)?;
    Ok(Json(
        json!({"targetId":target,"epoch":l.epoch,"paths":paths,"nextCursor":cursor}),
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
        let home = canonical(sftp, ".", win).await?;
        if drive(&home) {
            names.insert(home[1..4].to_ascii_uppercase());
        }
    }
    let handle = sftp.opendir(path).await.map_err(|_| SFTP)?.handle;
    let mut count = 0;
    loop {
        let page = match sftp.readdir(handle.clone()).await {
            Ok(rows) => rows,
            Err(Error::Status(s)) if s.status_code == SftpCode::Eof => break,
            _ => return Err(SFTP),
        };
        count += page.files.len();
        if count > 8192 || page.files.is_empty() {
            return Err(SFTP);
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
            } else if safe_name(name, win) && path.len() + name.len() < 4096 {
                names.insert(name.to_owned());
            }
        }
    }
    sftp.close(handle).await.map_err(|_| SFTP)?;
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
    l.identity().await?;
    let sftp = l.ssh.sftp().await?;
    let mut path = match tokens::read(app, user, l, &purpose, directory)? {
        Some(p) => normalize(&p, win)?,
        None => canonical(&sftp, ".", win).await?,
    };
    if !win || path != "/" {
        verify(&sftp, &path, win).await?;
    }
    if let Some(name) = create {
        if !selectable(&path, win) || !safe_name(name, win) {
            return Err(BAD);
        }
        let handle = sftp.opendir(path.as_str()).await.map_err(|_| SFTP)?.handle;
        sftp.close(handle).await.map_err(|_| SFTP)?;
        l.check(app, user).await?;
        verify(&sftp, &path, win).await?;
        path = normalize(&format!("{path}/{name}"), win)?;
        let mut attrs = FileAttributes::empty();
        attrs.permissions = Some(0o700);
        sftp.mkdir(path.as_str(), attrs).await.map_err(|_| STALE)?;
        verify(&sftp, &path, win).await?;
    }
    let names = children(&sftp, &path, win).await?;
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

async fn browse(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
    Json(form): Json<Browse>,
) -> Api {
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
