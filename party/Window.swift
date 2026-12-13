// Input here controls the AI panel. N64 actions come from MCP.
import AppKit

final class Display: NSObject, NSApplicationDelegate, NSWindowDelegate {
    let window = NSWindow(contentRect: NSRect(x:0,y:0,width:800,height:600),
                          styleMask: [.titled,.closable,.miniaturizable,.resizable],
                          backing:.buffered, defer:false)
    let view = NSImageView()
    let path = CommandLine.arguments[1]
    let parent = getppid()
    var modified: Date?
    var menu = false
    var paused = false
    var settings = false

    func send(_ action: String) {
        FileHandle.standardOutput.write(Data((action + "\n").utf8))
    }
    func handle(_ e:NSEvent) -> NSEvent? {
        if e.type == .keyDown {
            let keys: [UInt16:String] = [31:"Options",53:"B",126:"Up",125:"Down",123:"Left",
                                        124:"Right",0:"A",11:"B",36:menu ? "A" : "Start",8:"Options"]
            if let key = keys[e.keyCode] {
                if !e.isARepeat { send(key) }
                return nil
            }
        } else if e.type == .leftMouseDown && e.window === window {
            let p = view.convert(e.locationInWindow, from:nil)
            let x = 960*p.x/view.bounds.width
            let y = 720*(1-p.y/view.bounds.height)
            if menu && x > 210 && x < 750 {
                if (208...275).contains(y) {send("OnOff")}
                if (276...340).contains(y) {send("Detail")}
                if (342...410).contains(y) {send("Back")}
            } else if !menu && paused && x>320 && x<680 && y>621 && y<668 {
                send("Options")
            } else if !menu && settings && x > 308 && x < 686 && y > 50 && y < 101 {
                send("Options")
            }
        }
        return e
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSEvent.addLocalMonitorForEvents(matching:[.keyDown,.leftMouseDown]) { [weak self] e in self?.handle(e) }
        let main = NSMenu()
        let item = NSMenuItem()
        item.title = "Game"
        main.addItem(item)
        let submenu = NSMenu(title:"Game")
        submenu.addItem(withTitle:"AI Player Options", action:#selector(options),keyEquivalent:"o").target = self
        submenu.addItem(withTitle:"Close Window", action:#selector(NSWindow.performClose(_:)),keyEquivalent:"w")
        item.submenu = submenu
        NSApp.mainMenu = main
        window.title = "Mario Party \(CommandLine.arguments[2])  •  AI Player"
        window.contentAspectRatio = NSSize(width:960,height:720)
        window.contentMinSize = NSSize(width:480,height:360)
        window.backgroundColor = .black
        window.delegate = self
        window.isReleasedWhenClosed = false
        view.imageScaling = .scaleProportionallyUpOrDown
        window.contentView = view
        if let screen = NSScreen.main {
            let scale = min(1, (screen.visibleFrame.height-48)/600, screen.visibleFrame.width/800)
            window.setContentSize(NSSize(width:800*scale,height:600*scale))
        }
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps:true)
        Timer.scheduledTimer(withTimeInterval:1.0/30, repeats:true) { [weak self] _ in
            self?.refresh()
        }
    }
    @objc func options() { send("Options") }
    func refresh() {
        guard parent == getppid() else { NSApp.terminate(nil); return }
        guard let info = try? FileManager.default.attributesOfItem(atPath:path),
              let stamp = info[.modificationDate] as? Date, stamp != modified,
              let data = try? Data(contentsOf:URL(fileURLWithPath:path)),
              let frame = NSImage(data:data) else { return }
        menu = FileManager.default.fileExists(atPath:path+".menu")
        paused = FileManager.default.fileExists(atPath:path+".pause")
        settings = FileManager.default.fileExists(atPath:path+".settings")
        view.image = frame
        modified = stamp
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication) -> Bool { true }
}
let app = NSApplication.shared
let display = Display()
app.delegate = display
app.setActivationPolicy(.regular)
app.run()
