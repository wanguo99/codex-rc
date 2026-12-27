//! Keep the initial directory private at creation, including SQLite sidecars.
use anyhow::{Result, ensure};
use std::{
    ffi::c_void,
    fs::{File, OpenOptions},
    io,
    mem::size_of,
    os::windows::{
        ffi::OsStrExt,
        fs::{MetadataExt, OpenOptionsExt},
    },
    path::Path,
    ptr::{null, null_mut},
};
use windows_sys::Win32::{
    Foundation::{CloseHandle, LocalFree},
    Security::{Authorization::*, *},
    Storage::FileSystem::{
        CreateDirectoryW, FILE_ATTRIBUTE_REPARSE_POINT, FILE_FLAG_OPEN_REPARSE_POINT,
    },
    System::Threading::{GetCurrentProcess, OpenProcessToken},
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

pub fn create_dir(path: &Path) -> Result<()> {
    let name = wide(path)?;
    let sddl = wide(Path::new(&format!("D:P(A;OICI;FA;;;{})", current_sid()?)))?;
    let mut descriptor = null_mut();
    // SAFETY: the descriptor stays valid for the entire CreateDirectoryW call.
    unsafe {
        check(ConvertStringSecurityDescriptorToSecurityDescriptorW(
            sddl.as_ptr(),
            SDDL_REVISION_1,
            &mut descriptor,
            null_mut(),
        ))?;
        let _owned = Local(descriptor);
        let attrs = SECURITY_ATTRIBUTES {
            nLength: size_of::<SECURITY_ATTRIBUTES>() as u32,
            lpSecurityDescriptor: descriptor,
            bInheritHandle: 0,
        };
        check(CreateDirectoryW(name.as_ptr(), &attrs))?;
    }
    check_private(path, true)
}

pub fn check_private(path: &Path, directory: bool) -> Result<()> {
    let metadata = path.symlink_metadata()?;
    ensure!(
        metadata.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT == 0
            && if directory {
                metadata.is_dir()
            } else {
                metadata.is_file()
            },
        "Unexpected reparse point or state file type"
    );
    let name = wide(path)?;
    let account = current_sid()?;
    let mut descriptor = null_mut();
    let mut owner = null_mut();
    let mut acl = null_mut();
    // SAFETY: descriptor owns all returned pointers until Local is dropped.
    // Only ordinary ACCESS_ALLOWED_ACE records are accepted.
    unsafe {
        let error = GetNamedSecurityInfoW(
            name.as_ptr(),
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
            !owner.is_null()
                && !acl.is_null()
                && sid_text(owner)? == account
                && (*acl).AceCount > 0,
            "Private Windows DACL required"
        );
        for i in 0..(*acl).AceCount {
            let mut entry = null_mut();
            check(GetAce(acl, i as u32, &mut entry))?;
            let header = &*entry.cast::<ACE_HEADER>();
            ensure!(
                header.AceType == 0
                    && usize::from(header.AceSize) >= size_of::<ACCESS_ALLOWED_ACE>(),
                "Unexpected Windows access entry"
            );
            let sid = std::ptr::addr_of_mut!((*entry.cast::<ACCESS_ALLOWED_ACE>()).SidStart).cast();
            ensure!(
                sid_text(sid)? == account || IsWellKnownSid(sid, WinLocalSystemSid) != 0,
                "Windows state permissions are too broad"
            );
        }
    }
    Ok(())
}

pub fn create_file(path: &Path) -> Result<File> {
    let file = OpenOptions::new()
        .create_new(true)
        .read(true)
        .write(true)
        .open(path)?;
    check_private(path, false)?;
    Ok(file)
}

pub fn open_file(path: &Path, write: bool) -> Result<File> {
    check_private(path, false)?;
    Ok(OpenOptions::new()
        .read(true)
        .write(write)
        .custom_flags(FILE_FLAG_OPEN_REPARSE_POINT)
        .open(path)?)
}
