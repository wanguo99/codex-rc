//! Stream into a private file, then publish via standard no-replace SFTP rename.
use crate::{
    auth::User,
    catalog,
    connections::{Live, live},
    crypto, directories,
    sessions::Thread,
    trust::Os,
    web::{Api, App, Fault, INTERNAL, INVALID_BODY, STALE, TOO_LARGE, header_value},
};
use axum::{
    Extension, Json, Router,
    body::Body,
    extract::{Path, Query, State},
    http::{HeaderMap, StatusCode},
    routing::post,
};
use futures_util::StreamExt;
use russh_sftp::{
    client::{RawSftpSession as Sftp, error::Error},
    protocol::{FileAttributes, OpenFlags, SftpHandle, StatusCode as Code},
};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{
    collections::HashSet,
    sync::{Arc, Mutex},
    time::Duration,
};
use tokio::time::{Instant, timeout, timeout_at};
use tokio_util::sync::CancellationToken;
use uuid::Uuid;

const INVALID_NAME: Fault = Fault(
    StatusCode::UNPROCESSABLE_ENTITY,
    "HTTP_422",
    "文件名无效，不能包含路径、隐藏名称或系统保留名称。",
);
const VERSION_REQUIRED: Fault = Fault(
    StatusCode::UNPROCESSABLE_ENTITY,
    "PROJECT_DIRECTORY_VERSION_REQUIRED",
    "缺少有效的工程目录版本，请更新或刷新页面后重新选择文件。",
);
const DIRECTORY: Fault = Fault(
    StatusCode::CONFLICT,
    "PROJECT_DIRECTORY_CHANGED",
    "工程目录已变化或不可用，请核对目录后重新选择文件。",
);
const EXISTS: Fault = Fault(
    StatusCode::CONFLICT,
    "HTTP_409",
    "工程目录中已存在同名文件。",
);
const UNSUPPORTED: Fault = Fault(
    StatusCode::CONFLICT,
    "HTTP_409",
    "目标 SSH 服务不支持 SFTP 工程上传。",
);
const UNCONFIRMED: Fault = Fault(
    StatusCode::SERVICE_UNAVAILABLE,
    "HTTP_503",
    "工程文件上传未确认，请核对目标目录后重试。",
);
const INCOMPLETE: Fault = Fault(StatusCode::BAD_REQUEST, "HTTP_400", "上传不完整。");
const BUSY: Fault = Fault(
    StatusCode::TOO_MANY_REQUESTS,
    "HTTP_429",
    "工程文件上传繁忙，请稍后重试。",
);

fn filename(header: &str) -> Api<String> {
    if !(1..=3096).contains(&header.len()) || !header.is_ascii() {
        return Err(INVALID_NAME);
    }
    let mut bytes = Vec::new();
    let mut iter = header.bytes();
    while let Some(c) = iter.next() {
        let mut digit = || {
            iter.next()
                .and_then(|d| (d as char).to_digit(16))
                .ok_or(INVALID_NAME)
        };
        bytes.push(if c == b'%' {
            (digit()? * 16 + digit()?) as u8
        } else {
            c
        });
    }
    let name = String::from_utf8(bytes).map_err(|_| INVALID_NAME)?;
    if name.starts_with('.') || name.trim() != name || !directories::safe_name(&name, true) {
        return Err(INVALID_NAME);
    }
    Ok(name)
}
fn project_path(cwd: &str, win: bool) -> Api<String> {
    if !directories::workspace(cwd, win) {
        return Err(DIRECTORY);
    }
    directories::normalize(cwd, win).map_err(|_| DIRECTORY)
}

fn directory_tag(headers: &HeaderMap) -> Api<[u8; 32]> {
    let text = header_value(headers, "x-rc-project-directory-version").ok_or(VERSION_REQUIRED)?;
    if text.len() != 64
        || !text
            .bytes()
            .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
    {
        return Err(VERSION_REQUIRED);
    }
    let mut tag = [0; 32];
    for (byte, pair) in tag.iter_mut().zip(text.as_bytes().as_chunks::<2>().0) {
        *byte = u8::from_str_radix(std::str::from_utf8(pair).map_err(|_| VERSION_REQUIRED)?, 16)
            .map_err(|_| VERSION_REQUIRED)?;
    }
    Ok(tag)
}

// Both H086 and H101 read the current attachment under the same book lock.
// Ordinary status and turn changes do not invalidate a multi-file selection.
fn directory_context(user: &User, live: &Live, t: &Thread) -> Option<Value> {
    let id = t.meta["id"].as_str()?;
    let cwd = t.meta["cwd"].as_str()?;
    let binding = &live.target.binding;
    if !t.attached_as(id)
        || !matches!(t.meta["status"]["type"].as_str(), Some("idle" | "active"))
        || project_path(cwd, binding.pin.os == Os::Windows).is_err()
    {
        return None;
    }
    Some(json!([
        "codex-rc:project-directory:v1",
        user.update_actor(),
        user.admin,
        live.target.id,
        live.revision(),
        binding.id,
        binding.addr,
        binding.login,
        binding.socket,
        binding.pin,
        live.epoch,
        live.operation_scope,
        id,
        t.instance,
        t.directory_revision,
        cwd,
    ]))
}

pub(crate) fn directory_version(app: &App, user: &User, live: &Live, t: &Thread) -> Option<String> {
    directory_context(user, live, t).map(|context| app.store.keys.json_digest(&context))
}

fn check_selection(app: &App, user: &User, live: &Live, t: &Thread, tag: &[u8; 32]) -> Api<()> {
    let context = directory_context(user, live, t).ok_or(DIRECTORY)?;
    if !app.store.keys.verify_json_digest(&context, tag) {
        return Err(DIRECTORY);
    }
    Ok(())
}

fn remote(error: Error) -> Fault {
    if let Error::Status(status) = error {
        match status.status_code {
            Code::PermissionDenied => {
                return Fault(
                    StatusCode::FORBIDDEN,
                    "HTTP_403",
                    "SSH 用户无权写入此工程目录。",
                );
            }
            Code::OpUnsupported => return UNSUPPORTED,
            Code::NoSuchFile => return DIRECTORY,
            _ => (),
        }
    }
    UNCONFIRMED
}
async fn vacant(sftp: &Sftp, path: &str) -> Api<()> {
    match sftp.lstat(path).await {
        Err(Error::Status(s)) if s.status_code == Code::NoSuchFile => Ok(()),
        Ok(_) => Err(EXISTS),
        Err(e) => Err(remote(e)),
    }
}

type Uploads = Arc<Mutex<HashSet<String>>>;
struct Lease(Uploads, String);
impl Lease {
    fn acquire(uploads: Uploads, target: String) -> Api<Self> {
        let mut active = uploads.lock().map_err(|_| INTERNAL)?;
        if active.len() >= 4 || !active.insert(target.clone()) {
            return Err(BUSY);
        }
        drop(active);
        Ok(Self(uploads, target))
    }
}
impl Drop for Lease {
    fn drop(&mut self) {
        if let Ok(mut active) = self.0.lock() {
            active.remove(&self.1);
        }
    }
}

// Only a target already admitted for this upload can lose its grant.
// Keep initial lookups, changed epochs and SFTP failures distinct.
fn reauthorization_error(fault: Fault) -> Fault {
    match fault {
        crate::web::MISSING => crate::auth::SESSION_CHANGED,
        _ => fault,
    }
}

struct Project {
    app: App,
    user: User,
    live: Arc<Live>,
    thread: String,
    selection: [u8; 32],
    cwd: String,
    path: String,
    windows: bool,
}
impl Project {
    fn capture(
        app: App,
        user: User,
        live: Arc<Live>,
        thread: String,
        selection: [u8; 32],
    ) -> Api<Self> {
        live.thread_scope.require(&thread)?;
        let cwd = {
            let b = live.book()?;
            let t = b.attached_root(&thread).ok_or(DIRECTORY)?;
            check_selection(&app, &user, &live, t, &selection)?;
            t.meta["cwd"].as_str().ok_or(DIRECTORY)?.to_owned()
        };
        let windows = live.target.binding.pin.os == Os::Windows;
        let path = project_path(&cwd, windows)?;
        Ok(Self {
            app,
            user,
            live,
            thread,
            selection,
            cwd,
            path,
            windows,
        })
    }
    async fn authorize(&self) -> Api<()> {
        self.live
            .recheck(&self.app, &self.user)
            .await
            .map_err(reauthorization_error)?;
        let b = self.live.book()?;
        let t = b.attached_root(&self.thread).ok_or(STALE)?;
        check_selection(&self.app, &self.user, &self.live, t, &self.selection)
    }
    async fn verify(&self) -> Api<()> {
        let row = catalog::review(&self.live, &self.thread).await?;
        self.live
            .recheck(&self.app, &self.user)
            .await
            .map_err(reauthorization_error)?;
        let mut b = self.live.book()?;
        let t = b.threads.get_mut(&self.thread).ok_or(STALE)?;
        check_selection(&self.app, &self.user, &self.live, t, &self.selection)?;
        if row["cwd"] != self.cwd
            || !matches!(row["status"]["type"].as_str(), Some("idle" | "active"))
        {
            // A native read can see a move before the catalog refresh. Retire
            // only this selection's generation, without replacing the snapshot.
            t.directory_revision += 1;
            return Err(DIRECTORY);
        }
        Ok(())
    }
    async fn directory(&self, sftp: &Sftp) -> Api<()> {
        directories::verify_with(sftp, &self.path, self.windows, remote)
            .await
            .map_err(|fault| match fault {
                crate::web::BAD | crate::web::DENIED | STALE | crate::ssh::SFTP => DIRECTORY,
                _ => fault,
            })
    }
    async fn stream(&self, sftp: &Sftp, handle: &SftpHandle, body: Body, size: usize) -> Api<()> {
        self.directory(sftp).await?;
        self.authorize().await?;
        let mut next_check = Instant::now() + Duration::from_secs(2);
        let mut stream = body.into_data_stream();
        let mut remaining = size;
        let mut received = 0;
        while let Some(part) = next_part(&mut stream, &mut remaining).await? {
            for block in part.chunks(32 * 1024) {
                if Instant::now() >= next_check {
                    self.authorize().await?;
                    self.directory(sftp).await?;
                    self.authorize().await?;
                    next_check = Instant::now() + Duration::from_secs(2);
                }
                self.live.require_writable()?;
                sftp.write(handle.clone(), received as u64, block.to_vec())
                    .await
                    .map_err(remote)?;
                // SFTP v3 acknowledges WRITE with STATUS, not a byte count. A
                // later write at an explicit offset could conceal an earlier short
                // write by creating a hole. The final block is checked on publish.
                let end = received + block.len();
                if end < size
                    && sftp.fstat(handle.clone()).await.map_err(remote)?.attrs.size
                        != Some(end as u64)
                {
                    return Err(UNCONFIRMED);
                }
                received = end;
            }
        }
        Ok(())
    }
    async fn publish(
        &self,
        sftp: &Sftp,
        tmp: &str,
        dest: &str,
        size: usize,
        cancelled: &CancellationToken,
    ) -> Api<()> {
        self.verify().await?;
        self.directory(sftp).await?;
        let attrs = sftp.lstat(tmp).await.map_err(remote)?.attrs;
        if !attrs.file_type().is_file() || attrs.size != Some(size as u64) {
            return Err(UNCONFIRMED);
        }
        vacant(sftp, dest).await?;
        self.authorize().await?;
        if cancelled.is_cancelled() {
            return Err(INCOMPLETE);
        }
        // Standard SFTP rename refuses existing destinations. Never use posix-rename.
        self.live.require_writable()?;
        if let Err(error) = sftp.rename(tmp, dest).await {
            if matches!(&error,Error::Status(s) if s.status_code==Code::Failure) {
                vacant(sftp, dest).await?;
            }
            return Err(remote(error));
        }
        Ok(())
    }
    async fn transfer(
        &self,
        body: Body,
        name: &str,
        size: usize,
        cancelled: CancellationToken,
    ) -> Api<()> {
        let deadline = Instant::now() + Duration::from_secs(30 * 60);
        let dest = format!("{}/{name}", self.path);
        let tmp = format!(
            "{}/.codex-rc-upload-{}.part",
            self.path,
            Uuid::new_v4().simple()
        );
        let sftp = timeout(Duration::from_secs(15), async {
            self.verify().await?;
            let sftp = self.live.ssh.sftp().await.map_err(|_| UNSUPPORTED)?;
            self.directory(&sftp).await?;
            vacant(&sftp, &dest).await?;
            vacant(&sftp, &tmp).await?;
            self.authorize().await?;
            Ok::<_, Fault>(sftp)
        })
        .await
        .map_err(|_| UNCONFIRMED)??;
        if cancelled.is_cancelled() {
            return Err(INCOMPLETE);
        }
        // Only an acknowledged exclusive OPEN permits cleanup, even on cancellation.
        let mut attrs = FileAttributes::empty();
        attrs.permissions = Some(0o600);
        let flags = OpenFlags::WRITE | OpenFlags::CREATE | OpenFlags::EXCLUDE;
        self.live.require_writable()?;
        let handle = timeout(
            Duration::from_secs(10),
            sftp.open(tmp.as_str(), flags, attrs),
        )
        .await
        .map_err(|_| UNCONFIRMED)?
        .map_err(remote)?
        .handle;
        let mut open = Some(handle);
        let result = tokio::select! {
        biased;
        _ = cancelled.cancelled() => Err(INCOMPLETE),
        _ = self.live.closed.cancelled() => Err(STALE),
        _ = self.app.draining.cancelled() => Err(UNCONFIRMED),
        result = timeout_at(deadline, async {
        self.stream(&sftp, open.as_ref().ok_or(INTERNAL)?, body, size).await?;
        sftp.close(open.take().ok_or(INTERNAL)?).await.map_err(remote)?;
        self.publish(&sftp, &tmp, &dest, size, &cancelled).await
        }) => result.unwrap_or(Err(UNCONFIRMED)),
        };
        if result.is_err() {
            let _ = timeout(Duration::from_secs(3), async {
                if let Some(handle) = open {
                    let _ = sftp.close(handle).await;
                }
                if self.directory(&sftp).await.is_ok()
                    && sftp
                        .lstat(tmp.as_str())
                        .await
                        .is_ok_and(|v| v.attrs.file_type().is_file())
                {
                    let _ = sftp.remove(tmp.as_str()).await;
                }
            })
            .await;
        }
        result
    }
}
async fn next_part(
    stream: &mut axum::body::BodyDataStream,
    remaining: &mut usize,
) -> Api<Option<axum::body::Bytes>> {
    match stream.next().await {
        Some(Ok(bytes)) => {
            *remaining = remaining.checked_sub(bytes.len()).ok_or(TOO_LARGE)?;
            Ok(Some(bytes))
        }
        None if *remaining == 0 => Ok(None),
        _ => Err(INCOMPLETE),
    }
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Epoch {
    connection_epoch: String,
}
async fn upload(
    State(app): State<App>,
    user: User,
    Extension(uploads): Extension<Uploads>,
    Path((target, thread)): Path<(String, String)>,
    query: Result<Query<Epoch>, axum::extract::rejection::QueryRejection>,
    headers: HeaderMap,
    body: Body,
) -> Api<(StatusCode, Json<Value>)> {
    let selection = directory_tag(&headers)?;
    let Query(epoch) = query.map_err(|_| INVALID_BODY)?;
    let size = header_value(&headers, "content-length")
        .and_then(|s| s.parse::<usize>().ok())
        .filter(|n| *n > 0)
        .ok_or(INVALID_BODY)?;
    if size > app.cfg.message_limits.project_file_bytes {
        return Err(TOO_LARGE);
    }
    if !(1..=128).contains(&epoch.connection_epoch.chars().count())
        || !(1..=128).contains(&thread.chars().count())
    {
        return Err(INVALID_BODY);
    }
    if !header_value(&headers, "content-type")
        .is_some_and(|t| t.eq_ignore_ascii_case("application/octet-stream"))
    {
        return Err(Fault(
            StatusCode::BAD_REQUEST,
            "HTTP_400",
            "工程文件上传需要二进制请求。",
        ));
    }
    let name = filename(header_value(&headers, "x-rc-file-name").ok_or(INVALID_BODY)?)?;
    let entry = live(&app, &user, &target, Some(&epoch.connection_epoch)).await?;
    let lease = Lease::acquire(uploads, target)?;
    let project = Project::capture(app.clone(), user, entry, thread, selection)?;
    let cancelled = CancellationToken::new();
    let _cancel = cancelled.clone().drop_guard();
    app.tasks
        .requests
        .spawn(async move {
            let _lease = lease;
            project.transfer(body, &name, size, cancelled).await?;
            Ok::<_, Fault>((
                StatusCode::CREATED,
                Json(json!({"name":name,"size":size,"projectDirectoryVersion":crypto::hex(&selection)})),
            ))
        })
        .await
        .map_err(|_| UNCONFIRMED)?
}
pub(super) fn routes() -> Router<App> {
    Router::new()
        .route("/targets/{target}/threads/{id}/project-files", post(upload))
        .layer(Extension(Uploads::default()))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_a_lost_target_grant_changes_the_recheck_error() {
        assert_eq!(
            reauthorization_error(crate::web::MISSING),
            crate::auth::SESSION_CHANGED
        );
        for fault in [
            STALE,
            crate::connections::OFFLINE,
            DIRECTORY,
            UNCONFIRMED,
            INTERNAL,
        ] {
            assert_eq!(reauthorization_error(fault), fault);
        }
    }

    #[test]
    fn directory_version_is_one_lowercase_tag_bound_to_the_snapshot() {
        const HEADER: &str = "x-rc-project-directory-version";
        let mut headers = HeaderMap::new();
        assert_eq!(directory_tag(&headers), Err(VERSION_REQUIRED));
        for bad in [
            "A".repeat(64),
            "f".repeat(63),
            "0".repeat(65),
            "g".repeat(64),
        ] {
            headers.insert(HEADER, bad.parse().unwrap());
            assert_eq!(directory_tag(&headers), Err(VERSION_REQUIRED));
        }
        let keys = crypto::Secrets::new(&[1; 32], &[2; 32]).unwrap();
        let context = json!(["codex-rc:project-directory:v1", 1, r"C:\dev\项目"]);
        let text = keys.json_digest(&context);
        headers.insert(HEADER, text.parse().unwrap());
        let tag = directory_tag(&headers).unwrap();
        assert_eq!(crypto::hex(&tag), text);
        assert!(keys.verify_json_digest(&context, &tag));
        let mut moved = context;
        moved[1] = json!(2);
        assert!(!keys.verify_json_digest(&moved, &tag));
        headers.append(HEADER, text.parse().unwrap());
        assert_eq!(directory_tag(&headers), Err(VERSION_REQUIRED));
    }

    #[tokio::test]
    async fn byte_count_includes_every_frame_before_publish() {
        for (size, expected) in [(3, Err(TOO_LARGE)), (4, Ok(())), (5, Err(INCOMPLETE))] {
            let body = Body::from_stream(futures_util::stream::iter([
                Ok::<_, std::io::Error>("ab"),
                Ok("cd"),
            ]));
            let mut bytes = vec![];
            let mut stream = body.into_data_stream();
            let mut remaining = size;
            let result = async {
                while let Some(chunk) = next_part(&mut stream, &mut remaining).await? {
                    bytes.extend_from_slice(&chunk);
                }
                Ok(())
            }
            .await;
            assert_eq!(result, expected);
            assert_eq!(
                bytes,
                if size == 3 {
                    b"ab".as_slice()
                } else {
                    b"abcd".as_slice()
                }
            );
        }
    }
    #[test]
    fn strict_names_and_portable_paths() {
        assert_eq!(filename("%E4%B8%AD+%25.txt").unwrap(), "中+%.txt");
        assert!(filename(&"a".repeat(255)).is_ok());
        assert!(filename(&"a".repeat(256)).is_err());
        for bad in [
            "",
            "%",
            "x%1G",
            "%FF",
            "x%2fy",
            "x%5Cy",
            "a%00",
            "x%EE%80%80",
            "x%E2%80%AE",
            ".ssh",
            "con.txt",
            "LPT%C2%B9.zip",
            "x.",
            "%20x",
            "x:stream",
        ] {
            assert!(filename(bad).is_err(), "{bad}");
        }
        assert_eq!(project_path(r"C:\dev\项目", true).unwrap(), "/C:/dev/项目");
        for bad in [
            r"\\host\dir",
            "C:/",
            "/C:/dev",
            "C:/a/../b",
            "C:/.git",
            "C:/a:b",
        ] {
            assert!(project_path(bad, true).is_err());
        }
        for bad in [
            "/",
            "/x//y",
            "relative",
            "/.codex-rc",
            "/x/..",
            "/work/.sSh",
        ] {
            assert!(project_path(bad, false).is_err());
        }
    }
    #[test]
    fn leases_are_per_target_and_bounded() {
        let uploads = Uploads::default();
        let acquire = |id: &str| Lease::acquire(uploads.clone(), id.to_string());
        let first = acquire("a").unwrap();
        assert!(matches!(acquire("a"), Err(BUSY)));
        let _others = ["b", "c", "d"].map(|id| acquire(id).unwrap());
        assert!(matches!(acquire("e"), Err(BUSY)));
        drop(first);
        assert!(acquire("a").is_ok());
    }
}
