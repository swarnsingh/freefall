import AppKit
import SwiftUI

/// The small window that holds the orb, its label and the bar. It takes the
/// keyboard without making Freefall the active app, so the app the user was in
/// stays in front. Like the overlay it is left out of what the model sees, it
/// ignores input Freefall posted itself, and clicks Freefall makes for a job
/// can never land on it (OwnWindows: it is an ordinary, blocking window).
public final class OrbPanel: NSPanel {
    public init() {
        super.init(contentRect: NSRect(x: 0, y: 0, width: 80, height: 80), styleMask: [.borderless, .nonactivatingPanel],
                   backing: .buffered, defer: false)
        level = .statusBar
        isOpaque = false
        backgroundColor = .clear
        hasShadow = false
        isReleasedWhenClosed = false
        hidesOnDeactivate = false
        becomesKeyOnlyIfNeeded = true
        collectionBehavior = [.canJoinAllSpaces, .stationary, .fullScreenAuxiliary, .ignoresCycle]
        sharingType = .none
        title = "Freefall"
        setAccessibilityLabel("Freefall")
        OwnWindows.set(windowNumber, ignoresMouseEvents: false)
    }

    /// Hears every key first; true = used up.
    public var onKey: ((NSEvent) -> Bool)?

    public override var canBecomeKey: Bool { true }
    public override var canBecomeMain: Bool { false }

    /// An agent's own typing or click can never write in the bar, press Stop
    /// or answer a question here.
    public override func sendEvent(_ event: NSEvent) {
        if OverlayPanel.dropsInjected(event.type, event.cgEvent) { return }
        if event.type == .keyDown, onKey?(event) == true { return }
        super.sendEvent(event)
    }
}

/// The orb: the Drop, tip up. Moves only while it listens or works, and not
/// at all with Reduce Motion.
public struct OrbView: View {
    public let state: BuddyState
    public var level: Double
    public var size: CGFloat
    @ViewState private var beat = false

    public init(state: BuddyState, level: Double = 0, size: CGFloat = 44) {
        self.state = state
        self.level = level
        self.size = size
    }

    var moves: Bool { (state == .thinking || state == .working) && !Theme.Motion.reduce }

    public var body: some View {
        ZStack {
            if state == .listening {
                Circle().stroke(Theme.Palette.canopyHi, lineWidth: 2)
                    .scaleEffect(Theme.Motion.reduce ? 1.05 : 0.9 + 0.35 * level).opacity(0.35 + 0.5 * level)
            }
            ZStack {
                DropShape().fill(Theme.Gradient.body(for: state))
                Ellipse().fill(Theme.Palette.onMark.opacity(0.4)).frame(width: size * 0.3, height: size * 0.2)
                    .rotationEffect(.degrees(-45)).offset(x: -size * 0.05, y: -size * 0.05)
                DropShape().stroke(Theme.Palette.onMark.opacity(0.95), lineWidth: 1.6)
            }
            .frame(width: size, height: size)
            .rotationEffect(.degrees(45))
            .offset(y: size * 0.08)
            .scaleEffect(moves && beat ? 0.9 : 1)
            .shadow(color: Theme.Palette.canopyDeep.opacity(0.45), radius: 7, y: 4)
        }
        .frame(width: size + 12, height: size + 12)
        .contentShape(Circle())
        .onAppear { if moves { withAnimation(.easeInOut(duration: 0.8).repeatForever(autoreverses: true)) { beat = true } } }
        .id(moves)  // a fresh view per kind, so the beat stops when the work does
        .accessibilityHidden(true)
    }
}

/// Bars that follow the microphone; still ones while a job runs.
public struct LevelBars: View {
    let level: Double
    let active: Bool
    public init(level: Double, active: Bool) { 
        self.level = level
        self.active = active
    }
    static let shape: [CGFloat] = [0.5, 0.85, 1, 0.7, 0.45]
    public var body: some View {
        HStack(spacing: 2.5) {
            ForEach(Self.shape.indices, id: \.self) { i in
                Capsule().fill(Theme.Palette.action)
                    .frame(width: 3, height: 4 + 11 * Self.shape[i] * CGFloat(active ? max(0.15, level) : 0.45))
            }
        }
        .frame(height: 16)
        .accessibilityHidden(true)
    }
}

extension View {
    /// Freefall's words on the screen: dark with white text, the same in light
    /// and dark mode, so they stand apart from the app they are about.
    public func darkCard() -> some View {
        let shape = RoundedRectangle(cornerRadius: Theme.Radius.card, style: .continuous)
        return background(shape.fill(Theme.Palette.pill))
            .overlay(shape.stroke(Theme.Palette.onPill.opacity(0.16), lineWidth: 1))
            .shadow(color: Theme.Palette.shadow.opacity(0.28), radius: 14, y: 8)
            .environment(\.colorScheme, .dark)
    }
}
