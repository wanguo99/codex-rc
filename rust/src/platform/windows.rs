//! Keep the initial directory private at creation, including SQLite sidecars.
use anyhow::{Result, ensure};
use std::{
    ffi::c_void,
    fs::{File, OpenOptions},
    io,
    mem::size_of,
    os::windows::{
        ffi::OsStrExt,
        fs::OpenOptionsExt,
        io::{AsRawHandle, FromRawHandle},
    },
    path::{Component, Path, Prefix},
    ptr::{null, null_mut},
};
use windows_sys::Win32::{
    Foundation::{
        CloseHandle, GENERIC_ALL, GENERIC_READ, GENERIC_WRITE, INVALID_HANDLE_VALUE, LocalFree,
    },
    Security::{Authorization::*, *},
    Storage::FileSystem::{
        BY_HANDLE_FILE_INFORMATION, CREATE_NEW, CreateDirectoryW, CreateFileW, DELETE,
        FILE_ATTRIBUTE_DIRECTORY, FILE_ATTRIBUTE_REPARSE_POINT, FILE_DELETE_CHILD,
        FILE_FLAG_BACKUP_SEMANTICS, FILE_FLAG_OPEN_REPARSE_POINT, FILE_READ_ATTRIBUTES,
        FILE_SHARE_READ, FILE_SHARE_WRITE, FILE_TYPE_DISK, GetDriveTypeW,
        GetFileInformationByHandle, GetFileType, GetVolumeInformationW, MOVEFILE_WRITE_THROUGH,
        MoveFileExW, READ_CONTROL, WRITE_DAC, WRITE_OWNER,
    },
    System::{
        SystemServices::{ACCESS_ALLOWED_ACE_TYPE, ACCESS_DENIED_ACE_TYPE},
        Threading::{GetCurrentProcess, OpenProcessToken},
        WindowsProgramming::DRIVE_FIXED,
    },
};

struct Local(*mut c_void);
impl Drop for Local {
    fn drop(&mut self) {
        // SAFETY: Local owns precisely one allocation returned by Windows.
        unsafe {
            LocalFree(self.0);
        }
    }
}
fn wide(path: &Path) -> Result<Vec<u16>> {
    let mut name: Vec<_> = path.as_os_str().encode_wide().collect();
    ensure!(!name.contains(&0), "Invalid Windows path");
    name.push(0);
    Ok(name)
}
fn check(result: i32) -> io::Result<()> {
    if result == 0 {
        Err(io::Error::last_os_error())
    } else {
        Ok(())
    }
}

unsafe fn sid_text(sid: PSID) -> Result<String> {
    let mut text = null_mut();
    // SAFETY: caller supplies a live OS-issued SID. The returned UTF-16
    // string remains allocated through the copy and is released on drop.
    unsafe {
        check(ConvertSidToStringSidW(sid, &mut text))?;
        let _owned = Local(text.cast());
        let mut n = 0;
        while *text.add(n) != 0 {
            n += 1
        }
        Ok(String::from_utf16(std::slice::from_raw_parts(text, n))?)
    }
}

pub fn current_sid() -> Result<String> {
    let mut token = null_mut();
    let mut elevation = TOKEN_ELEVATION::default();
    let mut len = 0;
    let mut buf = [0u64; 64];
    // SAFETY: the aligned output buffer fits TOKEN_USER plus a maximum SID.
    // Check the OS results before reading and release the handle on both paths.
    unsafe {
        check(OpenProcessToken(
            GetCurrentProcess(),
            TOKEN_QUERY,
            &mut token,
        ))?;
        let elevated = check(GetTokenInformation(
            token,
            TokenElevation,
            (&mut elevation as *mut TOKEN_ELEVATION).cast(),
            size_of::<TOKEN_ELEVATION>() as u32,
            &mut len,
        ));
        let info = check(GetTokenInformation(
            token,
            TokenUser,
            buf.as_mut_ptr().cast(),
            size_of::<[u64; 64]>() as u32,
            &mut len,
        ));
        CloseHandle(token);
        elevated?;
        info?;
        ensure!(
            elevation.TokenIsElevated == 0,
            "Run in a non-elevated terminal"
        );
        sid_text((*buf.as_ptr().cast::<TOKEN_USER>()).User.Sid)
    }
}

pub fn require_user() -> Result<()> {
    let user = current_sid()?;
    let mut admin = [0u64; 16];
    let mut len = size_of::<[u64; 16]>() as u32;
    let mut member = 0;
    // SAFETY: the buffer is aligned and larger than SECURITY_MAX_SID_SIZE.
    // Only check the effective token against the successfully written SID.
    unsafe {
        check(CreateWellKnownSid(
            WinBuiltinAdministratorsSid,
            null_mut(),
            admin.as_mut_ptr().cast(),
            &mut len,
        ))?;
        check(CheckTokenMembership(
            null_mut(),
            admin.as_mut_ptr().cast(),
            &mut member,
        ))?;
    }
    ensure!(
        member == 0 && user != "S-1-5-18",
        "Run as an ordinary Windows user"
    );
    Ok(())
}

pub fn is_own_user(name: &str) -> Result<bool> {
    let name = wide(Path::new(name))?;
    let mut domain = [0u16; 512];
    let mut buf = [0u64; 64];
    let mut bytes = size_of::<[u64; 64]>() as u32;
    let mut nchars = domain.len() as u32;
    let mut kind = 0;
    // SAFETY: Windows writes only within the supplied buffers on success.
    unsafe {
        check(LookupAccountNameW(
            null(),
            name.as_ptr(),
            buf.as_mut_ptr().cast(),
            &mut bytes,
            domain.as_mut_ptr(),
            &mut nchars,
            &mut kind,
        ))?;
        ensure!(kind == SidTypeUser, "Not a Windows user");
        Ok(sid_text(buf.as_mut_ptr().cast())? == current_sid()?)
    }
}

fn local_path(path: &Path) -> Result<()> {
    let mut components = path.components();
    ensure!(
        matches!(components.next(), Some(Component::Prefix(p)) if matches!(p.kind(), Prefix::Disk(_)))
            && components.next() == Some(Component::RootDir)
            && path.file_name().is_some()
            && components.all(|part| matches!(part, Component::Normal(n) if n.to_str().is_some_and(super::windows_names::ordinary))),
        "State requires an ordinary absolute Windows path"
    );
    let root = wide(path.ancestors().last().expect("absolute Windows path"))?;
    let mut fs_name = [0u16; 261];
    // SAFETY: root is terminated and the filesystem buffer spans the given capacity.
    unsafe {
        ensure!(
            GetDriveTypeW(root.as_ptr()) == DRIVE_FIXED,
            "State requires a fixed drive"
        );
        check(GetVolumeInformationW(
            root.as_ptr(),
            null_mut(),
            0,
            null_mut(),
            null_mut(),
            null_mut(),
            fs_name.as_mut_ptr(),
            fs_name.len() as u32,
        ))?;
    }
    let end = fs_name
        .iter()
        .position(|c| *c == 0)
        .unwrap_or(fs_name.len());
    ensure!(
        String::from_utf16(&fs_name[..end])?.eq_ignore_ascii_case("NTFS"),
        "State requires NTFS"
    );
    Ok(())
}

fn trusted(sid: &str, user: &str, private: bool) -> bool {
    sid == user || sid == "S-1-5-18" // Local System
        || (!private && matches!(sid,
            "S-1-5-32-544" // Administrators
            | "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464" // TrustedInstaller
        ))
}

fn validate_handle(file: &File, user: &str, directory: bool, private: bool) -> Result<()> {
    let handle = file.as_raw_handle();
    let mut info = BY_HANDLE_FILE_INFORMATION::default();
    let mut descriptor = null_mut();
    let mut owner = null_mut();
    let mut acl = null_mut();
    // SAFETY: the borrowed file stays open. The OS descriptor owns the owner,
    // DACL and checked ACE pointers until the Local guard is dropped.
    unsafe {
        ensure!(
            GetFileType(handle) == FILE_TYPE_DISK,
            "Expected a disk object"
        );
        check(GetFileInformationByHandle(handle, &mut info))?;
        ensure!(
            info.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT == 0
                && (info.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY != 0) == directory
                && (directory || info.nNumberOfLinks == 1),
            "Invalid Windows state type or link"
        );
        let error = GetSecurityInfo(
            handle,
            SE_FILE_OBJECT,
            OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION,
            &mut owner,
            null_mut(),
            &mut acl,
            null_mut(),
            &mut descriptor,
        );
        if error != 0 {
            return Err(io::Error::from_raw_os_error(error as i32).into());
        }
        let _owned = Local(descriptor);
        ensure!(
            !owner.is_null() && !acl.is_null() && IsValidAcl(acl) != 0,
            "Windows state requires a DACL"
        );
        let owner = sid_text(owner)?;
        ensure!(
            if private {
                owner == user
            } else {
                trusted(&owner, user, false)
            },
            "Unexpected state owner"
        );
        for i in 0..(*acl).AceCount {
            let mut entry = null_mut();
            check(GetAce(acl, i as u32, &mut entry))?;
            let header = &*entry.cast::<ACE_HEADER>();
            if u32::from(header.AceType) == ACCESS_DENIED_ACE_TYPE
                || (!private && u32::from(header.AceFlags) & INHERIT_ONLY_ACE != 0)
            {
                continue;
            }
            ensure!(
                u32::from(header.AceType) == ACCESS_ALLOWED_ACE_TYPE
                    && usize::from(header.AceSize) >= size_of::<ACCESS_ALLOWED_ACE>(),
                "Unexpected Windows access entry"
            );
            let ace = entry.cast::<ACCESS_ALLOWED_ACE>();
            let sid = sid_text(std::ptr::addr_of_mut!((*ace).SidStart).cast())?;
            let replacement = FILE_DELETE_CHILD | DELETE | WRITE_DAC | WRITE_OWNER | GENERIC_ALL;
            ensure!(
                trusted(&sid,user,private) || sid == "S-1-3-4" // OWNER RIGHTS
                || (!private && (*ace).Mask & replacement == 0),
                "Windows state permissions are too broad"
            );
        }
    }
    Ok(())
}

const SHARING: u32 = FILE_SHARE_READ | FILE_SHARE_WRITE;

fn inspect(path: &Path) -> io::Result<File> {
    OpenOptions::new()
        .access_mode(READ_CONTROL | FILE_READ_ATTRIBUTES)
        .share_mode(SHARING)
        .custom_flags(FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_BACKUP_SEMANTICS)
        .open(path)
}

// Deny delete sharing from the drive root down until the leaf is open.
fn parents(path: &Path, user: &str, private_parent: bool) -> Result<Vec<File>> {
    local_path(path)?;
    let mut paths: Vec<_> = path.ancestors().skip(1).collect();
    let mut guards = Vec::new();
    while let Some(parent) = paths.pop() {
        let handle = inspect(parent)?;
        validate_handle(&handle, user, true, private_parent && paths.is_empty())?;
        guards.push(handle);
    }
    Ok(guards)
}

pub fn validate_state_path(path: &Path) -> Result<()> {
    let user = current_sid()?;
    let _parents = parents(path, &user, false)?;
    match inspect(path) {
        Ok(file) => validate_handle(&file, &user, true, true),
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(()),
        Err(error) => Err(error.into()),
    }
}

fn private_descriptor(user: &str, directory: bool) -> Result<Local> {
    let flags = if directory { "OICI" } else { "" };
    let sddl = wide(Path::new(&format!(
        "O:{user}D:P(A;{flags};FA;;;{user})(A;{flags};FA;;;SY)"
    )))?;
    let mut descriptor = null_mut();
    // SAFETY: SDDL is terminated and Local takes the returned allocation.
    unsafe {
        check(ConvertStringSecurityDescriptorToSecurityDescriptorW(
            sddl.as_ptr(),
            SDDL_REVISION_1,
            &mut descriptor,
            null_mut(),
        ))?;
    }
    Ok(Local(descriptor))
}

fn attrs(descriptor: &Local) -> SECURITY_ATTRIBUTES {
    SECURITY_ATTRIBUTES {
        nLength: size_of::<SECURITY_ATTRIBUTES>() as u32,
        lpSecurityDescriptor: descriptor.0,
        bInheritHandle: 0,
    }
}

pub fn create_dir(path: &Path) -> Result<()> {
    validate_state_path(path)?;
    let user = current_sid()?;
    let _parents = parents(path, &user, false)?;
    let descriptor = private_descriptor(&user, true)?;
    let name = wide(path)?;
    // SAFETY: name and descriptor stay valid for the entire call.
    unsafe {
        check(CreateDirectoryW(name.as_ptr(), &attrs(&descriptor)))?;
    }
    validate_handle(&inspect(path)?, &user, true, true)
}

pub fn check_private(path: &Path, directory: bool) -> Result<()> {
    let user = current_sid()?;
    let _parents = parents(path, &user, false)?;
    validate_handle(&inspect(path)?, &user, directory, true)
}

pub(super) fn check_open(_path: &Path, file: &File) -> Result<()> {
    // All file handles deny delete sharing, preventing replacement during reads.
    validate_handle(file, &current_sid()?, false, true)
}

pub(super) fn create_file(path: &Path) -> Result<File> {
    let user = current_sid()?;
    let _parents = parents(path, &user, true)?;
    let descriptor = private_descriptor(&user, false)?;
    let name = wide(path)?;
    // SAFETY: name and descriptor live through creation. File owns the valid handle.
    let file = unsafe {
        let handle = CreateFileW(
            name.as_ptr(),
            GENERIC_READ | GENERIC_WRITE | READ_CONTROL,
            SHARING,
            &attrs(&descriptor),
            CREATE_NEW,
            FILE_FLAG_OPEN_REPARSE_POINT,
            null_mut(),
        );
        if handle == INVALID_HANDLE_VALUE {
            return Err(io::Error::last_os_error().into());
        }
        File::from_raw_handle(handle)
    };
    Ok(file)
}

pub(super) fn open_file(path: &Path, write: bool) -> Result<File> {
    let user = current_sid()?;
    let _parents = parents(path, &user, false)?;
    let file = OpenOptions::new()
        .read(true)
        .write(write)
        .share_mode(SHARING)
        .custom_flags(FILE_FLAG_OPEN_REPARSE_POINT)
        .open(path)?;
    validate_handle(&file, &user, false, true)?;
    Ok(file)
}

pub(super) fn publish_new(staged: &Path, path: &Path) -> Result<()> {
    let _parents = parents(path, &current_sid()?, true)?;
    let staged = wide(staged)?;
    let destination = wide(path)?;
    // SAFETY: live terminated names. Same directory, never replace or copy.
    unsafe {
        check(MoveFileExW(
            staged.as_ptr(),
            destination.as_ptr(),
            MOVEFILE_WRITE_THROUGH,
        ))?;
    }
    Ok(())
}

// Bind disposable native verification to the process account's known folder.
// Production state still requires an explicit path. No legacy store is opened.
#[cfg(test)]
pub(super) fn user_local_appdata() -> Result<std::path::PathBuf> {
    use std::{ffi::OsString, os::windows::ffi::OsStringExt};
    use windows_sys::Win32::{
        System::Com::CoTaskMemFree,
        UI::Shell::{FOLDERID_LocalAppData, KF_FLAG_DONT_VERIFY, SHGetKnownFolderPath},
    };
    let mut token = null_mut();
    let mut name = null_mut();
    // SAFETY: the token is closed after lookup; copy the terminated path
    // before releasing the shell allocation on every return path.
    let value = unsafe {
        check(OpenProcessToken(
            GetCurrentProcess(),
            TOKEN_QUERY | TOKEN_IMPERSONATE | TOKEN_DUPLICATE,
            &mut token,
        ))?;
        let status = SHGetKnownFolderPath(
            &FOLDERID_LocalAppData,
            KF_FLAG_DONT_VERIFY as u32,
            token,
            &mut name,
        );
        CloseHandle(token);
        let result = if status >= 0 && !name.is_null() {
            let mut len = 0;
            while *name.add(len) != 0 {
                len += 1;
            }
            Some(OsString::from_wide(std::slice::from_raw_parts(name, len)))
        } else {
            None
        };
        CoTaskMemFree(name.cast());
        result.ok_or_else(|| anyhow::anyhow!("Cannot locate user LocalAppData"))?
    };
    let path = std::path::PathBuf::from(value);
    local_path(&path)?;
    Ok(path)
}

#[test]
fn rejects_non_local_or_reserved_paths_before_volume_lookup() {
    for invalid in [
        r"relative",
        r"C:relative",
        r"\\server\share\state",
        r"\\?\C:\state",
        r"C:\state\..\other",
        r"C:\state\nul.txt",
        r"C:\state:other",
    ] {
        assert!(local_path(Path::new(invalid)).is_err());
    }
}

#[test]
fn rejects_broad_inheritable_directory_acl() -> Result<()> {
    let tmp = tempfile::tempdir_in(user_local_appdata()?)?;
    let path = tmp.path().join("unsafe");
    let name = wide(&path)?;
    let user = current_sid()?;
    let sddl = wide(Path::new(&format!(
        "O:{user}D:P(A;OICI;FA;;;{user})(A;OIIO;FR;;;WD)"
    )))?;
    let mut raw = null_mut();
    // SAFETY: create an empty disposable directory with an inherit-only
    // Everyone grant. Its descriptor and name remain live across creation.
    unsafe {
        check(ConvertStringSecurityDescriptorToSecurityDescriptorW(
            sddl.as_ptr(),
            SDDL_REVISION_1,
            &mut raw,
            null_mut(),
        ))?;
        let descriptor = Local(raw);
        check(CreateDirectoryW(name.as_ptr(), &attrs(&descriptor)))?;
    }
    assert!(validate_state_path(&path).is_err());
    Ok(())
}
