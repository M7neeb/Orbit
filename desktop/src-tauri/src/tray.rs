//! Tray icon: ORBIT keeps running there when the window is closed, so it can work while the PC is idle.

use std::time::Duration;

use tauri::menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Manager};
use tauri_plugin_autostart::ManagerExt;

use crate::backend::PORT;

pub fn show_window(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
    }
}

fn pause_self_development() {
    std::thread::spawn(|| {
        let _ = ureq::post(&format!("http://127.0.0.1:{PORT}/api/dev/stop"))
            .timeout(Duration::from_secs(15))
            .set("Content-Type", "application/json")
            .send_string("{}");
    });
}

pub fn build(app: &AppHandle) -> tauri::Result<()> {
    let autostart_on = app.autolaunch().is_enabled().unwrap_or(false);
    let open = MenuItem::with_id(app, "open", "ORBIT öffnen", true, None::<&str>)?;
    let pause = MenuItem::with_id(app, "pause", "Selbstentwicklung anhalten", true, None::<&str>)?;
    let autostart = CheckMenuItem::with_id(app, "autostart", "Mit Windows starten", true, autostart_on, None::<&str>)?;
    let quit = MenuItem::with_id(app, "quit", "Beenden", true, None::<&str>)?;
    let separator = PredefinedMenuItem::separator(app)?;
    let menu = Menu::with_items(app, &[&open, &pause, &autostart, &separator, &quit])?;

    let toggle = autostart.clone();
    TrayIconBuilder::with_id("orbit")
        .icon(app.default_window_icon().cloned().expect("the bundle has an icon"))
        .tooltip("ORBIT")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(move |app, event| match event.id.as_ref() {
            "open" => show_window(app),
            "pause" => pause_self_development(),
            "autostart" => {
                let launcher = app.autolaunch();
                let enabled = launcher.is_enabled().unwrap_or(false);
                let _ = if enabled { launcher.disable() } else { launcher.enable() };
                let _ = toggle.set_checked(launcher.is_enabled().unwrap_or(!enabled));
            }
            "quit" => app.exit(0),
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click { button: MouseButton::Left, button_state: MouseButtonState::Up, .. } = event {
                show_window(tray.app_handle());
            }
        })
        .build(app)?;
    Ok(())
}
