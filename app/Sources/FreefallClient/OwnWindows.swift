import CoreGraphics
import AppKit
import Foundation

/// Freefall's own windows as the drive-mode click check sees them. AppKit
/// state lives on the main thread, but commands run on the input queue, and
/// `ClientSession.halt` waits on that queue from main, so the check cannot
/// ask main. The overlay publishes here instead and the check reads a copy.
public enum OwnWindows {
    private static let lock = NSLock()
    private static var clickThrough: Set<Int> = []
    private static var takingClicks: [String: [CGRect]] = [:]

    /// Hand the keyboard back to the app in front when one of Freefall's
    /// floating panels holds it. Such a panel takes the keyboard without making
    /// Freefall active, and keeps it until it leaves the screen, so it is taken
    /// off and put back at once. Called on the input queue. Stop waits on that queue
    /// from the main thread, so this never waits long for main.
    static func giveBackKeyboard() {
        let done = DispatchSemaphore(value: 0)
        var gave = false
        let work = {
            for w in (NSApp as NSApplication?)?.windows ?? [] where w.isKeyWindow && holdsKeyboard(w) {
                w.orderOut(nil)
                w.orderFrontRegardless()
                gave = true
            }
            done.signal()
        }
        if Thread.isMainThread { work() } else { DispatchQueue.main.async(execute: work) }
        if done.wait(timeout: .now() + 0.2) == .success, gave { usleep(80_000) }
    }

    static func holdsKeyboard(_ w: NSWindow) -> Bool { w is NSPanel && w.styleMask.contains(.nonactivatingPanel) }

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
