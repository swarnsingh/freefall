import FreefallClient
import FreefallCore
import SwiftUI

typealias P = Theme.Palette
typealias T = Theme.Typography

/// The Drop as a brand mark.
struct DropMark: View {
    var size: CGFloat = 16
    var body: some View {
        DropShape().fill(Theme.Gradient.body(for: .idle))
            .overlay(DropShape().stroke(P.knob.opacity(0.9), lineWidth: 1))
            .frame(width: size, height: size)
            .accessibilityHidden(true)
    }
}

/// A key on the keyboard. `large` where it is the subject of the page.
struct Keycap: View {
    let text: String
    var lit = false
    var large = false
    var body: some View {
        Text(text)
            .font(large ? T.title : T.monoStrong)
            .foregroundStyle(P.ink)
            .padding(.horizontal, large ? 12 : 7)
            .frame(minWidth: large ? 44 : 24, minHeight: large ? 40 : 24)
            .background(RoundedRectangle(cornerRadius: Theme.Radius.keycap).fill(P.raised))
            .overlay(RoundedRectangle(cornerRadius: Theme.Radius.keycap).stroke(lit ? P.action : P.hairlineStrong, lineWidth: lit ? 1.5 : 1))
    }
}

/// How to work: Dry-run, Background, Drive or Guide.
struct ModeSegments: View {
    @Binding var mode: InputMode
    var driveAllowed: Bool
    var body: some View {
        Segments(label: "Mode", options: InputMode.allCases.map { ($0, $0.title) }, selection: $mode,
                 blocked: driveAllowed ? [] : [.drive],
                 help: { $0 == .drive && !driveAllowed ? "Turn on Allow Drive mode in Settings first" : $0.note })
    }
}

extension InputMode {
    var title: String {
        switch self {
        case .dryRun: return "Dry-run"
        case .background: return "Background"
        case .drive: return "Drive"
        case .guide: return "Guide"
        }
    }
    var note: String {
        switch self {
        case .dryRun: return "Shows what it would do. Nothing is clicked."
        case .background: return "Acts in your apps while you keep working. Your pointer stays put."
        case .drive: return "Uses your real mouse and keyboard. Move to take over."
        case .guide: return "Explains, points and draws. You do the clicking; it never acts."
        }
    }
}

/// 16 pt status glyph for a step or task.
struct StepGlyph: View {
    let status: Step.Status
    var time: Double = 0
    var body: some View {
        ZStack {
            switch status {
            case .done:
                Circle().fill(P.canopySoft)
                Image(systemName: "checkmark").font(T.icon(7.5, .bold)).foregroundStyle(P.canopy)
            case .active:
                Circle().fill(P.canopySoft)
                Circle().fill(P.canopy).frame(width: 6, height: 6)
                    .opacity(Theme.Motion.reduce ? 1 : 0.5 + 0.5 * cos(time * 4))
            case .waiting:
                Circle().stroke(P.hold, lineWidth: 2).padding(2)
            case .todo:
                Circle().stroke(P.ink3, lineWidth: 1).padding(1.5)
            case .failed:
                Circle().fill(P.cutaway.opacity(0.14))
                Image(systemName: "xmark").font(T.icon(7, .bold)).foregroundStyle(P.cutaway)
            }
        }
        .frame(width: 16, height: 16)
        .accessibilityHidden(true)
    }
}

struct SectionHeader: View {
    let text: String
    var trailing: AnyView? = nil
    var body: some View {
        HStack {
            Text(text).font(T.caption).foregroundStyle(P.ink3)
            Spacer()
            trailing
        }
    }
}

// MARK: - Buttons

private struct ButtonBox: ViewModifier {
    @Environment(\.isEnabled) var enabled
    @Environment(\.controlSize) var size
    let fill: Color, text: Color, line: Color
    let pressed: Bool
    func body(content: Content) -> some View {
        let small = size == .small || size == .mini
        let shape = RoundedRectangle(cornerRadius: small ? Theme.Radius.small : Theme.Radius.button)
        content
            .font(small ? T.label : T.headline)
            .lineLimit(1)
            .foregroundStyle(text)
            .padding(.horizontal, small ? 10 : 14)
            .frame(minHeight: small ? Theme.Size.controlSmall : Theme.Size.control)
            .background(shape.fill(fill))
            .overlay(shape.stroke(line, lineWidth: 1))
            .opacity(enabled ? (pressed ? 0.8 : 1) : 0.45)
            .contentShape(shape)
    }
}

/// The one thing to do next. One on a page.
struct PrimaryButton: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.modifier(ButtonBox(fill: P.action, text: P.onAction, line: P.action, pressed: configuration.isPressed))
    }
}

struct SecondaryButton: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.modifier(ButtonBox(fill: P.raised, text: P.ink, line: P.hairlineStrong, pressed: configuration.isPressed))
    }
}

/// A quiet text button: Back, Skip, See all.
struct LinkButton: ButtonStyle {
    var color: Color = P.accentText
    @Environment(\.isEnabled) var enabled
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(T.label).foregroundStyle(color)
            .padding(.vertical, 6).padding(.horizontal, 4)
            .opacity(enabled ? (configuration.isPressed ? 0.6 : 1) : 0.45)
            .contentShape(Rectangle())
    }
}

// MARK: - Switches

/// Drawn here because the system switch greys out in inactive windows, which
/// reads as "off".
struct SwitchTrack: View {
    let isOn: Bool
    var body: some View {
        ZStack(alignment: isOn ? .trailing : .leading) {
            Capsule().fill(isOn ? P.action : P.hairlineStrong).frame(width: 38, height: 22)
            Circle().fill(P.knob).frame(width: 18, height: 18).padding(2).shadow(color: P.shadow.opacity(0.2), radius: 1, y: 0.5)
        }
        .animation(Theme.Motion.snappy, value: isOn)
    }
}

struct CanopySwitch: ToggleStyle {
    func makeBody(configuration: Configuration) -> some View {
        HStack(spacing: 14) {
            configuration.label
            Spacer(minLength: 8)
            Button { configuration.isOn.toggle() } label: { SwitchTrack(isOn: configuration.isOn) }
                .buttonStyle(.plain)
        }
        .accessibilityRepresentation {
            Toggle(isOn: configuration.$isOn) { configuration.label }
                .toggleStyle(.switch)
        }
    }
}

// MARK: - Pages of rows

/// The page behind Settings: a title, then cards, in one readable column that
/// stays centred when the window is stretched.
struct CardPage<Content: View>: View {
    let title: String
    @ViewBuilder var content: Content
    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                Text(title).font(T.title).foregroundStyle(P.ink).accessibilityAddTraits(.isHeader)
                content
            }
            .padding(.horizontal, 20).padding(.top, 14).padding(.bottom, 24)
            .frame(maxWidth: 760, alignment: .leading)
            .frame(maxWidth: .infinity)
        }
        .buttonStyle(SecondaryButton())
        .background(P.surface)
    }
}

/// One rounded card. Every view inside is a row, with a line between rows.
struct Card<Content: View>: View {
    var title: String?
    let content: Content
    init(_ title: String? = nil, @ViewBuilder content: () -> Content) {
        self.title = title
        self.content = content()
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            if let title {
                Text(title).font(T.label).foregroundStyle(P.ink2).padding(.leading, 2).accessibilityAddTraits(.isHeader)
            }
            _VariadicView.Tree(CardRows()) { content }
                .frame(maxWidth: .infinity)
                .background(RoundedRectangle(cornerRadius: Theme.Radius.card).fill(P.surface))
                .overlay(RoundedRectangle(cornerRadius: Theme.Radius.card).stroke(P.hairline, lineWidth: 1))
        }
    }
}

private struct CardRows: _VariadicView_MultiViewRoot {
    func body(children: _VariadicView.Children) -> some View {
        VStack(spacing: 0) {
            ForEach(children) { c in
                c.padding(.horizontal, 16).padding(.vertical, 11).frame(maxWidth: .infinity, minHeight: 50, alignment: .leading)
                if c.id != children.last?.id { Rectangle().fill(P.hairline).frame(height: 1) }
            }
        }
    }
}

/// The words of a row: a bold label and one small grey line.
struct RowLabel: View {
    let title: String
    var detail: String?
    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(title).font(T.headline).foregroundStyle(P.ink)
            if let detail { Text(detail).font(T.callout).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true) }
        }
    }
}

/// Label left, control right.
struct SettingRow<Control: View>: View {
    let title: String
    var detail: String?
    @ViewBuilder var control: Control
    var body: some View {
        HStack(spacing: 14) {
            RowLabel(title: title, detail: detail)
            Spacer(minLength: 8)
            control
        }
    }
}

struct ToggleRow: View {
    let title: String
    var detail: String?
    @Binding var isOn: Bool
    var body: some View {
        Toggle(isOn: $isOn) { RowLabel(title: title, detail: detail) }.toggleStyle(CanopySwitch())
            .accessibilityElement(children: .ignore)
            .voiceControl(title, hint: detail ?? "", value: isOn ? "On" : "Off")
            .accessibilityAddTraits(.isToggle)
            .accessibilityAction { isOn.toggle() }
    }
}

struct NoteRow: View {
    let text: String
    var color: Color = P.ink2
    init(_ text: String, color: Color = P.ink2) { (self.text, self.color) = (text, color) }
    var body: some View {
        Text(text).font(T.callout).foregroundStyle(color).fixedSize(horizontal: false, vertical: true).textSelection(.enabled)
    }
}

/// The one drop-down: the current choice in a box, a tick in the list.
struct DropDown<V: Hashable>: View {
    let label: String
    let options: [(value: V, title: String)]
    @Binding var selection: V
    var width: CGFloat = 220
    @Environment(\.isEnabled) private var enabled
    var body: some View {
        let now = options.first { $0.value == selection }?.title ?? "Choose"
        Menu {
            Picker(label, selection: $selection) {
                ForEach(options.indices, id: \.self) { i in Text(options[i].title).tag(options[i].value) }
            }
            .pickerStyle(.inline).labelsHidden()
        } label: {
            HStack(spacing: 8) {
                Text(now).font(T.body).foregroundStyle(P.ink).lineLimit(1).truncationMode(.middle)
                Spacer(minLength: 4)
                Image(systemName: "chevron.up.chevron.down").font(T.icon(10)).foregroundStyle(P.ink2)
            }
            .padding(.horizontal, 12)
            .frame(width: width, height: Theme.Size.control)
            .background(RoundedRectangle(cornerRadius: Theme.Radius.button).fill(P.raised))
            .overlay(RoundedRectangle(cornerRadius: Theme.Radius.button).stroke(P.hairlineStrong, lineWidth: 1))
            .contentShape(Rectangle())
        }
        .menuStyle(.button).buttonStyle(.plain).menuIndicator(.hidden).fixedSize()
        .opacity(enabled ? 1 : 0.45)
        .accessibilityRepresentation {
            Picker(label, selection: $selection) {
                ForEach(options.indices, id: \.self) { i in Text(options[i].title).tag(options[i].value) }
            }
            .pickerStyle(.menu).accessibilityLabel(label)
        }
    }
}

/// A text box with the same height and corners as the buttons.
struct FieldBox: ViewModifier {
    func body(content: Content) -> some View {
        content.textFieldStyle(.plain).font(T.body).foregroundStyle(P.ink)
            .padding(.horizontal, 12).frame(height: Theme.Size.control)
            .background(RoundedRectangle(cornerRadius: Theme.Radius.field).fill(P.raised))
            .overlay(RoundedRectangle(cornerRadius: Theme.Radius.field).stroke(P.hairlineStrong, lineWidth: 1))
    }
}

func formatDuration(_ s: Double) -> String {
    if s < 10 { return String(format: "%.1f s", s) }
    if s < 60 { return String(format: "%.0f s", s) }
    if s < 3600 { return String(format: "%.0f min", s / 60) }
    return String(format: "%.0f h", s / 3600)
}

// MARK: - VoiceOver

/// What the onboarding views gave VoiceOver while rendering. Tests turn it on,
/// render each screen and check that every control has a label and a hint.
@MainActor
enum VoiceOverLog {
    struct Entry: Equatable { let label: String; let hint: String?; let control: Bool }
    static var recording = false
    static var entries: [Entry] = []
}

extension View {
    /// A control: label and hint for VoiceOver (and the onboarding accessibility test).
    @MainActor
    func voiceControl(_ label: String, hint: String, value: String? = nil) -> some View {
        if VoiceOverLog.recording { VoiceOverLog.entries.append(.init(label: label, hint: hint, control: true)) }
        return accessibilityLabel(label).accessibilityHint(hint).accessibilityValue(value ?? "")
    }

    /// Something VoiceOver reads that is not a control (a heading, a status).
    @MainActor
    func voiceLabel(_ label: String) -> some View {
        if VoiceOverLog.recording { VoiceOverLog.entries.append(.init(label: label, hint: nil, control: false)) }
        return accessibilityLabel(label)
    }
}

// MARK: - Choices

/// A selectable card: icon, title, one line, and who gets the data. The
/// selected card has a thick border and a "Selected" tag, not colour alone.
struct ChoiceCard: View {
    let icon: String
    let title: String
    let line: String
    var footnote: String?
    let selected: Bool
    var enabled = true
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            VStack(alignment: .leading, spacing: 5) {
                HStack(spacing: 10) {
                    Image(systemName: icon).font(T.icon(15, .semibold))
                        .foregroundStyle(selected ? P.onAction : P.ink)
                        .frame(width: 30, height: 30)
                        .background(RoundedRectangle(cornerRadius: Theme.Radius.small).fill(selected ? P.action : P.surface))
                        .accessibilityHidden(true)
                    Text(title).font(T.title).foregroundStyle(P.ink)
                    Spacer(minLength: 4)
                    if selected {
                        Label("Selected", systemImage: "checkmark.circle.fill")
                            .font(T.label).foregroundStyle(P.accentText)
                            .labelStyle(.titleAndIcon)
                    }
                }
                Text(line).font(T.callout).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
                if let footnote {
                    Text(footnote).font(T.label).foregroundStyle(P.ink)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .padding(12)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            .background(RoundedRectangle(cornerRadius: Theme.Radius.card).fill(selected ? P.tint : P.surfaceSunken))
            .overlay(RoundedRectangle(cornerRadius: Theme.Radius.card).stroke(selected ? P.action : P.hairlineStrong, lineWidth: selected ? 2.5 : 1))
            .contentShape(RoundedRectangle(cornerRadius: Theme.Radius.card))
            .opacity(enabled ? 1 : 0.6)
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .ignore)
        .voiceControl(title, hint: [line, footnote].compactMap { $0 }.joined(separator: ". "),
                   value: selected ? "Selected" : "Not selected")
        .accessibilityAddTraits(selected ? [.isButton, .isSelected] : .isButton)
    }
}

/// A choice between two to four: the chosen one is raised, bold and said by
/// VoiceOver, never shown by colour alone.
struct Segments<V: Hashable>: View {
    let label: String
    let options: [(value: V, title: String)]
    @Binding var selection: V
    var enabled = true
    var blocked: Set<V> = []
    var help: ((V) -> String)?

    var body: some View {
        HStack(spacing: 2) {
            ForEach(options.indices, id: \.self) { i in
                let o = options[i]
                let on = o.value == selection
                let off = blocked.contains(o.value)
                Button { selection = o.value } label: {
                    Text(o.title).font(on ? T.label : T.callout)
                        .foregroundStyle(on ? P.ink : off ? P.ink3 : P.ink2)
                        .lineLimit(1).fixedSize()  // a long word takes the room it needs, never "Backgr…"
                        .padding(.horizontal, 8)
                        .frame(maxWidth: .infinity, minHeight: Theme.Size.controlSmall - 2)
                        .background {
                            if on {
                                RoundedRectangle(cornerRadius: Theme.Radius.segment).fill(P.raised)
                                    .shadow(color: P.shadow.opacity(0.12), radius: 1.5, y: 1)
                            }
                        }
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .disabled(off)
                .help(help?(o.value) ?? "")
                .voiceControl("\(label): \(o.title)", hint: help?(o.value) ?? "Choose \(o.title) for \(label.lowercased())",
                              value: on ? "Selected" : "Not selected")
                .accessibilityAddTraits(on ? [.isButton, .isSelected] : .isButton)
            }
        }
        .padding(3)
        .background(RoundedRectangle(cornerRadius: Theme.Radius.button).fill(P.surfaceSunken))
        .overlay(RoundedRectangle(cornerRadius: Theme.Radius.button).stroke(P.hairline, lineWidth: 1))
        .disabled(!enabled)
        .opacity(enabled ? 1 : 0.5)
        .animation(Theme.Motion.snappy, value: selection)
    }
}

/// On/off switch with the word next to it, never colour alone.
struct SwitchRow: View {
    let title: String
    var detail: String?
    @Binding var isOn: Bool
    var hint: String

    var body: some View {
        Button { isOn.toggle() } label: {
            HStack(alignment: .center, spacing: 12) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(title).font(T.headline).foregroundStyle(P.ink)
                    if let detail {
                        Text(detail).font(T.callout).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
                    }
                }
                Spacer(minLength: 8)
                Text(isOn ? "On" : "Off").font(T.label).foregroundStyle(P.ink2)
                SwitchTrack(isOn: isOn)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .ignore)
        .voiceControl(title, hint: hint, value: isOn ? "On" : "Off")
        .accessibilityAddTraits(.isButton)
    }
}

/// "On" with a check, or "Off" with an empty circle.
struct StatusTag: View {
    let on: Bool
    var onText = "On"
    var offText = "Off"
    var body: some View {
        HStack(spacing: 5) {
            Image(systemName: on ? "checkmark.circle.fill" : "circle").font(T.icon(13, .semibold))
            Text(on ? onText : offText).font(T.label)
        }
        .foregroundStyle(on ? P.landed : P.ink2)
        .padding(.horizontal, 10).frame(minHeight: 26)
        .background(Capsule().fill(P.surface))
        .overlay(Capsule(style: .circular).stroke(on ? P.landed : P.hairlineStrong, lineWidth: 1))
    }
}


// MARK: - On the screen

/// The round black Stop beside the orb.
struct StopButton: View {
    var action: () -> Void
    var body: some View {
        Button(action: action) {
            ZStack {
                Circle().fill(P.ink)
                RoundedRectangle(cornerRadius: Theme.Radius.bar).fill(P.surface).frame(width: 8, height: 8)
            }
            .frame(width: 24, height: 24)
            .contentShape(Circle())
        }
        .buttonStyle(.plain)
        .help("Stop (or press Esc twice)")
        .voiceControl("Stop", hint: "Stop what Freefall is doing")
    }
}

/// A button on a dark card: white when it is the main one. The ring shows
/// where the keyboard is.
struct CardButtonStyle: ButtonStyle {
    var strong = false
    var focused = false
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(T.label).foregroundStyle(strong ? P.pill : P.onPill).lineLimit(1)
            .padding(.horizontal, 14).frame(height: Theme.Size.control)
            .background(Capsule().fill(strong ? P.onPill : P.onPill.opacity(0.16)))
            .padding(4)
            .overlay(Capsule(style: .circular).strokeBorder(P.canopyHi, lineWidth: 2.5).opacity(focused ? 1 : 0))
            .opacity(configuration.isPressed ? 0.7 : 1)
            .contentShape(Capsule())
    }
}

/// A round button with only a symbol; its name is said and shown on hover.
struct IconButton: View {
    let icon: String
    let label: String
    var action: () -> Void
    @ViewState private var over = false
    var body: some View {
        Button(action: action) {
            Image(systemName: icon).font(T.icon(14)).foregroundStyle(over ? P.ink : P.ink2)
                .frame(width: 30, height: 30)
                .background(Circle().fill(over ? P.surfaceSunken : Color.clear))
                .contentShape(Circle())
        }
        .buttonStyle(.plain)
        .onHover { over = $0 }
        .help(label)
        .voiceControl(label, hint: label)
    }
}

extension View {
    /// White (dark in dark mode), round and lifted: the label and the bar.
    func floatingPill(_ shape: some Shape = Capsule()) -> some View {
        background(shape.fill(P.raised))
            .overlay(shape.stroke(P.hairline, lineWidth: 1))
            .shadow(color: P.shadow.opacity(0.18), radius: 9, y: 4)
    }
}
