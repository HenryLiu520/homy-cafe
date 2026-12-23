//go:build windows

package main

import (
	"encoding/json"
	"flag"
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
	"time"
	"unsafe"

	"github.com/jchv/go-webview2"
)

type AppConfig struct {
	MenuURL             string `json:"menuUrl"`
	ManageURL           string `json:"manageUrl"`
	OpenDisplayOnStart  bool   `json:"openDisplayOnStart"`
	OpenAdminOnStart    bool   `json:"openAdminOnStart"`
	DisplayMonitorIndex int    `json:"displayMonitorIndex"`
	DisplayFullscreen   bool   `json:"displayFullscreen"`
}

func defaultConfig() AppConfig {
	return AppConfig{
		MenuURL:             "http://127.0.0.1:8000/display/",
		ManageURL:           "http://127.0.0.1:8000/admin/",
		OpenDisplayOnStart:  true,
		OpenAdminOnStart:    true,
		DisplayMonitorIndex: 1,
		DisplayFullscreen:   true,
	}
}

func exeDir() string {
	exe, err := os.Executable()
	if err != nil {
		return "."
	}
	return filepath.Dir(exe)
}

func webviewDataDir(sub string) string {
	base := os.Getenv("LOCALAPPDATA")
	if base == "" {
		base = exeDir()
	}
	dir := filepath.Join(base, "HomyCafe", sub)
	_ = os.MkdirAll(dir, 0755)
	return dir
}

func loadConfig() AppConfig {
	cfgPath := filepath.Join(exeDir(), "config.json")
	raw, err := os.ReadFile(cfgPath)
	if err != nil {
		cfg := defaultConfig()
		if b, err2 := json.MarshalIndent(cfg, "", "  "); err2 == nil {
			_ = os.WriteFile(cfgPath, b, 0644)
		}
		return cfg
	}
	cfg := defaultConfig()
	_ = json.Unmarshal(raw, &cfg)
	return cfg
}

// Win32 monitor enumeration for placing menu window on the 27" secondary monitor.
type rect struct {
	Left, Top, Right, Bottom int32
}

type monitorInfo struct {
	CbSize    uint32
	RcMonitor rect
	RcWork    rect
	DwFlags   uint32
}

var (
	user32                  = syscall.NewLazyDLL("user32.dll")
	kernel32                = syscall.NewLazyDLL("kernel32.dll")
	procEnumDisplayMonitors = user32.NewProc("EnumDisplayMonitors")
	procGetMonitorInfoW     = user32.NewProc("GetMonitorInfoW")
	procGetWindowLongW      = user32.NewProc("GetWindowLongW")
	procSetWindowLongW      = user32.NewProc("SetWindowLongW")
	procSetWindowPos        = user32.NewProc("SetWindowPos")
	procLoadIconW           = user32.NewProc("LoadIconW")
	procSendMessageW        = user32.NewProc("SendMessageW")
	procGetModuleHandleW    = kernel32.NewProc("GetModuleHandleW")
	procSetThreadExecState  = kernel32.NewProc("SetThreadExecutionState")
)

const (
	gwlStyle            = ^uintptr(15) // -16
	gwlExStyle          = ^uintptr(19) // -20
	wsPopup             = 0x80000000
	wsVisible           = 0x10000000
	wsClipSiblings      = 0x04000000
	wsClipChildren      = 0x02000000
	wsCaption           = 0x00C00000
	wsThickFrame        = 0x00040000
	wsBorder            = 0x00800000
	wsDlgFrame          = 0x00400000
	wsSysMenu           = 0x00080000
	wsMinimizeBox       = 0x00020000
	wsMaximizeBox       = 0x00010000
	wsExDlgModalFrame   = 0x00000001
	wsExWindowEdge      = 0x00000100
	wsExClientEdge      = 0x00000200
	wsExStaticEdge      = 0x00020000
	swpFrameChange      = 0x0020
	swpShowWindow       = 0x0040
	swpNoOwnerZOrder    = 0x0200
	wmSetIcon           = 0x0080
	iconSmall           = 0
	iconBig             = 1
	esContinuous        = 0x80000000
	esSystemRequired    = 0x00000001
	esDisplayRequired   = 0x00000002
)

func applyEmbeddedIcon(hwnd uintptr) {
	if hwnd == 0 {
		return
	}
	hInst, _, _ := procGetModuleHandleW.Call(0)
	// rsrc embeds the default icon group at resource ID 1 (or 2)
	for _, id := range []uintptr{1, 2, 101} {
		hIcon, _, _ := procLoadIconW.Call(hInst, id)
		if hIcon != 0 {
			procSendMessageW.Call(hwnd, wmSetIcon, iconBig, hIcon)
			procSendMessageW.Call(hwnd, wmSetIcon, iconSmall, hIcon)
			return
		}
	}
}

// keepDisplayAwake prevents Windows from turning off the monitor or sleeping while the menu screen is open.
func keepDisplayAwake() {
	flags := uintptr(esContinuous | esDisplayRequired | esSystemRequired)
	procSetThreadExecState.Call(flags)
	go func() {
		ticker := time.NewTicker(60 * time.Second)
		defer ticker.Stop()
		for range ticker.C {
			procSetThreadExecState.Call(flags)
		}
	}()
}

func getMonitors() []rect {
	var list []rect
	cb := syscall.NewCallback(func(hMon uintptr, hdc uintptr, lprc uintptr, dwData uintptr) uintptr {
		var mi monitorInfo
		mi.CbSize = uint32(unsafe.Sizeof(mi))
		ret, _, _ := procGetMonitorInfoW.Call(hMon, uintptr(unsafe.Pointer(&mi)))
		if ret != 0 {
			list = append(list, mi.RcMonitor)
		}
		return 1
	})
	procEnumDisplayMonitors.Call(0, 0, cb, 0)
	return list
}

func makeBorderlessFullscreen(hwnd uintptr, target rect) {
	// Strip ALL titlebar/border/frame styles so DWM never draws a white top bar
	style, _, _ := procGetWindowLongW.Call(hwnd, gwlStyle)
	style &^= uintptr(wsCaption | wsThickFrame | wsBorder | wsDlgFrame | wsSysMenu | wsMinimizeBox | wsMaximizeBox)
	style |= uintptr(wsPopup | wsVisible | wsClipChildren | wsClipSiblings)
	procSetWindowLongW.Call(hwnd, gwlStyle, style)

	exStyle, _, _ := procGetWindowLongW.Call(hwnd, gwlExStyle)
	exStyle &^= uintptr(wsExDlgModalFrame | wsExWindowEdge | wsExClientEdge | wsExStaticEdge)
	procSetWindowLongW.Call(hwnd, gwlExStyle, exStyle)

	w := target.Right - target.Left
	h := target.Bottom - target.Top
	// Note: Do NOT call webview2.SetSize after this — go-webview2's SetSize uses AdjustWindowRect(WS_OVERLAPPEDWINDOW)
	// which re-introduces a 32px white bar at the top! SetWindowPos natively triggers WM_SIZE for WebView2.
	procSetWindowPos.Call(
		hwnd,
		0, // HWND_TOP
		uintptr(target.Left),
		uintptr(target.Top),
		uintptr(w),
		uintptr(h),
		swpFrameChange|swpShowWindow|swpNoOwnerZOrder,
	)
}

func fallbackOpenEdge(url string, fullscreen bool) {
	args := []string{"--new-window", "--no-first-run"}
	if fullscreen {
		args = append(args, "--kiosk", url, "--edge-kiosk-type=fullscreen")
	} else {
		args = append(args, "--app="+url)
	}
	cmd := exec.Command("msedge.exe", args...)
	_ = cmd.Start()
}

func runDisplayWindow(cfg AppConfig) {
	keepDisplayAwake()
	defer procSetThreadExecState.Call(uintptr(esContinuous))

	w := webview2.NewWithOptions(webview2.WebViewOptions{
		Debug:     false,
		AutoFocus: false,
		DataPath:  webviewDataDir("webview-display"),
		WindowOptions: webview2.WindowOptions{
			Title:  "Homy · 27寸菜单大屏",
			Width:  1280,
			Height: 720,
			Center: true,
		},
	})
	if w == nil {
		fallbackOpenEdge(cfg.MenuURL, cfg.DisplayFullscreen)
		return
	}
	defer w.Destroy()

	w.Navigate(cfg.MenuURL)
	hwnd := uintptr(w.Window())
	applyEmbeddedIcon(hwnd)
	monitors := getMonitors()
	if cfg.DisplayFullscreen && len(monitors) >= 1 {
		idx := cfg.DisplayMonitorIndex
		if idx < 0 || idx >= len(monitors) {
			idx = 0
		}
		target := monitors[idx]
		w.Dispatch(func() {
			makeBorderlessFullscreen(hwnd, target)
		})
		// Re-apply once after WebView2 finishes initializing to guarantee zero top bar
		go func() {
			time.Sleep(450 * time.Millisecond)
			w.Dispatch(func() {
				makeBorderlessFullscreen(hwnd, target)
			})
		}()
	}
	w.Run()
}

func runAdminWindow(cfg AppConfig) {
	w := webview2.NewWithOptions(webview2.WebViewOptions{
		Debug:     false,
		AutoFocus: true,
		DataPath:  webviewDataDir("webview-admin"),
		WindowOptions: webview2.WindowOptions{
			Title:  "Homy · 后台管理",
			Width:  1280,
			Height: 820,
			Center: true,
		},
	})
	if w == nil {
		fallbackOpenEdge(cfg.ManageURL, false)
		return
	}
	defer w.Destroy()

	w.Navigate(cfg.ManageURL)
	applyEmbeddedIcon(uintptr(w.Window()))
	w.Run()
}

func main() {
	winMode := flag.String("window", "", "internal window selector: display | admin")
	flag.Parse()

	cfg := loadConfig()
	switch *winMode {
	case "display":
		runDisplayWindow(cfg)
	case "admin":
		runAdminWindow(cfg)
	default:
		exe, err := os.Executable()
		if err != nil {
			return
		}
		if cfg.OpenDisplayOnStart {
			_ = exec.Command(exe, "--window=display").Start()
		}
		if cfg.OpenDisplayOnStart && cfg.OpenAdminOnStart {
			time.Sleep(250 * time.Millisecond)
		}
		if cfg.OpenAdminOnStart {
			_ = exec.Command(exe, "--window=admin").Start()
		}
	}
}
