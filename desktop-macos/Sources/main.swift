import Cocoa
import WebKit

struct AppConfig: Codable {
    var menuUrl: String
    var manageUrl: String
    var openDisplayOnStart: Bool
    var openAdminOnStart: Bool
    var displayMonitorIndex: Int
    var displayFullscreen: Bool

    static let `default` = AppConfig(
        menuUrl: "http://127.0.0.1:8000/display/",
        manageUrl: "http://127.0.0.1:8000/admin/",
        openDisplayOnStart: true,
        openAdminOnStart: true,
        displayMonitorIndex: 1,
        displayFullscreen: false
    )
}

final class AppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate, WKUIDelegate, WKNavigationDelegate {
    private var config: AppConfig = .default
    private var displayWindow: NSWindow?
    private var adminWindow: NSWindow?
    private var displayWebView: WKWebView?
    private var adminWebView: WKWebView?
    private var statusItem: NSStatusItem?
    private var sleepActivity: NSObjectProtocol?

    private var userConfigURL: URL {
        let appSupport = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first!
        return appSupport.appendingPathComponent("HomyCafe", isDirectory: true).appendingPathComponent("config.json")
    }

    private func loadConfig() -> AppConfig {
        // 1. Optional override next to HomyCafe.app
        let besideApp = Bundle.main.bundleURL.deletingLastPathComponent().appendingPathComponent("config.json")
        if let data = try? Data(contentsOf: besideApp),
           let cfg = try? JSONDecoder().decode(AppConfig.self, from: data) {
            return cfg
        }
        // 2. Standard macOS user config
        if let data = try? Data(contentsOf: userConfigURL),
           let cfg = try? JSONDecoder().decode(AppConfig.self, from: data) {
            return cfg
        }
        // 3. Auto-create default config.json for easy editing
        ensureDefaultConfigFile()
        return .default
    }

    private func ensureDefaultConfigFile() {
        let dir = userConfigURL.deletingLastPathComponent()
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        if !FileManager.default.fileExists(atPath: userConfigURL.path) {
            let encoder = JSONEncoder()
            encoder.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
            if let data = try? encoder.encode(AppConfig.default) {
                try? data.write(to: userConfigURL)
            }
        }
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
        sleepActivity = ProcessInfo.processInfo.beginActivity(
            options: [.idleDisplaySleepDisabled, .idleSystemSleepDisabled],
            reason: "HOMY 後素 菜单大屏常亮防熄屏"
        )
        config = loadConfig()
        setupMainMenu()
        setupStatusBar()

        if config.openDisplayOnStart {
            openDisplayWindow(makeKey: !config.openAdminOnStart)
        }
        if config.openAdminOnStart {
            openAdminWindow(makeKey: true)
        }
        NSApp.activate(ignoringOtherApps: true)
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if !flag {
            openDisplayWindow(makeKey: false)
            openAdminWindow(makeKey: true)
        }
        return true
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        // Keep running in the menu bar tray just like the Windows version
        return false
    }

    // MARK: - Main Menu (Enables Cmd+C/V/X/A/Z inside WKWebView inputs)
    private func setupMainMenu() {
        let mainMenu = NSMenu()

        // App Menu
        let appItem = NSMenuItem()
        let appMenu = NSMenu(title: "HomyCafe")
        appMenu.addItem(withTitle: "打开菜单大屏", action: #selector(menuShowDisplay), keyEquivalent: "1")
        appMenu.addItem(withTitle: "打开后台管理", action: #selector(menuShowAdmin), keyEquivalent: "2")
        appMenu.addItem(withTitle: "刷新当前页面", action: #selector(menuReloadBoth), keyEquivalent: "r")
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: "打开配置文件 (config.json)", action: #selector(menuOpenConfig), keyEquivalent: ",")
        appMenu.addItem(withTitle: "重新加载配置", action: #selector(menuReloadConfig), keyEquivalent: "")
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: "退出 HomyCafe", action: #selector(menuQuit), keyEquivalent: "q")
        appItem.submenu = appMenu
        mainMenu.addItem(appItem)

        // Edit Menu
        let editItem = NSMenuItem()
        let editMenu = NSMenu(title: "编辑")
        editMenu.addItem(withTitle: "撤销", action: Selector(("undo:")), keyEquivalent: "z")
        editMenu.addItem(withTitle: "重做", action: Selector(("redo:")), keyEquivalent: "Z")
        editMenu.addItem(NSMenuItem.separator())
        editMenu.addItem(withTitle: "剪切", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        editMenu.addItem(withTitle: "拷贝", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: "粘贴", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        editMenu.addItem(withTitle: "全选", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = editMenu
        mainMenu.addItem(editItem)

        // Window Menu
        let winItem = NSMenuItem()
        let winMenu = NSMenu(title: "窗口")
        winMenu.addItem(withTitle: "菜单大屏全屏切换", action: #selector(menuToggleDisplayFullscreen), keyEquivalent: "f")
        winMenu.addItem(withTitle: "关闭当前窗口", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        winItem.submenu = winMenu
        mainMenu.addItem(winItem)

        NSApp.mainMenu = mainMenu
    }

    // MARK: - Menu Bar Tray Icon
    private func setupStatusBar() {
        let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        item.button?.title = "☕ Homy"

        let menu = NSMenu()
        menu.addItem(withTitle: "打开 / 显示菜单大屏", action: #selector(menuShowDisplay), keyEquivalent: "")
        menu.addItem(withTitle: "菜单大屏全屏切换", action: #selector(menuToggleDisplayFullscreen), keyEquivalent: "")
        menu.addItem(withTitle: "打开 / 显示后台管理", action: #selector(menuShowAdmin), keyEquivalent: "")
        menu.addItem(withTitle: "刷新两个页面", action: #selector(menuReloadBoth), keyEquivalent: "")
        menu.addItem(NSMenuItem.separator())
        menu.addItem(withTitle: "打开配置文件 (config.json)", action: #selector(menuOpenConfig), keyEquivalent: "")
        menu.addItem(withTitle: "重新加载配置并刷新", action: #selector(menuReloadConfig), keyEquivalent: "")
        menu.addItem(NSMenuItem.separator())
        menu.addItem(withTitle: "退出 HomyCafe", action: #selector(menuQuit), keyEquivalent: "")
        item.menu = menu
        statusItem = item
    }

    // MARK: - WebView Builder
    private func makeWebView() -> WKWebView {
        let wvConfig = WKWebViewConfiguration()
        wvConfig.websiteDataStore = .default()
        wvConfig.preferences.javaScriptCanOpenWindowsAutomatically = true
        let wv = WKWebView(frame: .zero, configuration: wvConfig)
        wv.uiDelegate = self
        wv.navigationDelegate = self
        wv.allowsBackForwardNavigationGestures = false
        return wv
    }

    // MARK: - Window 1: Menu Display (27" screen)
    private func openDisplayWindow(makeKey: Bool) {
        if let win = displayWindow {
            if makeKey {
                win.makeKeyAndOrderFront(nil)
            } else {
                win.orderFront(nil)
            }
            NSApp.activate(ignoringOtherApps: true)
            return
        }

        let screens = NSScreen.screens
        let hasSecondary = screens.count > config.displayMonitorIndex
        let targetScreen = hasSecondary ? screens[config.displayMonitorIndex] : (screens.first ?? NSScreen.main!)
        let vis = targetScreen.visibleFrame

        let rect: NSRect
        if hasSecondary {
            rect = targetScreen.frame
        } else {
            let w = min(1040, vis.width * 0.72)
            let h = min(585, vis.height * 0.72)
            rect = NSRect(x: vis.minX + 24, y: vis.maxY - h - 24, width: w, height: h)
        }

        let win = NSWindow(
            contentRect: rect,
            styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView],
            backing: .buffered,
            defer: false
        )
        win.title = "HOMY 後素 · 菜单大屏"
        win.titlebarAppearsTransparent = true
        win.titleVisibility = .hidden
        win.isMovableByWindowBackground = true
        win.backgroundColor = NSColor(calibratedRed: 0.08, green: 0.07, blue: 0.06, alpha: 1.0)
        win.collectionBehavior.insert(.fullScreenPrimary)
        win.isReleasedWhenClosed = false
        win.delegate = self

        let wv = makeWebView()
        wv.setValue(false, forKey: "drawsBackground")
        wv.frame = win.contentView?.bounds ?? rect
        wv.autoresizingMask = [.width, .height]
        win.contentView?.addSubview(wv)

        if let url = URL(string: config.menuUrl) {
            wv.load(URLRequest(url: url))
        }

        displayWindow = win
        displayWebView = wv

        if makeKey {
            win.makeKeyAndOrderFront(nil)
        } else {
            win.orderFront(nil)
        }
        if config.displayFullscreen && !win.styleMask.contains(.fullScreen) {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) {
                win.toggleFullScreen(nil)
            }
        }
    }

    // MARK: - Window 2: Admin Panel
    private func openAdminWindow(makeKey: Bool) {
        if let win = adminWindow {
            if makeKey {
                win.makeKeyAndOrderFront(nil)
            } else {
                win.orderFront(nil)
            }
            NSApp.activate(ignoringOtherApps: true)
            return
        }

        let screen = NSScreen.screens.first ?? NSScreen.main!
        let vis = screen.visibleFrame
        let w = min(1120, vis.width * 0.80)
        let h = min(740, vis.height * 0.84)
        let x = max(vis.minX + 24, vis.maxX - w - 24)
        let y = max(vis.minY + 24, vis.maxY - h - 40)

        let win = NSWindow(
            contentRect: NSRect(x: x, y: y, width: w, height: h),
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        win.title = "Homy · 后台管理"
        win.isReleasedWhenClosed = false
        win.delegate = self

        let wv = makeWebView()
        wv.frame = win.contentView?.bounds ?? NSRect(x: 0, y: 0, width: w, height: h)
        wv.autoresizingMask = [.width, .height]
        win.contentView?.addSubview(wv)

        if let url = URL(string: config.manageUrl) {
            wv.load(URLRequest(url: url))
        }

        adminWindow = win
        adminWebView = wv

        if makeKey {
            win.makeKeyAndOrderFront(nil)
        } else {
            win.orderFront(nil)
        }
    }

    // MARK: - NSWindowDelegate (Hide instead of quitting)
    func windowShouldClose(_ sender: NSWindow) -> Bool {
        sender.orderOut(nil)
        return false
    }

    // MARK: - WKUIDelegate (Native file upload, alert, confirm, target=_blank)
    func webView(
        _ webView: WKWebView,
        runOpenPanelWith parameters: WKOpenPanelParameters,
        initiatedByFrame frame: WKFrameInfo,
        completionHandler: @escaping ([URL]?) -> Void
    ) {
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.canChooseDirectories = parameters.allowsDirectories
        panel.canChooseFiles = true
        panel.begin { response in
            completionHandler(response == .OK ? panel.urls : nil)
        }
    }

    func webView(
        _ webView: WKWebView,
        runJavaScriptAlertPanelWithMessage message: String,
        initiatedByFrame frame: WKFrameInfo,
        completionHandler: @escaping () -> Void
    ) {
        let alert = NSAlert()
        alert.messageText = "HomyCafe"
        alert.informativeText = message
        alert.addButton(withTitle: "确定")
        alert.runModal()
        completionHandler()
    }

    func webView(
        _ webView: WKWebView,
        runJavaScriptConfirmPanelWithMessage message: String,
        initiatedByFrame frame: WKFrameInfo,
        completionHandler: @escaping (Bool) -> Void
    ) {
        let alert = NSAlert()
        alert.messageText = "HomyCafe"
        alert.informativeText = message
        alert.addButton(withTitle: "确定")
        alert.addButton(withTitle: "取消")
        completionHandler(alert.runModal() == .alertFirstButtonReturn)
    }

    func webView(
        _ webView: WKWebView,
        createWebViewWith configuration: WKWebViewConfiguration,
        for navigationAction: WKNavigationAction,
        windowFeatures: WKWindowFeatures
    ) -> WKWebView? {
        if let url = navigationAction.request.url {
            NSWorkspace.shared.open(url)
        }
        return nil
    }

    // MARK: - Actions
    @objc private func menuShowDisplay() {
        openDisplayWindow(makeKey: true)
    }

    @objc private func menuShowAdmin() {
        openAdminWindow(makeKey: true)
    }

    @objc private func menuToggleDisplayFullscreen() {
        openDisplayWindow(makeKey: true)
        displayWindow?.toggleFullScreen(nil)
    }

    @objc private func menuReloadBoth() {
        displayWebView?.reload()
        adminWebView?.reload()
    }

    @objc private func menuOpenConfig() {
        ensureDefaultConfigFile()
        NSWorkspace.shared.open(userConfigURL)
    }

    @objc private func menuReloadConfig() {
        config = loadConfig()
        if let url = URL(string: config.menuUrl) {
            displayWebView?.load(URLRequest(url: url))
        }
        if let url = URL(string: config.manageUrl) {
            adminWebView?.load(URLRequest(url: url))
        }
    }

    @objc private func menuQuit() {
        NSApp.terminate(nil)
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.run()
