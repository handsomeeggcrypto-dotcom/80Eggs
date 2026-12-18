// Desk Moe: Egg from Moe Fights lives on the Mac screen. Now and then another fighter drops by.
// Built by ./build.sh into "Desk Moe.app". Art comes from assets/ (made by build_assets.py).
import Cocoa
import ServiceManagement

let HOME = "egg"            // who lives here
let BASE_H: CGFloat = 110   // Egg's walking height in points at Medium size
let GRAVITY: CGFloat = 2200
let SIZES: [(String, CGFloat)] = [("Small", 0.7), ("Medium", 1.0), ("Large", 1.4)]

let args = CommandLine.arguments
let FAST = args.contains("--visit")      // testing: a friend shows up right away

// MARK: - Art

final class Fighter {
    let key: String
    let name: String
    let size: CGFloat
    var frames: [String: NSImage] = [:]
    var walkPx: CGFloat = 240

    init?(key: String, info: [String: Any], dir: URL) {
        self.key = key
        name = (info["name"] as? String) ?? key.uppercased()
        size = CGFloat((info["size"] as? Double) ?? 1)
        for f in (info["frames"] as? [String]) ?? [] {
            if let im = NSImage(contentsOf: dir.appendingPathComponent(key).appendingPathComponent(f + ".webp")) {
                // size in pixels, so the maths below stays in pixels
                if let rep = im.representations.first { im.size = NSSize(width: rep.pixelsWide, height: rep.pixelsHigh) }
                frames[f] = im
            }
        }
        guard let walk = frames["walk_01"], frames["idle_01"] != nil else { return nil }
        walkPx = walk.size.height
    }

    func img(_ n: String) -> NSImage { frames[n] ?? frames["idle_01"]! }
    var display: String { name.capitalized }
}

var FIGHTERS: [String: Fighter] = [:]

func loadArt() {
    guard let dir = Bundle.main.resourceURL?.appendingPathComponent("assets"),
          let data = try? Data(contentsOf: dir.appendingPathComponent("manifest.json")),
          let json = try? JSONSerialization.jsonObject(with: data) as? [String: [String: Any]] else { return }
    for (key, info) in json {
        if let f = Fighter(key: key, info: info, dir: dir) { FIGHTERS[key] = f }
    }
}

// MARK: - Screens

func screen(at p: NSPoint) -> NSScreen? {
    NSScreen.screens.first { $0.frame.contains(p) }
        ?? NSScreen.screens.first { p.x >= $0.frame.minX && p.x < $0.frame.maxX }
}

// MARK: - Little floating things (hearts, z's, "!")

struct Bit {
    var text: String
    var color: NSColor
    var x: CGFloat, y: CGFloat      // from the top of the head, centre
    var vx: CGFloat, vy: CGFloat
    var age: Double = 0
    var life: Double
    var size: CGFloat
}

// MARK: - The window and drawing

final class PetPanel: NSPanel {
    override var canBecomeKey: Bool { false }
    override var canBecomeMain: Bool { false }
}

final class PetView: NSView {
    weak var pet: Pet?
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }

    override func hitTest(_ point: NSPoint) -> NSView? {
        guard let pet = pet else { return nil }
        let p = convert(point, from: superview)
        return pet.bodyRect().insetBy(dx: -4, dy: -4).contains(p) ? self : nil
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let pet = pet else { return }
        NSGraphicsContext.current?.imageInterpolation = .high
        let r = pet.bodyRect()
        NSGraphicsContext.saveGraphicsState()
        if pet.faceLeft {
            let t = NSAffineTransform()
            t.translateX(by: bounds.midX, yBy: 0)
            t.scaleX(by: -1, yBy: 1)
            t.translateX(by: -bounds.midX, yBy: 0)
            t.concat()
        }
        pet.image.draw(in: r, from: .zero, operation: .sourceOver, fraction: 1)
        NSGraphicsContext.restoreGraphicsState()

        let top = r.maxY
        for b in pet.bits {
            let fade = CGFloat(max(0, min(1, (b.life - b.age) / 0.4)))
            let font = NSFont.boldSystemFont(ofSize: b.size)
            let s = NSAttributedString(string: b.text, attributes: [
                .font: font, .foregroundColor: b.color.withAlphaComponent(fade),
                .strokeColor: NSColor.white.withAlphaComponent(fade), .strokeWidth: -3])
            let sz = s.size()
            s.draw(at: NSPoint(x: bounds.midX + b.x - sz.width / 2, y: top + b.y))
        }
    }

    override func mouseDown(with e: NSEvent) { pet?.mouseDown() }
    override func mouseDragged(with e: NSEvent) { pet?.mouseDragged() }
    override func mouseUp(with e: NSEvent) { pet?.mouseUp() }
}

// MARK: - A Moe on the screen

enum Mode { case idle, think, walk, sit, sleep, wave, punch, hop, held, fall, land, dizzy }

final class Pet {
    let f: Fighter
    let isHome: Bool
    let panel: PetPanel
    let view = PetView()
    var scale: CGFloat           // points per art pixel
    var x: CGFloat = 0, y: CGFloat = 0     // the feet, in screen points
    var vx: CGFloat = 0, vy: CGFloat = 0
    var mode: Mode = .idle
    var t: Double = 0, dur: Double = 2
    var targetX: CGFloat = 0
    var faceLeft = false
    var bits: [Bit] = []
    var scr: NSScreen

    // visitors
    var stay: Double = 0
    var leaving = false
    var entering = false
    var gone = false

    // mouse
    var grabDX: CGFloat = 0, grabDY: CGFloat = 0
    var downAt = NSPoint.zero
    var dragging = false
    var lastM = NSPoint.zero, lastMT = 0.0, mvx: CGFloat = 0, mvy: CGFloat = 0
    var pressed = false

    var winW: CGFloat = 0, winH: CGFloat = 0
    let footPad: CGFloat = 2, headRoom: CGFloat = 60

    init(_ f: Fighter, home: Bool, userSize: CGFloat, on s: NSScreen) {
        self.f = f
        isHome = home
        scr = s
        scale = BASE_H * f.size * userSize / f.walkPx
        panel = PetPanel(contentRect: .zero, styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = false
        panel.level = .floating
        panel.collectionBehavior = [.canJoinAllSpaces, .stationary, .ignoresCycle, .fullScreenAuxiliary]
        panel.isReleasedWhenClosed = false
        panel.hidesOnDeactivate = false
        view.pet = self
        panel.contentView = view
        resize()
    }

    func resize() {
        var w: CGFloat = 0, h: CGFloat = 0
        for im in f.frames.values { w = max(w, im.size.width); h = max(h, im.size.height) }
        winW = ceil(w * scale) + 40
        winH = ceil(h * scale) + footPad + headRoom
        panel.setContentSize(NSSize(width: winW, height: winH))
        view.frame = NSRect(x: 0, y: 0, width: winW, height: winH)
        place()
    }

    func setUserSize(_ u: CGFloat) {
        scale = BASE_H * f.size * u / f.walkPx
        resize()
        view.needsDisplay = true
    }

    var half: CGFloat { f.img("walk_01").size.width * scale / 2 }
    var area: NSRect { scr.visibleFrame }
    var ground: CGFloat { area.minY }
    var busy: Bool { [.held, .fall, .land, .dizzy, .wave, .hop].contains(mode) || leaving || entering }

    var frameName: String {
        switch mode {
        case .idle: return "idle_01"
        case .think: return "idle_02"
        case .walk:
            let cyc = ["walk_01", "walk_02", "walk_03", "walk_02"]
            return cyc[Int(t / 0.16) % 4]
        case .sit, .sleep, .land: return "crouch_01"
        case .wave: return "win_01"
        case .punch: return "punch_02"
        case .hop: return vy > 0 ? "jump_02" : "jump_01"
        case .held: return "hit_01"
        case .fall: return "jump_01"
        case .dizzy: return "koed_01"
        }
    }
    var image: NSImage { f.img(frameName) }

    func bodyRect() -> NSRect {
        let im = image
        let w = im.size.width * scale, h = im.size.height * scale
        return NSRect(x: winW / 2 - w / 2, y: footPad, width: w, height: h)
    }

    func place() {
        panel.setFrameOrigin(NSPoint(x: round(x - winW / 2), y: round(y - footPad)))
    }

    func show() { panel.orderFrontRegardless() }
    func close() { panel.orderOut(nil); panel.close() }

    func set(_ m: Mode, _ d: Double) { mode = m; t = 0; dur = d }

    func walk(to tx: CGFloat) {
        targetX = tx
        faceLeft = tx < x
        set(.walk, 99)
    }

    func clampX(_ v: CGFloat) -> CGFloat { min(max(v, area.minX + half), area.maxX - half) }

    func puff(_ text: String, _ color: NSColor, n: Int = 1, size: CGFloat = 18, life: Double = 1.4) {
        for _ in 0..<n {
            bits.append(Bit(text: text, color: color,
                            x: CGFloat.random(in: -20...20), y: CGFloat.random(in: -10...4),
                            vx: CGFloat.random(in: -12...12), vy: CGFloat.random(in: 30...55),
                            life: life + Double.random(in: 0...0.4), size: size))
        }
    }

    func hearts() { puff("♥", NSColor(red: 1, green: 0.33, blue: 0.55, alpha: 1), n: 3, size: 20) }

    // what to do next, when the last thing is finished
    func decide() {
        if leaving { leave(); return }
        if !isHome && stay <= 0 { leave(); return }
        let r = Double.random(in: 0..<1)
        if r < 0.42 {
            let dist = CGFloat.random(in: 80...420) * (Bool.random() ? 1 : -1)
            var tx = clampX(x + dist)
            if abs(tx - x) < 30 { tx = clampX(x - dist) }
            walk(to: tx)
        } else if r < 0.56 { set(.idle, .random(in: 2...5))
        } else if r < 0.64 { set(.think, .random(in: 1.5...3))
        } else if r < 0.74 { set(.sit, .random(in: 4...9))
        } else if r < 0.82 { set(.sleep, .random(in: 10...25))
        } else if r < 0.89 { wave()
        } else if r < 0.95 { hop()
        } else { set(.punch, 0.45) }
    }

    func wave() { set(.wave, 1.6); hearts() }
    func hop() { set(.hop, 9); vy = 620; vx = faceLeft ? -60 : 60 }

    func leave() {
        leaving = true
        let goLeft = x - area.minX < area.maxX - x
        targetX = goLeft ? area.minX - half * 2 - 20 : area.maxX + half * 2 + 20
        faceLeft = goLeft
        set(.walk, 999)
    }

    // MARK: mouse
    func mouseDown() {
        pressed = true
        let m = NSEvent.mouseLocation
        downAt = m; lastM = m; lastMT = ProcessInfo.processInfo.systemUptime
        grabDX = m.x - x; grabDY = m.y - y
        dragging = false; mvx = 0; mvy = 0
    }

    func mouseDragged() {
        let m = NSEvent.mouseLocation
        if !dragging && hypot(m.x - downAt.x, m.y - downAt.y) > 4 {
            dragging = true
            entering = false
            panel.alphaValue = 1
            set(.held, 999)
            puff("!", .systemOrange, size: 22, life: 0.8)
        }
        guard dragging else { return }
        let now = ProcessInfo.processInfo.systemUptime
        let dt = CGFloat(max(0.001, now - lastMT))
        mvx = mvx * 0.5 + (m.x - lastM.x) / dt * 0.5
        mvy = mvy * 0.5 + (m.y - lastM.y) / dt * 0.5
        lastM = m; lastMT = now
        x = m.x - grabDX; y = m.y - grabDY
        if let s = screen(at: NSPoint(x: x, y: y + 1)) { scr = s }
        place()
    }

    func mouseUp() {
        pressed = false
        if dragging {
            dragging = false
            vx = max(-1500, min(1500, mvx)); vy = max(-1500, min(1500, mvy))
            set(.fall, 99)
        } else if mode == .sleep || mode == .sit {
            puff("!", .systemOrange, size: 24, life: 0.9)
            set(.idle, 1.2)
        } else if !busy || mode == .wave {
            wave()
        }
    }

    // MARK: every frame
    func tick(_ dt: Double) {
        let before = frameName
        t += dt
        let d = CGFloat(dt)
        if !isHome && !leaving { stay -= dt }

        switch mode {
        case .held:
            break
        case .fall, .hop:
            vy -= GRAVITY * d
            x += vx * d; y += vy * d
            vx *= pow(0.6, d)
            if x < area.minX + half { x = area.minX + half; vx = abs(vx) * 0.5 }
            if x > area.maxX - half { x = area.maxX - half; vx = -abs(vx) * 0.5 }
            let top = area.maxY - bodyRect().height
            if y > top { y = top; vy = min(vy, 0) }
            if y <= ground {
                y = ground
                if mode == .fall && vy < -1300 {
                    set(.dizzy, 2.4)
                    puff("✦", .systemYellow, n: 3, size: 16)
                } else {
                    set(.land, mode == .hop ? 0.15 : 0.3)
                }
                vx = 0; vy = 0
            }
        case .walk:
            let speed: CGFloat = 52 * scale / (BASE_H / f.walkPx)
            let step = speed * d
            if abs(targetX - x) <= step {
                x = targetX
                if leaving { gone = true; return }
                entering = false
                panel.alphaValue = 1
                set(.idle, .random(in: 1...3))
            } else {
                x += targetX > x ? step : -step
            }
            if leaving || entering {
                // fade at the screen edge
                let out = max(area.minX - (x - half), (x + half) - area.maxX)
                panel.alphaValue = max(0, min(1, 1 - out / (half * 2)))
            }
        default:
            if t >= dur {
                if mode == .dizzy { set(.land, 0.4) } else { decide() }
            }
        }

        // drifting off the floor (Dock moved, screen changed): fall back down
        if ![.held, .fall, .hop].contains(mode) && !pressed {
            if let s = screen(at: NSPoint(x: x, y: y + 1)), !leaving, !entering { scr = s }
            if y > ground + 1 { set(.fall, 99); vx = 0; vy = 0 }
            if y < ground { y = ground }
        }

        if mode == .sleep && Int((t - dt) / 1.1) != Int(t / 1.1) {
            bits.append(Bit(text: "z", color: NSColor(white: 0.25, alpha: 1), x: faceLeft ? -14 : 14, y: -6,
                            vx: faceLeft ? -8 : 8, vy: 22, life: 2.2, size: 13 + CGFloat.random(in: 0...6)))
        }

        var moved = false
        for i in bits.indices {
            bits[i].age += dt
            bits[i].x += bits[i].vx * d
            bits[i].y += bits[i].vy * d
            moved = true
        }
        bits.removeAll { $0.age >= $0.life }

        place()
        if moved || frameName != before || mode == .walk { view.needsDisplay = true }
    }
}

// MARK: - The app

final class App: NSObject, NSApplicationDelegate {
    var egg: Pet!
    var visitor: Pet?
    var nextVisit: Double = 0
    var greetCd: Double = 8
    var item: NSStatusItem!
    var last = ProcessInfo.processInfo.systemUptime
    let ud = UserDefaults.standard

    var userSize: CGFloat { CGFloat(ud.object(forKey: "size") as? Double ?? 1.0) }
    var visitsOn: Bool { ud.object(forKey: "visits") as? Bool ?? true }

    func applicationDidFinishLaunching(_ n: Notification) {
        loadArt()
        guard let home = FIGHTERS[HOME], let s = NSScreen.main else {
            let a = NSAlert(); a.messageText = "Desk Moe couldn't find its art. Re-run build.sh."; a.runModal()
            NSApp.terminate(nil); return
        }
        egg = Pet(home, home: true, userSize: userSize, on: s)
        egg.x = s.visibleFrame.midX
        egg.y = s.visibleFrame.maxY - 160      // drops in from the top
        egg.set(.fall, 99)
        egg.show()
        scheduleVisit(first: true)
        buildMenu()

        let timer = Timer(timeInterval: 1.0 / 30, repeats: true) { [weak self] _ in self?.tick() }
        RunLoop.main.add(timer, forMode: .common)
    }

    func scheduleVisit(first: Bool = false) {
        nextVisit = FAST ? 2 : (first ? .random(in: 120...360) : .random(in: 420...1200))
    }

    func callFriend() {
        guard visitor == nil else { return }
        let others = FIGHTERS.keys.filter { $0 != HOME }
        guard let k = others.randomElement(), let f = FIGHTERS[k] else { return }
        let s = egg.scr
        let v = Pet(f, home: false, userSize: userSize, on: s)
        let fromLeft = egg.x < s.visibleFrame.midX   // the near side, so they meet soon
        v.x = fromLeft ? s.visibleFrame.minX - v.half * 2 : s.visibleFrame.maxX + v.half * 2
        v.y = s.visibleFrame.minY
        v.stay = .random(in: 90...240)
        v.entering = true
        v.panel.alphaValue = 0
        // walk over to say hi to Egg
        let side: CGFloat = fromLeft ? -1 : 1
        v.walk(to: v.clampX(egg.x + side * (egg.half + v.half + 30)))
        v.entering = true
        v.show()
        visitor = v
        updateMenu()
    }

    func tick() {
        let now = ProcessInfo.processInfo.systemUptime
        let dt = min(0.1, now - last)
        last = now
        egg.tick(dt)
        if let v = visitor {
            v.tick(dt)
            if v.gone {
                v.close(); visitor = nil
                scheduleVisit(); updateMenu()
            }
        } else if visitsOn {
            nextVisit -= dt
            if nextVisit <= 0 { callFriend() }
        }

        // say hi when they're close
        greetCd -= dt
        if let v = visitor, greetCd <= 0, !egg.busy, !v.busy, abs(v.x - egg.x) < 260, egg.mode != .sleep {
            egg.faceLeft = v.x < egg.x
            v.faceLeft = egg.x < v.x
            egg.wave(); v.wave()
            greetCd = .random(in: 25...50)
        }
    }

    // MARK: menu bar
    var friendItem: NSMenuItem!

    func buildMenu() {
        item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        if let b = item.button {
            if let im = FIGHTERS[HOME]?.frames["idle_01"]?.copy() as? NSImage {
                let h: CGFloat = 18
                im.size = NSSize(width: im.size.width * h / im.size.height, height: h)
                b.image = im
            } else { b.title = "🥚" }
        }
        let m = NSMenu()
        m.addItem(withTitle: "Desk Moe: \(FIGHTERS[HOME]!.display)", action: nil, keyEquivalent: "")
        m.addItem(.separator())
        m.addItem(withTitle: "Wave hello", action: #selector(waveNow), keyEquivalent: "").target = self
        m.addItem(withTitle: "Bring back to the screen", action: #selector(comeHere), keyEquivalent: "").target = self
        friendItem = m.addItem(withTitle: "Call a friend over", action: #selector(friendNow), keyEquivalent: "")
        friendItem.target = self
        let v = m.addItem(withTitle: "Friends drop by sometimes", action: #selector(toggleVisits), keyEquivalent: "")
        v.target = self; v.tag = 1
        let sizeMenu = NSMenu()
        for (i, s) in SIZES.enumerated() {
            let it = sizeMenu.addItem(withTitle: s.0, action: #selector(pickSize(_:)), keyEquivalent: "")
            it.target = self; it.tag = 100 + i
        }
        let sz = m.addItem(withTitle: "Size", action: nil, keyEquivalent: "")
        m.setSubmenu(sizeMenu, for: sz)
        m.addItem(.separator())
        let login = m.addItem(withTitle: "Open when the Mac starts", action: #selector(toggleLogin), keyEquivalent: "")
        login.target = self; login.tag = 2
        m.addItem(.separator())
        m.addItem(withTitle: "Quit Desk Moe", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        item.menu = m
        updateMenu()
    }

    func updateMenu() {
        guard let m = item?.menu else { return }
        m.item(withTag: 1)?.state = visitsOn ? .on : .off
        m.item(withTag: 2)?.state = SMAppService.mainApp.status == .enabled ? .on : .off
        for (i, s) in SIZES.enumerated() { m.item(withTag: 100 + i)?.markSize(s.1) }
        if let v = visitor { friendItem.title = "\(v.f.display) is visiting"; friendItem.isEnabled = false }
        else { friendItem.title = "Call a friend over"; friendItem.isEnabled = true }
    }

    @objc func waveNow() { if !egg.busy { egg.wave() } }
    @objc func friendNow() { callFriend() }
    @objc func comeHere() {
        guard let s = NSScreen.main else { return }
        egg.scr = s
        egg.x = s.visibleFrame.midX; egg.y = s.visibleFrame.maxY - egg.bodyRect().height - 10
        egg.vx = 0; egg.vy = 0
        egg.set(.fall, 99)
    }
    @objc func toggleVisits() {
        ud.set(!visitsOn, forKey: "visits")
        if visitsOn { scheduleVisit(first: true) }
        updateMenu()
    }
    @objc func pickSize(_ sender: NSMenuItem) {
        let u = SIZES[sender.tag - 100].1
        ud.set(Double(u), forKey: "size")
        egg.setUserSize(u); visitor?.setUserSize(u)
        updateMenu()
    }
    @objc func toggleLogin() {
        do {
            if SMAppService.mainApp.status == .enabled { try SMAppService.mainApp.unregister() }
            else { try SMAppService.mainApp.register() }
        } catch {
            let a = NSAlert(); a.messageText = "Couldn't change that: \(error.localizedDescription)"; a.runModal()
        }
        updateMenu()
    }
}

extension NSMenuItem {
    func markSize(_ size: CGFloat) {
        let cur = CGFloat(UserDefaults.standard.object(forKey: "size") as? Double ?? 1.0)
        state = abs(cur - size) < 0.01 ? .on : .off
    }
}

let app = NSApplication.shared
let delegate = App()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
