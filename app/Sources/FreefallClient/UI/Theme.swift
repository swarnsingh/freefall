import AppKit
import SwiftUI

/// The one design system. Every colour, font, size, corner, spring and timing
/// of every page and of the overlay is set here and nowhere else: change it
/// here and everything follows. `DesignSystemTests` fails when a page sets its
/// own. The controls built from it are in FreefallApp/Controls.swift.
public enum Theme {
    /// One colour in light and in dark. Hex, so the contrast test checks the
    /// exact values drawn.
    public struct Pair: Equatable, Sendable {
        public let light: UInt32, dark: UInt32
        public init(light: UInt32, dark: UInt32) { (self.light, self.dark) = (light, dark) }
        var color: Color { Theme.dynamic(light, dark) }
    }

    /// Light/dark colour from two hex values (alpha optional).
    static func dynamic(_ light: UInt32, _ dark: UInt32, la: CGFloat = 1, da: CGFloat = 1) -> Color {
        Color(nsColor: NSColor(name: nil) { app in
            let isDark = app.bestMatch(from: [.darkAqua, .vibrantDark, .accessibilityHighContrastDarkAqua]) != nil
            return isDark ? NSColor(hex: dark, alpha: da) : NSColor(hex: light, alpha: la)
        })
    }

    public enum Hex {
        // Text
        public static let ink = Pair(light: 0x14161B, dark: 0xF3F4F7)
        public static let ink2 = Pair(light: 0x565C68, dark: 0xA9AFBB)
        public static let ink3 = Pair(light: 0x656B77, dark: 0x989EAA)
        // What it is written on
        public static let surface = Pair(light: 0xFFFFFF, dark: 0x181A20)
        public static let sunken = Pair(light: 0xF4F5F7, dark: 0x101217)
        public static let raised = Pair(light: 0xFFFFFF, dark: 0x262932)
        /// Behind the chosen row or card.
        public static let tint = Pair(light: 0xF9EEE9, dark: 0x41231B)
        /// The dark pill beside a subject, the same in light and dark.
        public static let pill = Pair(light: 0x14161B, dark: 0x101217)
        public static let onPill = Pair(light: 0xFFFFFF, dark: 0xF3F4F7)
        public static let onPill2 = Pair(light: 0xB4B9C4, dark: 0xA9AFBB)
        // Accent
        public static let action = Pair(light: 0xC2410C, dark: 0xC2410C)
        public static let onAction = Pair(light: 0xFFFFFF, dark: 0xFFFFFF)
        public static let accentText = Pair(light: 0xB53A08, dark: 0xFF8A5C)
        // What happened
        public static let ok = Pair(light: 0x137A4B, dark: 0x4FD39A)
        public static let warn = Pair(light: 0x8F5600, dark: 0xFFC04D)
        public static let bad = Pair(light: 0xC62046, dark: 0xFF7D97)
        static let runningDot: UInt32 = 0xFF6233
        // Lines
        public static let line = Pair(light: 0xE1E4E9, dark: 0x2D313B)
        public static let lineStrong = Pair(light: 0xC6CAD2, dark: 0x454A57)
        /// The sky behind the setup title: day in light mode, dusk in dark.
        public static let skyLight: [UInt32] = [0xA9C6F2, 0xD3DCEF, 0xF8D9C2, 0xF6BE9E]
        public static let skyDark: [UInt32] = [0x121A33, 0x1E2747, 0x3B2E4A, 0x5A3542]

        /// Every text colour with everything it is drawn on.
        public static let textPairs: [(name: String, text: Pair, on: Pair)] = {
            let texts: [(String, Pair)] = [("ink", ink), ("ink2", ink2), ("ink3", ink3), ("accentText", accentText),
                                           ("ok", ok), ("warn", warn), ("bad", bad)]
            let grounds: [(String, Pair)] = [("surface", surface), ("sunken", sunken), ("raised", raised)]
            var out = texts.flatMap { t in grounds.map { (name: "\(t.0) on \($0.0)", text: t.1, on: $0.1) } }
            out += [("ink on tint", ink, tint), ("ink2 on tint", ink2, tint), ("accentText on tint", accentText, tint),
                    ("onAction on action", onAction, action), ("onPill on pill", onPill, pill), ("onPill2 on pill", onPill2, pill)]
            return out
        }()
    }

    public enum Palette {
        public static let ink = Hex.ink.color, ink2 = Hex.ink2.color, ink3 = Hex.ink3.color
        public static let surface = Hex.surface.color, surfaceSunken = Hex.sunken.color, raised = Hex.raised.color
        public static let tint = Hex.tint.color
        public static let pill = Hex.pill.color, onPill = Hex.onPill.color, onPill2 = Hex.onPill2.color
        public static let action = Hex.action.color, onAction = Hex.onAction.color, accentText = Hex.accentText.color
        public static let landed = Hex.ok.color, hold = Hex.warn.color, cutaway = Hex.bad.color
        public static let hairline = Hex.line.color, hairlineStrong = Hex.lineStrong.color
        public static let materialTint = dynamic(0xFFFFFF, 0x1E2028, la: 0.72, da: 0.78)
        // The orb and what is drawn on the screen: brighter, never text.
        public static let canopy = dynamic(0xFF6233, 0xFF7246)
        public static let canopyHi = dynamic(0xFF7A45, 0xFF9C73)
        public static let canopyDeep = dynamic(0xC2410C, 0xE34A1C)
        public static let canopySoft = dynamic(0xFF6233, 0xFF7246, la: 0.12, da: 0.16)
        public static let sky = dynamic(0x5E9BFF, 0x7EAFFF)
        public static let holdBright = dynamic(0xF2A600, 0xFFBB2E)
        public static let holdDeep = dynamic(0xD48A00, 0xE8A010)
        public static let stratos = Color(nsColor: NSColor(hex: 0x0E1222))
        public static let shadow = Color.black
        public static let knob = Color.white
        /// Words and signs drawn on a coloured mark on the screen.
        public static let onMark = Color.white
        /// The menu bar's running dot.
        public static let runningDot = NSColor(hex: Hex.runningDot)
        public static let menuBarInk = NSColor.black
    }

    /// A colour the task itself chose for a drawing.
    static func drawn(r: Double, g: Double, b: Double, a: Double) -> Color { Color(.sRGB, red: r, green: g, blue: b, opacity: a) }

    /// Pictures of windows in the setup art: paper, the same in light and dark.
    public enum Art {
        static func fixed(_ hex: UInt32) -> Color { Color(nsColor: NSColor(hex: hex)) }
        public static let paper = fixed(Hex.surface.light), sunken = fixed(Hex.sunken.light)
        public static let ink = fixed(Hex.ink.light), ink2 = fixed(Hex.ink2.light), line = fixed(Hex.lineStrong.light)
        public static let action = fixed(Hex.action.light), ok = fixed(Hex.ok.light)
        public static let windowButtons = [fixed(0xFF5F57), fixed(0xFEBC2E), fixed(0x28C840)]
    }

    public enum Gradient {
        public static func colors(for s: BuddyState) -> [Color] {
            switch s {
            case .waiting, .paused: return [Palette.holdBright.opacity(0.85), Palette.holdBright, Palette.holdDeep]
            case .error: return [Palette.cutaway.opacity(0.85), Palette.cutaway, Palette.cutaway]
            default: return [Palette.canopyHi, Palette.canopy, Palette.canopyDeep]
            }
        }
        public static func body(for s: BuddyState) -> LinearGradient {
            LinearGradient(colors: colors(for: s), startPoint: .topLeading, endPoint: .bottomTrailing)
        }
        public static func sky(_ scheme: ColorScheme) -> LinearGradient {
            LinearGradient(colors: (scheme == .dark ? Hex.skyDark : Hex.skyLight).map { Color(nsColor: NSColor(hex: $0)) },
                           startPoint: .top, endPoint: .bottom)
        }
    }

    public enum Typography {
        /// The font of the whole app. nil is San Francisco, the system font.
        public static let family: String? = nil
        /// 1 is the normal size of every text.
        public static let scale: CGFloat = 1

        static func font(_ size: CGFloat, _ weight: Font.Weight = .regular, mono: Bool = false) -> Font {
            let s = size * scale
            if let family, !mono { return .custom(family, size: s).weight(weight) }
            return .system(size: s, weight: weight, design: mono ? .monospaced : .default)
        }

        /// The same font for AppKit, where a drawing has to measure its text.
        static func measured(_ size: CGFloat, _ weight: NSFont.Weight = .regular) -> NSFont {
            let system = NSFont.systemFont(ofSize: size * scale, weight: weight)
            guard let family else { return system }
            let d = NSFontDescriptor(fontAttributes: [.family: family, .traits: [NSFontDescriptor.TraitKey.weight: weight]])
            return NSFont(descriptor: d, size: size * scale) ?? system
        }
        static let drawnLabel = measured(12.5, .semibold), drawnText = measured(15, .semibold), drawnCard = measured(12.5)
        static let drawnBody = measured(13.5)

        public static let display = font(26, .bold)
        public static let heading = font(20, .bold)
        public static let title = font(16, .semibold)
        public static let headline = font(13.5, .semibold)
        public static let body = font(13.5)
        public static let bubble = font(14, .medium)
        public static let label = font(12.5, .semibold)
        public static let callout = font(12.5)
        public static let caption = font(11.5, .medium)
        public static let mono = font(11.5, mono: true)
        public static let monoStrong = font(11.5, .semibold, mono: true)
        /// A number or a letter inside a round mark: sized to the mark.
        public static func mark(_ size: CGFloat) -> Font { .system(size: size, weight: .bold, design: .rounded) }
        /// A symbol in a button or a row: sized to its box, not to the text.
        public static func icon(_ size: CGFloat, _ weight: Font.Weight = .semibold) -> Font { .system(size: size, weight: weight) }
    }

    public enum Radius {
        /// The one corner size; the others follow it.
        public static let base: CGFloat = 10
        public static let small = base * 0.7, large = base * 1.6
        public static let button = base, field = base, card = large, popover = large, bubble = large, window = large
        public static let segment = small, keycap = small
        /// The bar under the orb: round ends at its one-line height.
        public static let pill: CGFloat = 24
        /// Bars in a chart.
        public static let bar: CGFloat = 2
    }

    public enum Size {
        /// Height of a button, a field and a drop-down; `small` inside a dense row.
        public static let control: CGFloat = 34, controlSmall: CGFloat = 28
    }

    /// How easy a text colour is to read on another (WCAG 2; 4.5 is AA).
    public enum Contrast {
        static func luminance(_ hex: UInt32) -> Double {
            func ch(_ v: UInt32) -> Double {
                let c = Double(v) / 255
                return c <= 0.03928 ? c / 12.92 : pow((c + 0.055) / 1.055, 2.4)
            }
            return 0.2126 * ch((hex >> 16) & 0xFF) + 0.7152 * ch((hex >> 8) & 0xFF) + 0.0722 * ch(hex & 0xFF)
        }

        public static func ratio(_ a: UInt32, _ b: UInt32) -> Double {
            let la = luminance(a), lb = luminance(b)
            return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)
        }
    }

    public enum Space {
        public static let s4: CGFloat = 4, s6: CGFloat = 6, s8: CGFloat = 8, s12: CGFloat = 12
        public static let s16: CGFloat = 16, s20: CGFloat = 20, s24: CGFloat = 24, s32: CGFloat = 32
        public static let popoverPadding: CGFloat = 14
    }

    public enum Motion {
        public static var reduce: Bool { NSWorkspace.shared.accessibilityDisplayShouldReduceMotion }
        static func spring(_ r: Double, _ d: Double) -> Animation {
            reduce ? .easeOut(duration: 0.2) : .spring(response: r, dampingFraction: d)
        }
        public static var snappy: Animation { spring(0.28, 0.82) }
        public static var buddy: Animation { spring(0.42, 0.72) }
        public static var soft: Animation { spring(0.55, 0.90) }
        public static var pop: Animation { spring(0.32, 0.60) }
    }

    public enum Duration {
        public static let micro = 0.12, fast = 0.18, base = 0.24, slow = 0.40
    }

    public enum Buddy {
        public static let size: CGFloat = 28
        public static let tip = CGPoint(x: 3, y: 3)
        public static let tipToCenter = CGSize(width: 13, height: 13)
        public static let restOffset = CGSize(width: 24, height: 20)
        public static let breathPeriod: Double = 3.6
        public static func flightDuration(_ d: CGFloat) -> Double { min(max(Double(d) / 900, 0.55), 1.2) / speed.factor }

        /// How fast the companion glides to a target (Settings > Drawings).
        public enum Speed: String, CaseIterable, Sendable {
            case slow, normal, fast
            public var factor: Double { self == .slow ? 0.65 : self == .fast ? 1.6 : 1 }
        }
        nonisolated(unsafe) public static var speed: Speed = .normal
        public static func arcLift(_ d: CGFloat) -> CGFloat { min(d * 0.22, 110) }
        public static let trailSamples = 12
        public static let trailStep: Double = 0.022
        public static let maxTilt: Double = 40
        public static let pillGap: CGFloat = 22
    }

    public enum Accessibility {
        public static var increaseContrast: Bool { NSWorkspace.shared.accessibilityDisplayShouldIncreaseContrast }
        public static var reduceTransparency: Bool { NSWorkspace.shared.accessibilityDisplayShouldReduceTransparency }
    }
}

/// What the Drop shows. One mapping from protocol labels, in one place.
public enum BuddyState: String, CaseIterable, Sendable {
    case idle, listening, thinking, working, waiting, paused, error, done

    public init(label: String) {
        switch label {
        case "Listening": self = .listening
        case "Thinking": self = .thinking
        case "Working": self = .working
        case "Paused": self = .paused
        case "Waiting for you": self = .waiting
        default: self = .idle
        }
    }

    public var word: String {
        switch self {
        case .idle: return ""
        case .listening: return "Listening"
        case .thinking: return "Thinking"
        case .working: return "Working"
        case .waiting: return "Waiting for you"
        case .paused: return "Paused"
        case .error: return "Error"
        case .done: return "Done"
        }
    }

    public var dot: Color {
        switch self {
        case .waiting, .paused: return Theme.Palette.hold
        case .error: return Theme.Palette.cutaway
        case .done: return Theme.Palette.landed
        default: return Theme.Palette.canopy
        }
    }
}

extension NSColor {
    convenience init(hex: UInt32, alpha: CGFloat = 1) {
        self.init(srgbRed: CGFloat((hex >> 16) & 0xFF) / 255, green: CGFloat((hex >> 8) & 0xFF) / 255,
                  blue: CGFloat(hex & 0xFF) / 255, alpha: alpha)
    }
}

/// Material that honours Reduce Transparency and Increase Contrast.
public struct FloatingSurface<S: Shape>: ViewModifier {
    let shape: S
    let material: Material
    public func body(content: Content) -> some View {
        let solid = Theme.Accessibility.reduceTransparency || Theme.Accessibility.increaseContrast
            || ProcessInfo.processInfo.environment["FREEFALL_SOLID"] == "1"
        content
            .background {
                if solid {
                    shape.fill(Theme.Palette.surface)
                } else {
                    shape.fill(material).overlay(shape.fill(Theme.Palette.materialTint))
                }
            }
            .overlay(shape.stroke(Theme.Accessibility.increaseContrast ? Theme.Palette.ink.opacity(0.35) : Theme.Palette.hairline,
                                  lineWidth: Theme.Accessibility.increaseContrast ? 1 : 0.5))
            .shadow(color: .black.opacity(0.16), radius: 9, y: 6)
            .shadow(color: .black.opacity(0.10), radius: 1, y: 1)
    }
}

extension View {
    public func floatingSurface<S: Shape>(_ shape: S, material: Material = .ultraThinMaterial) -> some View {
        modifier(FloatingSurface(shape: shape, material: material))
    }
}
