#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use serde::Deserialize;
use std::fs;
use std::path::PathBuf;
use tauri::{
    menu::{Menu, MenuItem},
    tray::TrayIconBuilder,
    Manager, WebviewUrl, WebviewWindowBuilder, WindowEvent,
};

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
struct AppConfig {
    menu_url: String,
    manage_url: String,
    open_display_on_start: bool,
    open_admin_on_start: bool,
    display_monitor_index: usize,
    display_fullscreen: bool,
}

impl Default for AppConfig {
    fn default() -> Self {
        Self {
            menu_url: "http://127.0.0.1:8000/display/".into(),
            manage_url: "http://127.0.0.1:8000/admin/".into(),
            open_display_on_start: true,
            open_admin_on_start: true,
            display_monitor_index: 1,
            display_fullscreen: true,
        }
    }
}

fn load_config() -> AppConfig {
    let candidates = [
        std::env::current_exe()
            .ok()
            .and_then(|p| p.parent().map(|d| d.join("config.json"))),
        Some(PathBuf::from("config.json")),
    ];
    for candidate in candidates.into_iter().flatten() {
        if let Ok(raw) = fs::read_to_string(&candidate) {
            if let Ok(cfg) = serde_json::from_str::<AppConfig>(&raw) {
                return cfg;
            }
        }
    }
    AppConfig::default()
}

fn open_display_window(app: &tauri::AppHandle, cfg: &AppConfig) -> tauri::Result<()> {
    if let Some(win) = app.get_webview_window("menu-display") {
        let _ = win.show();
        let _ = win.set_focus();
        return Ok(());
    }
    let url = cfg.menu_url.parse().expect("invalid menuUrl in config.json");
    let builder = WebviewWindowBuilder::new(app, "menu-display", WebviewUrl::External(url))
        .title("Homy · 27\" Menu Display")
        .decorations(!cfg.display_fullscreen);

    let win = builder.build()?;
    if let Ok(monitors) = app.available_monitors() {
        if let Some(mon) = monitors.get(cfg.display_monitor_index).or_else(|| monitors.first()) {
            let pos = mon.position();
            let _ = win.set_position(*pos);
        }
    }
    if cfg.display_fullscreen {
        let _ = win.set_fullscreen(true);
    }
    Ok(())
}

fn open_admin_window(app: &tauri::AppHandle, cfg: &AppConfig) -> tauri::Result<()> {
    if let Some(win) = app.get_webview_window("admin-panel") {
        let _ = win.show();
        let _ = win.set_focus();
        return Ok(());
    }
    let url = cfg.manage_url.parse().expect("invalid manageUrl in config.json");
    let win = WebviewWindowBuilder::new(app, "admin-panel", WebviewUrl::External(url))
        .title("Homy · Admin Panel")
        .inner_size(1280.0, 820.0)
        .center()
        .build()?;

    let win_clone = win.clone();
    win.on_window_event(move |event| {
        if let WindowEvent::CloseRequested { api, .. } = event {
            // Hide admin window to tray so the 27" menu display keeps running uninterrupted.
            api.prevent_close();
            let _ = win_clone.hide();
        }
    });
    Ok(())
}

fn main() {
    let cfg = load_config();
    tauri::Builder::default()
        .setup(move |app| {
            let show_display = MenuItem::with_id(app, "show_display", "打开菜单大屏", true, None::<&str>)?;
            let show_admin = MenuItem::with_id(app, "show_admin", "打开后台管理", true, None::<&str>)?;
            let quit = MenuItem::with_id(app, "quit", "退出 HomyCafe", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&show_display, &show_admin, &quit])?;

            let menu_url = cfg.menu_url.clone();
            let manage_url = cfg.manage_url.clone();
            let disp_idx = cfg.display_monitor_index;
            let disp_fs = cfg.display_fullscreen;

            TrayIconBuilder::new()
                .menu(&menu)
                .on_menu_event(move |app, event| match event.id.as_ref() {
                    "show_display" => {
                        let c = AppConfig {
                            menu_url: menu_url.clone(),
                            manage_url: manage_url.clone(),
                            open_display_on_start: true,
                            open_admin_on_start: false,
                            display_monitor_index: disp_idx,
                            display_fullscreen: disp_fs,
                        };
                        let _ = open_display_window(app, &c);
                    }
                    "show_admin" => {
                        let c = AppConfig {
                            menu_url: menu_url.clone(),
                            manage_url: manage_url.clone(),
                            open_display_on_start: false,
                            open_admin_on_start: true,
                            display_monitor_index: disp_idx,
                            display_fullscreen: disp_fs,
                        };
                        let _ = open_admin_window(app, &c);
                    }
                    "quit" => app.exit(0),
                    _ => {}
                })
                .build(app)?;

            if cfg.open_display_on_start {
                open_display_window(app.handle(), &cfg)?;
            }
            if cfg.open_admin_on_start {
                open_admin_window(app.handle(), &cfg)?;
            }
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("error while running HomyCafe desktop shell");
}
