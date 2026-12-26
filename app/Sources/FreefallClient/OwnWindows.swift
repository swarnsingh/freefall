import AppKit
import CoreGraphics
import Foundation

/// Freefall's own windows as the drive-mode click check sees them. AppKit
/// state lives on the main thread, but commands run on the input queue, and
/// `ClientSession.halt` waits on that queue from main, so the check cannot
/// ask main. The overlay publishes here instead and the check reads a copy.
public enum OwnWindows {
    private static let lock = NSLock()
    private static var clickThrough: Set<Int> = []
    private static var takingClicks: [String: [CGRect]] = [:]

    private static var panelHasKeyboard = false

    /// One of Freefall's floating panels (the bar, a card) holds the keyboard.
    /// It can while another app is in front, and every key then goes to it.
    static var hasKeyboard: Bool {
        lock.lock()
        defer { lock.unlock() }
        return panelHasKeyboard
    }

    /// Before Freefall posts a key: hand the keyboard back to the app in front.
    /// Real case, 23 Dec: "quit Calculator" was approved on the card, the card
    /// kept the keyboard, and Cmd+Q quit Freefall. A panel gives the keyboard
    /// up only when it leaves the screen, so it is taken off and put back at
    /// once. false: Freefall still has it, so nothing may be typed. Called on
    /// the input queue; Stop waits on that queue from the main thread, so this
    /// never waits long for main.
    static func giveBackKeyboard() -> Bool {
        let done = DispatchSemaphore(value: 0)
        let work = {
            _ = watching
            for w in NSApplication.shared.windows where w.isKeyWindow && isFloatingPanel(w) {
                w.orderOut(nil)
                w.orderFrontRegardless()
            }
            note()
            // In front with nothing but panels: a shortcut would reach Freefall's own menu.
            let shown = NSApplication.shared.windows.contains { $0.isVisible && !isFloatingPanel($0) && $0.canBecomeMain }
            if NSApplication.shared.isActive, !shown {
                NSApplication.shared.deactivate()
                if let pid = Apps.topWindowPID(excluding: getpid()) { NSRunningApplication(processIdentifier: pid)?.activate() }
            }
            done.signal()
        }
        if Thread.isMainThread { work() } else { DispatchQueue.main.async(execute: work) }
        guard done.wait(timeout: .now() + 0.3) == .success else { return false }
        usleep(80_000)  // the app in front takes it again; the bar may have grabbed it back
        return !hasKeyboard
    }

    static func isFloatingPanel(_ w: NSWindow) -> Bool { w is NSPanel && w.styleMask.contains(.nonactivatingPanel) }

    /// A shortcut Freefall posted is never for Freefall itself while only a
    /// panel of its own has the keyboard: it was meant for the app in front.
    static func ignores(_ event: CGEvent?, key: NSWindow?) -> Bool {
        guard InjectedInput.isOurs(event), event?.flags.contains(.maskCommand) == true else { return false }
        return key.map(isFloatingPanel) ?? true
    }

    private static func note() {
        let has = NSApplication.shared.windows.contains { $0.isKeyWindow && isFloatingPanel($0) }
        lock.lock()
        panelHasKeyboard = has
        lock.unlock()
    }

    /// Main thread, once: keep `hasKeyboard` right while a long text is typed.
    private static let watching: [Any] = {
        let names = [NSWindow.didBecomeKeyNotification, NSWindow.didResignKeyNotification]
        let seen: [Any] = names.map { NotificationCenter.default.addObserver(forName: $0, object: nil, queue: nil) { _ in note() } }
        let keys = NSEvent.addLocalMonitorForEvents(matching: .keyDown) { ignores($0.cgEvent, key: NSApplication.shared.keyWindow) ? nil : $0 }
        return seen + (keys.map { [$0] } ?? [])
    }()

    /// Record whether window `number` ignores mouse events right now.
    public static func set(_ number: Int, ignoresMouseEvents: Bool) {
        guard number > 0 else { return }
        lock.lock()
        defer { lock.unlock() }
        if ignoresMouseEvents { clickThrough.insert(number) } else { clickThrough.remove(number) }
    }

    /// Parts of click-through windows that still take clicks (Quartz global
    /// points), e.g. the overlay's pill, which turns mouse events on as soon
    /// as the pointer reaches it. Each `source` (the pill, the drawings)
    /// keeps its own list.
    public static func setTakingClicks(_ rects: [CGRect], source: String = "pill") {
        lock.lock()
        defer { lock.unlock() }
        takingClicks[source] = rects
    }

    public static func snapshot() -> (clickThrough: Set<Int>, takingClicks: [CGRect]) {
        lock.lock()
        defer { lock.unlock() }
        return (clickThrough, takingClicks.keys.sorted().flatMap { takingClicks[$0] ?? [] })
    }

    /// The drawing layer's windows and whether frames may show them
    /// (Settings > Drawings: "Let the model see its drawings"). Read by the
    /// capture filter.
    private static var drawWindows: [UInt32] = []
    private static var drawVisible = true

    public static func setDrawWindows(_ ids: [UInt32], visible: Bool) {
        lock.lock()
        defer { lock.unlock() }
        drawWindows = ids
        drawVisible = visible
    }

    public static func drawLayer() -> (ids: [UInt32], visible: Bool) {
        lock.lock()
        defer { lock.unlock() }
        return (drawWindows, drawVisible)
    }
}
