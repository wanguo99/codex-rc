use super::*;
use ring::{
    rand::SystemRandom,
    signature::{Ed25519KeyPair, KeyPair},
};
use serde_json::{Value, json};
use std::{collections::VecDeque, fs, io::Cursor, os::unix::fs::PermissionsExt, path::PathBuf};

const VERSION: &str = "1.2.3";
const PREFIX: &str = "https://github.com/wanguo99/codex-rc/releases";
const API: &str = "https://api.github.com/repos/wanguo99/codex-rc/releases";
const CDN: &str = "release-assets.githubusercontent.com";
const OBJECT: &str = "11111111-2222-4333-8444-555555555555";

fn response(bytes: &[u8]) -> Vec<u8> {
    [
        format!("HTTP/1.1 200 OK\r\nContent-Length: {}\r\n\r\n", bytes.len()).as_bytes(),
        bytes,
    ]
    .concat()
}
fn chunks(data: &[u8], size: usize) -> Vec<u8> {
    let mut wire = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n".to_vec();
    for block in data.chunks(size) {
        wire.extend(format!("{:x}\r\n", block.len()).as_bytes());
        wire.extend(block);
        wire.extend(b"\r\n");
    }
    wire.extend(b"0\r\n\r\n");
    wire
}

fn location(url: &str) -> Vec<u8> {
    format!("HTTP/1.1 302 Found\r\nLocation: {url}\r\n\r\n").into_bytes()
}

fn cdn(name: &str) -> String {
    format!(
        "https://{CDN}/github-production-release-asset/19/{OBJECT}?sig=synth%2B123&rscd=attachment%3B%20filename%3D{name}"
    )
}

struct Mock {
    stalled: std::sync::Arc<tokio::sync::Notify>,
    replies: VecDeque<Vec<u8>>,
    requests: Vec<String>,
}

impl Mock {
    fn new(replies: impl IntoIterator<Item = Vec<u8>>) -> Self {
        Self {
            stalled: Default::default(),
            replies: replies.into_iter().collect(),
            requests: vec![],
        }
    }
    fn done(&self) {
        assert!(self.replies.is_empty());
    }
}

impl Transport for Mock {
    type Socket = Cursor<Vec<u8>>;

    async fn open(&mut self, request: &Request) -> Result<Self::Socket> {
        let wire = request.wire();
        assert!(wire.contains(&format!("\r\nHost: {}\r\n", request.host())));
        assert!(!wire.contains("Authorization") && !wire.contains("Proxy"));
        assert!(wire.contains("\r\nAccept-Encoding: identity\r\n"));
        self.requests.push(wire);
        let bytes = self
            .replies
            .pop_front()
            .expect("unexpected request or retry");
        if bytes == b"stall" {
            self.stalled.notify_one();
            return std::future::pending().await;
        }
        Ok(Cursor::new(bytes))
    }
}

fn metadata(version: &str, raw: &[u8], signature: &[u8], archive: &[u8]) -> Value {
    let asset = |id: u64, name: &str, bytes: &[u8]| {
        json!({
            "name":name,"id":id,"size":bytes.len(),"state":"uploaded",
            "url":format!("{API}/assets/{id}"),"browser_download_url":format!("{PREFIX}/download/v{version}/{name}"),
            "digest":format!("sha256:{}",sha256(bytes))
        })
    };
    json!({"tag_name":format!("v{version}"),"html_url":format!("{PREFIX}/tag/v{version}"),"draft":false,
        "prerelease":version.contains("-rc"),"assets":[asset(13,ARCHIVE,archive),asset(11,MANIFEST,raw),asset(12,SIGNATURE,signature)]})
}

struct Fixture {
    _tmp: tempfile::TempDir,
    root: PathBuf,
    key: [u8; 32],
    current: Value,
    archive: Vec<u8>,
    raw: Vec<u8>,
    sig: Vec<u8>,
    tag: Value,
}

impl Fixture {
    fn new(size: usize) -> Self {
        let dir = PathBuf::from(std::env::var_os("TMPDIR").expect("Set private TMPDIR"));
        assert!(!dir.canonicalize().unwrap().starts_with("/tmp"));
        let temp = tempfile::tempdir_in(dir).unwrap();
        let root = temp.path().join("install");
        fs::create_dir(&root).unwrap();
        fs::set_permissions(&root, fs::Permissions::from_mode(0o700)).unwrap();
        fs::write(root.join("codex-rc"), b"installed").unwrap();
        fs::set_permissions(root.join("codex-rc"), fs::Permissions::from_mode(0o700)).unwrap();
        let pkcs8 = Ed25519KeyPair::generate_pkcs8(&SystemRandom::new()).unwrap();
        let signer = Ed25519KeyPair::from_pkcs8(pkcs8.as_ref()).unwrap();
        let key = signer.public_key().as_ref().try_into().unwrap();
        let current = json!({
            "version":"1.2.2","webVersion":"1.2.2","schemaVersion":25,
            "apiVersion":2,"coreSessionsOnly":true,"buildProfile":"package","os":"linux","arch":"x86_64",
            "commit":"a".repeat(40),"rustCommit":"a".repeat(40),"webCommit":"a".repeat(40),
            "exampleSha256":sha256(b"config"),"frontendSha256":sha256(b"tree"),"frontendFiles":2,
            "updateKeySha256":manifest::pem_hash(&key),"sqliteVersion":"3.54.1",
        });
        // Opaque bytes for transfer tests. The separate interop test uses
        // a signed deterministic ustar and a real native package-info probe.
        let archive = (0..size).map(|i| (i % 251) as u8).collect::<Vec<_>>();
        let raw = manifest::line(&json!({
            "format":2,"platform":"linux-amd64","runtime":"rust","version":VERSION,"tag":"v1.2.3",
            "channel":"stable","schema":25,"commit":"b".repeat(40),"previous":current["commit"],
            "previousBinary":sha256(b"installed"),"binary":sha256(b"candidate"),
            "previousPackageInfoSha256":sha256(&manifest::line(&current).unwrap()),
            "packageInfoSha256":sha256(b"new"),"size":archive.len(),"sha256":sha256(&archive),
        }))
        .unwrap();
        let sig = signer.sign(&raw).as_ref().to_vec();
        let tag = metadata(VERSION, &raw, &sig, &archive);
        Self {
            _tmp: temp,
            root,
            key,
            current,
            raw,
            sig,
            archive,
            tag,
        }
    }
    fn expected(&self) -> Expected<'_> {
        Expected {
            source: Source::Github,
            key: self.key,
            current: &self.current,
            channel: "stable",
            commit: self.current["commit"].as_str().unwrap(),
        }
    }
    fn responses(&self) -> Vec<Vec<u8>> {
        vec![
            response(&serde_json::to_vec(&self.tag).unwrap()),
            response(&self.raw),
            response(&self.sig),
        ]
    }
    fn mock(&self, last: Vec<u8>) -> Mock {
        let mut steps = self.responses();
        steps.push(last);
        Mock::new(steps)
    }
    async fn fetch(
        &self,
        mock: &mut Mock,
        progress: impl FnMut(Progress) -> Result<()>,
    ) -> Result<Inbox> {
        fetch_with(
            mock,
            &self.root,
            VERSION,
            &sha256(&self.raw),
            &self.expected(),
            progress,
        )
        .await
    }
    fn cleaned(&self) {
        assert_eq!(fs::read_dir(&self.root).unwrap().count(), 1);
        assert_eq!(fs::read(self.root.join("codex-rc")).unwrap(), b"installed");
    }
}

#[tokio::test]
async fn reject_invalid_approval_before_opening_any_connection() {
    let f = Fixture::new(1);
    let mut mock = Mock::new([]);
    for bad in [
        "v1.2.3",
        "1.2.2",
        "1.2.1",
        "1.2.3-rc.1",
        "1.2.3/x",
        "1.2.3?x",
        "1.2.3\r\nHost: bad",
    ] {
        assert!(check_with(&mut mock, bad, &f.expected()).await.is_err());
    }
    assert!(
        fetch_with(&mut mock, &f.root, VERSION, "", &f.expected(), |_| Ok(()))
            .await
            .is_err()
    );
    let local = Expected {
        source: Source::Local,
        ..f.expected()
    };
    assert!(check_with(&mut mock, VERSION, &local).await.is_err());
    assert!(mock.requests.is_empty());
    // Verify the worker futures are Send without polling a real transport.
    fn send(_: impl Send) {}
    send(check(VERSION, &local));
    send(fetch(&f.root, VERSION, &sha256(&f.raw), &local, |_| Ok(())));
}

#[tokio::test]
async fn signed_check_uses_only_fixed_metadata_and_two_attachments() {
    let f = Fixture::new(18);
    let mut mock = Mock::new(f.responses());
    let offer = check_with(&mut mock, VERSION, &f.expected()).await.unwrap();
    mock.done();
    assert_eq!(offer.version, VERSION);
    assert_eq!(offer.size, 18);
    assert_eq!(offer.manifest_hash, sha256(&f.raw));
    assert!(mock.requests[0].starts_with(
        "GET /repos/wanguo99/codex-rc/releases/tags/v1.2.3 HTTP/1.1\r\nHost: api.github.com\r\n"
    ));
    for (index, name) in [(1, MANIFEST), (2, SIGNATURE)] {
        let wire = &mock.requests[index];
        assert!(wire.starts_with(&format!("GET /wanguo99/codex-rc/releases/download/v1.2.3/{name} HTTP/1.1\r\nHost: github.com\r\n")));
        assert!(wire.contains("Accept: application/octet-stream\r\n"));
    }
    f.cleaned();
}

#[tokio::test]
async fn one_transport_fallback_pins_numeric_ids_and_discards_partial_bytes() {
    let f = Fixture::new(77);
    let mut steps = f.responses();
    let partial = format!(
        "HTTP/1.1 200 OK\r\nContent-Length: {}\r\n\r\npartial",
        f.raw.len()
    )
    .into_bytes();
    steps.insert(1, partial);
    steps.push(response(&f.archive));
    let mut mock = Mock::new(steps);
    let inbox = f.fetch(&mut mock, |_| Ok(())).await.unwrap();
    mock.done();
    assert_eq!(fs::read(inbox.path().join(MANIFEST)).unwrap(), f.raw);
    for (i, id) in [(2, 11), (3, 12), (4, 13)] {
        assert!(mock.requests[i].starts_with(&format!(
            "GET /repos/wanguo99/codex-rc/releases/assets/{id} HTTP/1.1\r\nHost: api.github.com\r\n"
        )));
    }
    drop(inbox);
    f.cleaned();
    let mut steps = f.responses();
    let mut short = steps[2].clone();
    short.pop();
    steps[2] = short.clone();
    steps.push(short);
    let mut mock = Mock::new(steps);
    assert!(check_with(&mut mock, VERSION, &f.expected()).await.is_err());
    mock.done();
}

#[tokio::test]
async fn signed_download_reports_written_bytes_and_returns_private_guard() {
    let f = Fixture::new(2 * 1024 * 1024 + 17);
    let size = f.archive.len() as u64;
    for body in [
        response(&f.archive),
        chunks(&f.archive, 777),
        [b"HTTP/1.1 200 OK\r\n\r\n".as_slice(), &f.archive].concat(),
    ] {
        let mut mock = f.mock(body);
        let mut events = Vec::new();
        let inbox = f
            .fetch(&mut mock, |p| {
                let path = fs::read_dir(&f.root)?
                    .filter_map(|e| e.ok())
                    .map(|e| e.path())
                    .find(|p| p.is_dir())
                    .unwrap();
                assert_eq!(fs::metadata(path.join(ARCHIVE))?.len(), p.downloaded_bytes);
                assert_eq!(p.total_bytes, size);
                assert!(p.downloaded_bytes > 0 && p.downloaded_bytes <= size);
                events.push(p.downloaded_bytes);
                Ok(())
            })
            .await
            .unwrap();
        mock.done();
        assert!(events.windows(2).all(|x| x[0] < x[1]));
        assert_eq!(events.last(), Some(&size));
        assert!(events.len() >= 3 && events.len() < 10);
        assert_eq!(inbox.offer().size, size);
        assert_eq!(fs::read_dir(inbox.path()).unwrap().count(), 4);
        assert_eq!(fs::read(inbox.path().join(ARCHIVE)).unwrap(), f.archive);
        assert_eq!(
            release::inspect(&f.root, inbox.path(), &f.expected()).unwrap(),
            *inbox.offer()
        );
        drop(inbox);
        f.cleaned();
    }
}

#[tokio::test]
async fn bad_signed_or_pinned_data_never_opens_archive_or_retries() {
    let f = Fixture::new(446);
    let mut steps = f.responses();
    let mut bad = f.sig.clone();
    bad[0] ^= 1;
    let bad_tag = metadata(VERSION, &f.raw, &bad, &f.archive);
    steps[0] = response(&serde_json::to_vec(&bad_tag).unwrap());
    steps[2] = response(&bad);
    let mut mock = Mock::new(steps);
    assert!(
        f.fetch(&mut mock, |_| panic!("unexpected progress"))
            .await
            .is_err()
    );
    mock.done();
    let mut mock = Mock::new(f.responses().into_iter().take(2));
    assert!(
        fetch_with(
            &mut mock,
            &f.root,
            VERSION,
            &"0".repeat(64),
            &f.expected(),
            |_| panic!()
        )
        .await
        .is_err()
    );
    mock.done();
    let mut steps = f.responses();
    let mut wrong = f.tag.clone();
    wrong["assets"][0]["size"] = json!(447);
    steps[0] = response(&serde_json::to_vec(&wrong).unwrap());
    let mut mock = Mock::new(steps);
    assert!(f.fetch(&mut mock, |_| panic!()).await.is_err());
    mock.done();
    f.cleaned();
}

#[tokio::test]
async fn reject_untrusted_metadata_before_any_asset_request() {
    let f = Fixture::new(243);
    let mut missing = f.tag["assets"].as_array().unwrap().clone();
    missing.pop();
    let mut extra = f.tag["assets"].as_array().unwrap().clone();
    extra.push(json!({"id":99,"name":"extra"}));
    for (pointer, value) in [
        ("/draft", json!(true)),
        ("/tag_name", json!("v1.2.4")),
        ("/prerelease", json!(true)),
        (
            "/html_url",
            json!("https://github.com/other/project/releases/tag/v1.2.3"),
        ),
        ("/assets", json!(missing)),
        ("/assets", json!(extra)),
        ("/assets/0/id", json!(0)),
        ("/assets/1/id", json!("11")),
        (
            "/assets/1/url",
            json!("https://api.github.com/repos/other/repo/releases/assets/11"),
        ),
        (
            "/assets/0/browser_download_url",
            json!(format!("{PREFIX}/download/v1.2.4/{ARCHIVE}")),
        ),
        ("/assets/0/size", json!(manifest::LIMIT + 1)),
        ("/assets/2/size", json!(63)),
        ("/assets/1/size", json!(manifest::SMALL + 1)),
        ("/assets/1/size", json!(0)),
        ("/assets/0/state", json!("uploading")),
        ("/assets/2", f.tag["assets"][1].clone()),
        ("/assets/0/name", json!("../codex-rc")),
    ] {
        let mut tag = f.tag.clone();
        *tag.pointer_mut(pointer).unwrap() = value;
        let mut mock = Mock::new([response(&serde_json::to_vec(&tag).unwrap())]);
        assert!(
            check_with(&mut mock, VERSION, &f.expected()).await.is_err(),
            "{pointer}"
        );
        mock.done();
    }
    let mut duplicate = f.tag.clone();
    duplicate["assets"][0]["id"] = json!(11);
    duplicate["assets"][0]["url"] = json!(format!("{API}/assets/11"));
    assert!(routes::catalog(&serde_json::to_vec(&duplicate).unwrap(), VERSION).is_err());
}

#[tokio::test]
async fn only_single_cdn_hop_bound_to_asset_and_numeric_repository() {
    let f = Fixture::new(987);
    let repo = response(br#"{"full_name":"wanguo99/codex-rc","id":19}"#);
    let mut steps = f.responses();
    let combined = format!(
        "{}&response-content-disposition=attachment%3B+filename%3D{MANIFEST}&repo_id=19",
        cdn(MANIFEST)
    );
    steps.insert(1, location(&combined));
    steps.insert(2, repo.clone());
    steps.insert(
        4,
        location(&cdn(SIGNATURE).replace(CDN, "objects.githubusercontent.com")),
    );
    steps.push(location(&cdn(ARCHIVE)));
    steps.push(response(&f.archive));
    let mut mock = Mock::new(steps);
    let mut events = vec![];
    let inbox = f
        .fetch(&mut mock, |p| {
            events.push(p);
            Ok(())
        })
        .await
        .unwrap();
    assert_eq!(
        events,
        vec![Progress {
            downloaded_bytes: 987,
            total_bytes: 987
        }]
    );
    mock.done();
    assert!(
        mock.requests[2]
            .starts_with("GET /repos/wanguo99/codex-rc HTTP/1.1\r\nHost: api.github.com\r\n")
    );
    assert!(mock.requests[3].contains("Host: release-assets.githubusercontent.com\r\n"));
    assert!(mock.requests[5].contains("Host: objects.githubusercontent.com\r\n"));
    drop(inbox);
    for url in [
        cdn(SIGNATURE),
        cdn(MANIFEST).replace("https:", "http:"),
        cdn(MANIFEST).replace(CDN, "127.0.0.1"),
        cdn(MANIFEST).replace(CDN, "user@release-assets.githubusercontent.com"),
        cdn(MANIFEST).replace(CDN, "release-assets.githubusercontent.com:443"),
        cdn(MANIFEST).replace(CDN, "release-assets.githubusercontent.com.invalid"),
        cdn(MANIFEST).replace(OBJECT, "../other"),
        cdn(MANIFEST).replace(OBJECT, "%2e%2e"),
        format!("{PREFIX}/download/v9.0.0/{MANIFEST}"),
        format!("https://github.com/other/repo/releases/download/v{VERSION}/{MANIFEST}"),
        format!("{}#fragment", cdn(MANIFEST)),
        format!("{}&x=%0D%0A", cdn(MANIFEST)),
        format!("{}&sig=x", cdn(MANIFEST)),
        format!("{}&repo_id=22", cdn(MANIFEST)),
        format!("{}&rscd=attachment%3B+filename%3D{MANIFEST}", cdn(MANIFEST)),
        format!(
            "{}&response-content-disposition=attachment%3B+filename%3D{ARCHIVE}",
            cdn(MANIFEST)
        ),
        cdn(MANIFEST).replace("sig=", "invalid="),
    ] {
        let mut mock = Mock::new([f.responses().remove(0), location(&url)]);
        assert!(check_with(&mut mock, VERSION, &f.expected()).await.is_err());
        mock.done();
    }
    for last in [
        vec![
            location(&cdn(MANIFEST).replace("/19/", "/20/")),
            repo.clone(),
        ],
        vec![
            location(&cdn(MANIFEST)),
            response(br#"{"full_name":"other/project","id":19}"#),
        ],
        vec![location(&cdn(MANIFEST)), repo, location(&cdn(MANIFEST))],
    ] {
        let mut mock = Mock::new(f.responses().into_iter().take(1).chain(last));
        assert!(check_with(&mut mock, VERSION, &f.expected()).await.is_err());
        mock.done();
    }
    let mut mock = Mock::new([location(&cdn(MANIFEST))]);
    assert!(check_with(&mut mock, VERSION, &f.expected()).await.is_err());
    f.cleaned();
}

#[tokio::test]
async fn framing_errors_and_status_are_terminal() {
    let f = Fixture::new(3);
    for bad in [
        "Content-Length: 2\r\n\r\nab",
        "Content-Length: 4\r\n\r\nabcd",
        "Content-Length: 3\r\n\r\nabcd",
        "Content-Length: +3\r\n\r\nabc",
        "Content-Length: 3\r\ncontent-length: 3\r\n\r\nabc",
        "Transfer-Encoding: chunked\r\nContent-Length: 3\r\n\r\nabc",
        "Content-Encoding: gzip\r\n\r\nabc",
        "Content-Range: bytes 0-2/3\r\n\r\nabc",
        "Transfer-Encoding: gzip\r\n\r\nabc",
        "Transfer-Encoding: chunked\r\n\r\n4\r\nabcd\r\n0\r\n\r\n",
        "Transfer-Encoding: chunked\r\n\r\n3\r\nabcxx0\r\n\r\n",
        "Transfer-Encoding: chunked\r\n\r\n3\r\nabc\r\n0\r\nmore\r\n\r\n",
        "Transfer-Encoding: chunked\r\n\r\n3\r\nabc\r\n0\r\n\r\nextra",
        "Transfer-Encoding: chunked\r\n\r\n3\r\nab",
        "Transfer-Encoding: chunked\r\n\r\nfffffffffffffffffff\r\n",
        "Connection: close\r\n\r\nabcd",
        &format!("X-Large: {}\r\n\r\nabc", "a".repeat(32768)),
    ] {
        let body = format!("HTTP/1.1 200 OK\r\n{bad}").into_bytes();
        let mut mock = Mock::new([body]);
        let req = Request::tag(VERSION);
        let invalid = async {
            wire::request(&mut mock, &req)
                .await?
                .body()?
                .bytes(3, true)
                .await
        }
        .await;
        assert!(invalid.is_err());
    }
    for status in [206, 301, 304, 403, 404, 429, 500, 503] {
        let mut mock = Mock::new([
            f.responses().remove(0),
            format!("HTTP/1.1 {status} Error\r\n\r\n").into_bytes(),
        ]);
        assert!(check_with(&mut mock, VERSION, &f.expected()).await.is_err());
        mock.done();
    }
}

#[tokio::test]
async fn no_retry_after_signature_even_for_partial_archive_or_changed_content() {
    let f = Fixture::new(256 * 1024 + 5);
    let mut partial = response(&f.archive);
    partial.truncate(partial.len() - 4096);
    let mut bad_digest = f.archive.clone();
    bad_digest[0] ^= 1;
    let mut extra = response(&f.archive);
    extra.push(0);
    let mut truncated = chunks(&f.archive, 4096);
    truncated.pop();
    for invalid in [
        partial,
        truncated,
        extra,
        response(&bad_digest),
        response(&f.archive[..1]),
        chunks(&vec![1; f.archive.len() + 1], 1024),
    ] {
        let mut mock = f.mock(invalid);
        let mut progress = vec![];
        assert!(
            f.fetch(&mut mock, |p| {
                progress.push(p);
                Ok(())
            })
            .await
            .is_err()
        );
        mock.done();
        assert!(progress.iter().all(|p| p.downloaded_bytes < p.total_bytes));
        f.cleaned();
    }
    fs::write(f.root.join("codex-rc"), b"different").unwrap();
    let mut mock = f.mock(response(&f.archive));
    assert!(
        f.fetch(&mut mock, |p| {
            assert!(p.downloaded_bytes < p.total_bytes);
            Ok(())
        })
        .await
        .is_err()
    );
    mock.done();
    assert_eq!(fs::read_dir(&f.root).unwrap().count(), 1);
}

#[tokio::test]
async fn callback_errors_cancellation_and_write_failure_leave_no_finished_inbox() {
    let f = Fixture::new(65537);
    for fail_at_end in [false, true] {
        let mut mock = f.mock(response(&f.archive));
        let mut called = false;
        assert!(
            f.fetch(&mut mock, |p| {
                if fail_at_end == (p.downloaded_bytes == p.total_bytes) {
                    called = true;
                    anyhow::bail!("fixture stopped");
                }
                Ok(())
            })
            .await
            .is_err()
        );
        assert!(called);
        f.cleaned();
    }
    let mut mock = f.mock(b"stall".to_vec());
    let stalled = mock.stalled.clone();
    tokio::select! {
        _ = stalled.notified() => (),
        _ = f.fetch(&mut mock, |_| panic!()) => panic!("expected a pending transfer"),
    }
    mock.done();
    f.cleaned();
    let file = std::sync::Arc::new(fs::File::open(f.root.join("codex-rc")).unwrap());
    let mut callback = |_| panic!("reported failed write");
    let mut writer = Archive::new(file, 10, &mut callback);
    assert!(wire::Sink::write(&mut writer, b"123").await.is_err());
    assert!(
        wire::Sink::write(&mut writer, b"01234567890")
            .await
            .is_err()
    );
    f.cleaned();
}

#[tokio::test]
async fn cleanup_does_not_follow_an_inbox_replacement() {
    let f = Fixture::new(3);
    let mut mock = f.mock(response(&f.archive));
    let inbox = f.fetch(&mut mock, |_| Ok(())).await.unwrap();
    let old = inbox.path().to_owned();
    let moved = f.root.join("renamed");
    fs::rename(&old, &moved).unwrap();
    fs::create_dir(&old).unwrap();
    fs::write(old.join(ARCHIVE), b"someone else").unwrap();
    drop(inbox);
    assert_eq!(fs::read(old.join(ARCHIVE)).unwrap(), b"someone else");
    assert_eq!(fs::read_dir(&moved).unwrap().count(), 0);
}

#[tokio::test]
async fn valid_signature_for_another_version_is_not_approval() {
    let f = Fixture::new(97);
    let tag = metadata("1.2.4", &f.raw, &f.sig, &f.archive);
    let mut steps = f.responses();
    steps[0] = response(&serde_json::to_vec(&tag).unwrap());
    let mut mock = Mock::new(steps);
    assert!(
        fetch_with(
            &mut mock,
            &f.root,
            "1.2.4",
            &sha256(&f.raw),
            &f.expected(),
            |_| panic!()
        )
        .await
        .is_err()
    );
    mock.done();
    f.cleaned();
}

/// Invoked explicitly with a fresh private bundle by the offline Python
/// interop suite. Only this test adapter reads responses from fixture files.
#[tokio::test]
#[ignore = "run scripts/test_rust_release_download.py with the filtered Rust test executable"]
async fn signer_download_interop() {
    let tmp = PathBuf::from(std::env::var_os("TMPDIR").unwrap());
    assert!(!tmp.canonicalize().unwrap().starts_with("/tmp"));
    crate::platform::check_private(&tmp, true).unwrap();
    let options: Value = serde_json::from_reader(std::io::stdin().lock()).unwrap();
    let root = tmp.join("prior");
    let version = options["target"].as_str().unwrap();
    let expected = Expected {
        commit: options["commit"].as_str().unwrap(),
        channel: options["channel"].as_str().unwrap(),
        current: &options["current"],
        key: serde_json::from_value(options["key"].clone()).unwrap(),
        source: Source::Github,
    };
    let file = |name: &str| fs::read(tmp.join("signed").join(name)).unwrap();
    let raw = file(MANIFEST);
    let signature = file(SIGNATURE);
    let archive = file(ARCHIVE);
    let tag = metadata(version, &raw, &signature, &archive);
    let steps = vec![
        response(&serde_json::to_vec(&tag).unwrap()),
        chunks(&raw, 47),
        response(&signature),
    ];
    let mut mock = Mock::new(steps.clone());
    let offer = check_with(&mut mock, version, &expected).await.unwrap();
    mock.done();
    let mut mock = Mock::new(steps.into_iter().chain([chunks(&archive, 1237)]));
    let mut progress = vec![];
    let inbox = fetch_with(
        &mut mock,
        &root,
        version,
        &offer.manifest_hash,
        &expected,
        |p| {
            progress.push(p);
            Ok(())
        },
    )
    .await
    .unwrap();
    mock.done();
    assert_eq!(
        progress.last().unwrap().downloaded_bytes,
        archive.len() as u64
    );
    assert_eq!(inbox.offer(), &offer);
    assert!(!tmp.join("probed").exists());
    for name in [MANIFEST, SIGNATURE, ARCHIVE, SUMS] {
        assert_eq!(fs::read(inbox.path().join(name)).unwrap(), file(name));
    }
    assert_eq!(
        release::inspect(&root, inbox.path(), &expected).unwrap(),
        offer
    );
    let prepared = release::prepare(
        &root,
        inbox.path(),
        &expected,
        version,
        &offer.manifest_hash,
    )
    .unwrap();
    drop(inbox);
    assert_eq!(
        fs::read(prepared.recheck().unwrap()).unwrap(),
        fs::read(tmp.join("candidate/codex-rc")).unwrap()
    );
    drop(prepared);
    println!("download fixture prepared");
}
