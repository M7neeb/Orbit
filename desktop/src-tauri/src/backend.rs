//! Starts ORBIT's Python backend, keeps it running and stops it with the app.
//!
//! Does what Start_ORBIT_Server.bat did: the start guard runs before every start, a restart that ORBIT
//! asked for (after a checked change) or a pending start check starts it again, and a crash is retried
//! a few times before the window shows the error.

use std::fs::{self, OpenOptions};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use std::time::{Duration, Instant};

pub const PORT: u16 = 8765;
const MAX_CRASHES: u32 = 3;

#[derive(Clone, Debug)]
pub struct Paths {
    pub python: PathBuf,
    pub app: PathBuf,
    pub data: PathBuf,
}

impl Paths {
    /// The installed layout is <install>/python/python.exe and <install>/Anwendung. ORBIT_PYTHON and
    /// ORBIT_APP_DIR point a development build at a normal Python and the repo's app folder.
    pub fn find(install: &Path) -> Paths {
        let python = std::env::var_os("ORBIT_PYTHON").map(PathBuf::from).unwrap_or_else(|| {
            if cfg!(windows) { install.join("python").join("python.exe") } else { install.join("python").join("bin").join("python3") }
        });
        let app = std::env::var_os("ORBIT_APP_DIR").map(PathBuf::from).unwrap_or_else(|| install.join("Anwendung"));
        let data = std::env::var_os("ORBIT_DATA_ROOT")
            .map(PathBuf::from)
            .unwrap_or_else(|| app.parent().map(Path::to_path_buf).unwrap_or_else(|| install.to_path_buf()));
        Paths { python, app, data }
    }

    fn flag(&self, name: &str) -> PathBuf {
        self.data.join("Zwischenspeicher").join(name)
    }

    pub fn log_file(&self) -> PathBuf {
        self.data.join("Protokolle").join("server.log")
    }
}

#[derive(Debug, PartialEq)]
pub enum Next {
    Stop,
    Restart,
    RetryAfterCrash,
    GiveUp,
}

/// What to do after the backend process ended.
pub fn next_step(stopping: bool, restart_requested: bool, start_check_pending: bool, crashes: u32) -> Next {
    if stopping {
        Next::Stop
    } else if restart_requested || start_check_pending {
        // A pending start check means a self-made change is being tried; guard.py counts the attempts.
        Next::Restart
    } else if crashes < MAX_CRASHES {
        Next::RetryAfterCrash
    } else {
        Next::GiveUp
    }
}

pub struct Backend {
    pub paths: Paths,
    child: Mutex<Option<Child>>,
    stopping: AtomicBool,
    supervising: AtomicBool,
    #[cfg(windows)]
    job: Option<job::Job>,
}

impl Backend {
    pub fn new(paths: Paths) -> Backend {
        Backend {
            paths,
            child: Mutex::new(None),
            stopping: AtomicBool::new(false),
            supervising: AtomicBool::new(false),
            #[cfg(windows)]
            job: job::Job::new(),
        }
    }

    fn adopt(&self, child: &Child) {
        #[cfg(windows)]
        if let Some(job) = &self.job {
            job.add(child);
        }
        #[cfg(not(windows))]
        let _ = child;
    }

    fn command(&self, args: &[&str]) -> Command {
        let mut cmd = Command::new(&self.paths.python);
        cmd.args(args).current_dir(&self.paths.app).stdin(Stdio::null());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            const CREATE_NO_WINDOW: u32 = 0x0800_0000;
            cmd.creation_flags(CREATE_NO_WINDOW);
        }
        cmd
    }

    fn run_guard(&self) {
        let guard = self.paths.app.join("backend").join("guard.py");
        if let Ok(mut child) = self.command(&[&guard.to_string_lossy()]).stdout(Stdio::null()).stderr(Stdio::null()).spawn() {
            self.adopt(&child);
            let _ = child.wait();
        }
    }

    fn spawn_server(&self) -> std::io::Result<Child> {
        let log_path = self.paths.log_file();
        if let Some(dir) = log_path.parent() {
            fs::create_dir_all(dir)?;
        }
        let log = OpenOptions::new().create(true).append(true).open(&log_path)?;
        let app_dir = self.paths.app.to_string_lossy().to_string();
        let port = PORT.to_string();
        self.command(&["-m", "uvicorn", "backend.main:app", "--app-dir", &app_dir, "--host", "127.0.0.1", "--port", &port])
            .stdout(log.try_clone()?)
            .stderr(log)
            .spawn()
    }

    /// Runs until the app quits or the backend keeps crashing. Returns an error text for the window.
    pub fn supervise(&self) -> Option<String> {
        self.supervising.store(true, Ordering::SeqCst);
        let result = self.keep_running();
        self.supervising.store(false, Ordering::SeqCst);
        result
    }

    fn keep_running(&self) -> Option<String> {
        let mut crashes = 0;
        loop {
            self.run_guard();
            let started = Instant::now();
            match self.spawn_server() {
                Ok(child) => {
                    self.adopt(&child);
                    *self.child.lock().unwrap() = Some(child);
                }
                Err(err) => return Some(format!("Python konnte nicht gestartet werden: {err}\n{}", self.paths.python.display())),
            }
            // Wait without holding the lock, so stop() can kill the process meanwhile.
            loop {
                std::thread::sleep(Duration::from_millis(300));
                let mut slot = self.child.lock().unwrap();
                match slot.as_mut().map(|c| c.try_wait()) {
                    Some(Ok(None)) => continue,
                    _ => {
                        *slot = None;
                        break;
                    }
                }
            }
            if started.elapsed() > Duration::from_secs(120) {
                crashes = 0; // it ran fine for a while: this is a new problem, not the same crash again
            }
            let restart = self.paths.flag("ORBIT_RESTART.flag");
            let restart_requested = restart.exists();
            if restart_requested {
                let _ = fs::remove_file(&restart);
            }
            let pending = self.paths.flag("ORBIT_PENDING_CHECK.json").exists();
            match next_step(self.stopping.load(Ordering::SeqCst), restart_requested, pending, crashes) {
                Next::Stop => return None,
                Next::Restart => std::thread::sleep(Duration::from_secs(2)),
                Next::RetryAfterCrash => {
                    crashes += 1;
                    std::thread::sleep(Duration::from_secs(3));
                }
                Next::GiveUp => return Some(format!("Der ORBIT-Server ist {MAX_CRASHES}-mal hintereinander abgestürzt.\n\n{}", self.log_tail())),
            }
        }
    }

    pub fn stop(&self) {
        self.stopping.store(true, Ordering::SeqCst);
        if let Some(child) = self.child.lock().unwrap().as_mut() {
            kill_tree(child);
        }
    }

    /// Stops the backend and waits until it is gone, so its files can be replaced.
    pub fn stop_and_wait(&self, limit: Duration) {
        self.stop();
        let deadline = Instant::now() + limit;
        while self.supervising.load(Ordering::SeqCst) && Instant::now() < deadline {
            std::thread::sleep(Duration::from_millis(100));
        }
    }

    /// Undo stop(): the next supervise() runs the backend again.
    pub fn resume(&self) {
        self.stopping.store(false, Ordering::SeqCst);
    }

    pub fn log_tail(&self) -> String {
        let text = fs::read_to_string(self.paths.log_file()).unwrap_or_default();
        let lines: Vec<&str> = text.lines().collect();
        lines[lines.len().saturating_sub(15)..].join("\n")
    }
}

/// The backend may have started test runs of its own; they have to go too.
fn kill_tree(child: &mut Child) {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        let _ = Command::new("taskkill")
            .args(["/PID", &child.id().to_string(), "/T", "/F"])
            .creation_flags(0x0800_0000)
            .status();
    }
    let _ = child.kill();
    let _ = child.wait();
}

/// Windows ends every process in the job when the app's handle to it closes, also when the app is
/// killed or crashes. Without it the backend would keep running, after an update even the old code.
#[cfg(windows)]
mod job {
    use std::os::windows::io::AsRawHandle;
    use std::process::Child;
    use windows_sys::Win32::Foundation::HANDLE;
    use windows_sys::Win32::System::JobObjects::{
        AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation, SetInformationJobObject,
        JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    };

    pub struct Job(HANDLE);

    // The handle is only passed to Windows calls, which may come from any thread.
    unsafe impl Send for Job {}
    unsafe impl Sync for Job {}

    impl Job {
        pub fn new() -> Option<Job> {
            unsafe {
                let handle = CreateJobObjectW(std::ptr::null(), std::ptr::null());
                if handle.is_null() {
                    return None;
                }
                let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
                info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
                let ok = SetInformationJobObject(
                    handle,
                    JobObjectExtendedLimitInformation,
                    &info as *const _ as *const std::ffi::c_void,
                    std::mem::size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
                );
                if ok == 0 {
                    return None;
                }
                Some(Job(handle))
            }
        }

        pub fn add(&self, child: &Child) {
            unsafe {
                AssignProcessToJobObject(self.0, child.as_raw_handle() as HANDLE);
            }
        }
    }
}

/// True once ORBIT answers on its port.
pub fn is_up() -> bool {
    ureq::get(&format!("http://127.0.0.1:{PORT}/api/health"))
        .timeout(Duration::from_secs(10))
        .call()
        .is_ok()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn quitting_always_stops() {
        assert_eq!(next_step(true, true, true, 0), Next::Stop);
    }

    #[test]
    fn restart_after_a_checked_change() {
        assert_eq!(next_step(false, true, false, 2), Next::Restart);
        assert_eq!(next_step(false, false, true, 5), Next::Restart);
    }

    #[test]
    fn crashes_are_retried_then_reported() {
        assert_eq!(next_step(false, false, false, 0), Next::RetryAfterCrash);
        assert_eq!(next_step(false, false, false, 2), Next::RetryAfterCrash);
        assert_eq!(next_step(false, false, false, 3), Next::GiveUp);
    }

    #[test]
    fn installed_layout() {
        let paths = Paths::find(Path::new("/x/ORBIT"));
        if std::env::var_os("ORBIT_APP_DIR").is_none() {
            assert_eq!(paths.app, Path::new("/x/ORBIT/Anwendung"));
            assert_eq!(paths.data, Path::new("/x/ORBIT"));
        }
    }
}
