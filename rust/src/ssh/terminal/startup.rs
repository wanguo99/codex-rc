//! Directory names cross the login shell parser only as base64 data.
//! Wait for an unpredictable acknowledgement before allowing terminal input.
use super::inventory::Managed;
use super::*;

fn valid(cwd: &str, windows: bool) -> bool {
    if cwd.chars().count() > 4096 || cwd.chars().any(char::is_control) {
        return false;
    }
    if !windows {
        return cwd.starts_with('/');
    }
    let path = cwd.replace('/', "\\");
    if let Some(network) = path.strip_prefix(r"\\") {
        let mut parts = network.split('\\');
        return parts
            .next()
            .is_some_and(|s| !matches!(s, "" | "." | ".." | "?" | "??"))
            && parts.next().is_some_and(|s| !matches!(s, "" | "." | ".."));
    }
    matches!(path.as_bytes(), [drive,b':',b'\\',..] if drive.is_ascii_alphabetic())
}

fn powershell_pty(data: &str, reason: &str, marker: &str) -> String {
    let script = format!(
        r#"$reason='{reason}';if (!$reason) {{try {{
$d=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{data}'));
$item=Get-Item -LiteralPath $d -Force -ErrorAction Stop;
if (!$item.PSIsContainer) {{$reason='file'}} else {{Set-Location -LiteralPath $d -ErrorAction Stop}}
}} catch [System.Management.Automation.DriveNotFoundException] {{$reason='drive'}}
catch {{$reason=switch ($_.CategoryInfo.Category.ToString()) {{
'PermissionDenied' {{'denied'}} 'ObjectNotFound' {{'missing'}} default {{'unavailable'}} }} }} }}
if ($reason) {{
$path=[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($PWD.Path));
[Console]::WriteLine('{marker}:'+$reason+':'+$path)
}} else {{[Console]::WriteLine('{marker}')}}"#
    );
    let bytes = script
        .encode_utf16()
        .flat_map(u16::to_le_bytes)
        .collect::<Vec<_>>();
    format!(
        "powershell.exe -NoLogo -NoProfile -NoExit -EncodedCommand {}",
        STANDARD.encode(bytes)
    )
}

fn command(
    cwd: &str,
    windows: bool,
    marker: &str,
    launch: Option<&Managed>,
    body: &Open,
) -> String {
    let (data, reason) = if valid(cwd, windows) {
        (STANDARD.encode(cwd), "")
    } else if cwd.is_empty() {
        (String::new(), "empty")
    } else {
        (String::new(), "invalid")
    };
    if windows {
        let cmd = powershell_pty(&data, reason, marker);
        return if cmd.len() <= 7600 {
            cmd
        } else {
            powershell_pty("", "invalid", marker)
        };
    }
    let (create, attach) = launch
        .map(|m| m.startup(body))
        .unwrap_or_else(|| (String::new(), r#"exec "$SHELL" -i"#.into()));
    let script = if body.default_directory || launch.is_some_and(|m| m.existing) {
        format!("{create}echo {marker}\n{attach}")
    } else {
        format!(
            r#"reason="{reason}"
if [ -z "$reason" ]; then
    d=$(printf %s {data} | base64 -d) || exit 1
    if cd "$d" 2>/dev/null; then
        {create}printf "%s\n" {marker}
        {attach}
    fi
    if [ -d "$d" ] && [ ! -x "$d" ]; then reason=denied
    elif [ -e "$d" ] && [ ! -d "$d" ]; then reason=file
    else
        case "$(LC_ALL=C ls -Ld -- "$d" 2>&1 >/dev/null)" in
            *"Permission denied") reason=denied ;;
            *"No such file or directory") reason=missing ;;
            *"Not a directory") reason=file ;;
            *) reason=unavailable ;;
        esac
    fi
fi
path=$(printf %s "$PWD" | base64 | tr -d "\n")
{create}printf "%s:%s:%s\n" {marker} "$reason" "$path"
{attach}"#
        )
    };
    format!("exec /bin/{}", sh(&script))
}

fn issue(code: &str) -> R<&'static str> {
    Ok(match code {
        "empty" => "会话未提供工作目录",
        "invalid" => "会话工作目录格式无效或路径过长",
        "missing" => "会话工作目录不存在",
        "denied" => "没有权限进入会话工作目录",
        "file" => "会话路径不是目录",
        "drive" => "工作目录所在的驱动器不可用",
        "unavailable" => "系统无法切换到会话工作目录",
        _ => return Err("directory"),
    })
}

#[derive(Default)]
pub(super) struct Started {
    pub cwd: Option<String>,
    pub issue: Option<&'static str>,
    pub output: Vec<u8>,
}

fn reply(line: &[u8], marker: &str, windows: bool, cwd: Option<&str>) -> R<Option<Started>> {
    let Some(token) = line.trim_ascii().strip_prefix(marker.as_bytes()) else {
        return Ok(None);
    };
    if token.is_empty() {
        if cwd.is_some_and(|s| !valid(s, windows)) {
            return Err("directory");
        }
        return Ok(Some(Started {
            cwd: cwd.map(str::to_owned),
            ..Default::default()
        }));
    }
    let (reason, encoded) = std::str::from_utf8(token)
        .ok()
        .and_then(|s| s.strip_prefix(':'))
        .and_then(|s| s.split_once(':'))
        .ok_or("directory")?;
    let actual = String::from_utf8(STANDARD.decode(encoded).map_err(|_| "directory")?)
        .map_err(|_| "directory")?;
    if !valid(&actual, windows) {
        return Err("directory");
    }
    Ok(Some(Started {
        cwd: Some(actual),
        issue: Some(issue(reason)?),
        ..Default::default()
    }))
}

pub(super) async fn start(
    ch: &mut russh::Channel<client::Msg>,
    body: &Open,
    cwd: &str,
    windows: bool,
    managed: Option<&Managed>,
) -> R<Started> {
    if body.default_directory && managed.is_none() {
        io(ch.request_shell(true)).await?;
        ack(ch).await?;
        return Ok(Started::default());
    }
    let marker = format!("rc{}", Uuid::new_v4().simple());
    io(ch.exec(true, command(cwd, windows, &marker, managed, body))).await?;
    ack(ch).await?;
    let expected = (!body.default_directory && !managed.is_some_and(|m| m.existing)).then_some(cwd);
    let failed = if managed.is_some() {
        "probe"
    } else {
        "directory"
    };
    let mut lines = 0;
    let mut pending = Vec::new();
    loop {
        let data = match ch.wait().await {
            Some(ChannelMsg::Data { data } | ChannelMsg::ExtendedData { data, .. }) => data,
            Some(ChannelMsg::WindowAdjusted { .. }) => continue,
            _ => return Err(failed),
        };
        for (i, byte) in data.iter().copied().enumerate() {
            if byte != b'\n' {
                if pending.len() >= 24 * 1024 {
                    return Err(failed);
                }
                pending.push(byte);
                continue;
            }
            if let Some(mut result) = reply(&pending, &marker, windows, expected)? {
                result.output.extend_from_slice(&data[i + 1..]);
                return Ok(result);
            }
            pending.clear();
            lines += 1;
            if lines >= 16 {
                return Err(failed);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn open() -> Open {
        serde_json::from_value(json!({"type":"open","targetId":"synthetic","threadId":"t","epoch":"e","pageId":Uuid::new_v4(),"cols":80,"rows":24})).unwrap()
    }
    #[test]
    fn windows_literal_path_and_encoded_length() {
        for path in [
            r"D:\空 格\foo & bar\$(no);'[]",
            r"\\server\share\中文",
            "C:/work",
        ] {
            assert!(valid(path, true));
            let cmd = command(path, true, "rcnonce", None, &open());
            assert!(cmd.starts_with("powershell.exe -NoLogo -NoProfile -NoExit -EncodedCommand "));
            let raw = STANDARD
                .decode(cmd.split_whitespace().last().unwrap())
                .unwrap();
            let script = String::from_utf16(
                &raw.as_chunks::<2>()
                    .0
                    .iter()
                    .map(|b| u16::from_le_bytes([b[0], b[1]]))
                    .collect::<Vec<_>>(),
            )
            .unwrap();
            assert!(
                script.contains("Set-Location -LiteralPath")
                    && script.contains(&STANDARD.encode(path))
                    && !script.contains(path)
            );
        }
        for path in [
            r"C:relative",
            r"\rooted",
            r"\\?\C:\device",
            r"\\.\pipe\test",
            "//?/C:/device",
            "/unix",
            "C:/a\nb",
        ] {
            assert!(!valid(path, true));
        }
        assert_eq!(
            command(
                &format!("C:/{}", "x".repeat(3500)),
                true,
                "rcnonce",
                None,
                &open()
            ),
            powershell_pty("", "invalid", "rcnonce")
        );
    }
    #[test]
    fn only_confirmed_absolute_directories() {
        let parse = |line: &[u8]| reply(line, "rcnonce", false, Some("/synthetic"));
        assert!(parse(b"other").unwrap().is_none());
        assert_eq!(
            parse(b"rcnonce\r").unwrap().unwrap().cwd.as_deref(),
            Some("/synthetic")
        );
        for s in [
            "rcnonce:denied:%%%",
            "rcnonce:unknown:L2E=",
            "rcnonce:drive:YQ==",
            "rcnonce:file:LyAK",
        ] {
            assert!(parse(s.as_bytes()).is_err());
        }
        let result = parse(b"rcnonce:missing:L2E=").unwrap().unwrap();
        assert_eq!(result.cwd.as_deref(), Some("/a"));
        assert_eq!(result.issue, Some("会话工作目录不存在"));
    }
    #[cfg(target_os = "linux")]
    #[test]
    fn literal_posix_cwd() {
        use std::io::Write;
        use std::process::{Command, Stdio};
        let home = tempfile::tempdir().unwrap();
        let dir = home.path().join("空 格 ' ; $(false) $HOME");
        std::fs::create_dir(&dir).unwrap();
        let path = dir.to_str().unwrap();
        let cmd = command(path, false, "rcnonce", None, &open());
        assert!(!cmd.contains(path));
        let mut child = Command::new("/bin/sh")
            .args(["-c", &cmd])
            .current_dir(home.path())
            .env_clear()
            .env("PATH", "/bin:/usr/bin")
            .env("SHELL", "/bin/sh")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .unwrap();
        child
            .stdin
            .take()
            .unwrap()
            .write_all(b"pwd\nexit\n")
            .unwrap();
        let result = child.wait_with_output().unwrap();
        assert!(result.status.success());
        assert_eq!(
            String::from_utf8(result.stdout).unwrap(),
            format!("rcnonce\n{path}\n")
        );
    }
}
