import AppKit
import FreefallClient
import FreefallCore
import SwiftUI

// Decorative art for the onboarding sky band.
// All of it is hidden from VoiceOver; every fact it shows is also in text.

private typealias Art = Theme.Art

/// White chip on the sky, with an optional selected ring and check.
private struct SkyChip: View {
    let text: String
    var icon: String?
    var on = false
    var body: some View {
        HStack(spacing: 6) {
            if let icon { Image(systemName: icon).font(T.icon(12, .semibold)) }
            Text(text).font(T.headline)
            if on { Image(systemName: "checkmark.circle.fill").font(T.icon(12, .bold)).foregroundStyle(Art.action) }
        }
        .foregroundStyle(Art.ink)
        .padding(.horizontal, 13).frame(height: 32)
        .background(Capsule().fill(Art.paper.opacity(on ? 1 : 0.88)))
        .overlay(Capsule().stroke(on ? Art.action : Color.clear, lineWidth: 2))
        .shadow(color: P.shadow.opacity(0.12), radius: 6, y: 3)
        .fixedSize()
    }
}

/// A small app window on the sky.
private struct MiniWindow<Content: View>: View {
    var width: CGFloat
    var height: CGFloat
    @ViewBuilder var content: Content
    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: 5) {
                ForEach(Art.windowButtons.indices, id: \.self) {
                    Circle().fill(Art.windowButtons[$0]).frame(width: 8, height: 8)
                }
            }
            .padding(.leading, 10).padding(.top, 9)
            content.frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        }
        .frame(width: width, height: height)
        .background(RoundedRectangle(cornerRadius: Theme.Radius.button).fill(Art.paper))
        .shadow(color: P.shadow.opacity(0.16), radius: 14, y: 8)
    }
}

private func lines(_ widths: [CGFloat]) -> some View {
    VStack(alignment: .leading, spacing: 7) {
        ForEach(widths.indices, id: \.self) { i in Capsule().fill(P.shadow.opacity(0.10)).frame(width: widths[i], height: 5) }
    }
}

struct ShareArt: View {
    let recipients: [String]
    let privateApp: String?
    var body: some View {
        HStack(spacing: 22) {
            ZStack {
                if privateApp != nil {
                    // Every other window is blacked out before anything is sent.
                    RoundedRectangle(cornerRadius: Theme.Radius.button).fill(P.shadow.opacity(0.82))
                        .frame(width: 150, height: 96).offset(x: -46, y: -18)
                    RoundedRectangle(cornerRadius: Theme.Radius.button).fill(P.shadow.opacity(0.82))
                        .frame(width: 120, height: 80).offset(x: 62, y: 26)
                }
                MiniWindow(width: 190, height: 112) {
                    HStack(alignment: .top, spacing: 8) {
                        RoundedRectangle(cornerRadius: Theme.Radius.small).fill(P.shadow.opacity(0.06)).frame(width: 56, height: 72)
                        lines([96, 80, 104, 60])
                    }
                    .padding(10)
                }
                Text(privateApp.map { "Only \($0)" } ?? "Your screen")
                    .font(T.label).foregroundStyle(Art.ink)
                    .padding(.horizontal, 9).frame(height: 22)
                    .background(Capsule().fill(Art.paper)).overlay(Capsule().stroke(Art.line))
                    .offset(y: 64)
            }
            HStack(spacing: 6) {
                ForEach(0..<5) { _ in Circle().fill(Art.paper.opacity(0.9)).frame(width: 5, height: 5) }
                Image(systemName: "arrowtriangle.right.fill").font(T.icon(12, .regular)).foregroundStyle(Art.paper)
            }
            VStack(alignment: .leading, spacing: 8) {
                if recipients.isEmpty {
                    SkyChip(text: "This Mac only", icon: "desktopcomputer", on: true)
                } else {
                    ForEach(recipients.prefix(3), id: \.self) { SkyChip(text: $0, icon: "building.2.fill") }
                }
            }
        }
        .environment(\.colorScheme, .light)
    }
}

struct PermissionsArt: View {
    let granted: [Bool]
    var body: some View {
        HStack(spacing: 26) {
            tile("hand.tap.fill", "Act", granted[0])
            tile("rectangle.dashed.badge.record", "See", granted[1])
            tile("mic.fill", "Hear", granted[2])
        }
        .environment(\.colorScheme, .light)
    }

    func tile(_ icon: String, _ word: String, _ on: Bool) -> some View {
        VStack(spacing: 8) {
            Image(systemName: icon).font(T.icon(30, .semibold)).foregroundStyle(Art.ink)
                .frame(width: 78, height: 78)
                .background(RoundedRectangle(cornerRadius: Theme.Radius.card).fill(Art.paper))
                .overlay(alignment: .topTrailing) {
                    Image(systemName: on ? "checkmark.circle.fill" : "circle.dashed")
                        .font(T.icon(20, .bold))
                        .foregroundStyle(on ? Art.ok : Art.ink2)
                        .background(Circle().fill(Art.paper))
                        .offset(x: 7, y: -7)
                }
                .shadow(color: P.shadow.opacity(0.14), radius: 10, y: 5)
            Text(word).font(T.headline).foregroundStyle(Art.ink)
                .padding(.horizontal, 9).frame(height: 22).background(Capsule().fill(Art.paper.opacity(0.9)))
        }
    }
}

/// The practice directory with the Drop doing the search (first try).
struct PracticeStage: View {
    let phase: GuidePhase

    // Stage coordinates (720 x 168): the card's search field and button
    // (header 14 + 17, gap 10, field 28 high).
    static let card = CGRect(x: 150, y: 22, width: 380, height: 126)
    static let field = CGPoint(x: 150 + 16 + 150, y: 22 + 14 + 17 + 10 + 14)
    /// Near the button's right edge, so the Drop does not hide its label.
    static let search = CGPoint(x: 150 + 16 + 230 + 8 + 66, y: 22 + 14 + 17 + 10 + 20)
    static let rest = CGPoint(x: 610, y: 116)

    var query: String { phase.rawValue >= GuidePhase.typing.rawValue ? "Jev" : "" }
    var result: String { phase == .done ? "Results for Jev: Jev Lindqvist" : "No search yet" }

    var target: CGPoint {
        switch phase {
        case .idle, .asked: return Self.rest
        case .clickField, .typing: return Self.field
        case .pressSearch, .done: return Self.search
        }
    }

    var buddy: BuddyState {
        switch phase {
        case .idle: return .idle
        case .asked: return .thinking
        case .clickField, .typing, .pressSearch: return .working
        case .done: return .done
        }
    }

    var body: some View {
        ZStack(alignment: .topLeading) {
            Color.clear
            VStack(alignment: .leading, spacing: 10) {
                HStack(spacing: 5) {
                    ForEach(Art.windowButtons.indices, id: \.self) {
                        Circle().fill(Art.windowButtons[$0]).frame(width: 9, height: 9)
                    }
                    Text("Practice: Directory").font(T.headline).foregroundStyle(Art.ink).padding(.leading, 8)
                }
                HStack(spacing: 8) {
                    HStack(spacing: 6) {
                        Image(systemName: "magnifyingglass").font(T.icon(11, .regular)).foregroundStyle(Art.ink2)
                        Text(query.isEmpty ? "Search people" : query).font(T.body)
                            .foregroundStyle(query.isEmpty ? Art.ink2 : Art.ink)
                        Spacer()
                    }
                    .padding(.horizontal, 9).frame(width: 230, height: 28)
                    .background(RoundedRectangle(cornerRadius: Theme.Radius.small).fill(Art.paper))
                    .overlay(RoundedRectangle(cornerRadius: Theme.Radius.small).stroke(phase == .clickField || phase == .typing ? Art.action : Art.line,
                                                                      lineWidth: phase == .clickField || phase == .typing ? 2 : 1))
                    Text("Search").font(T.headline).foregroundStyle(Art.ink)
                        .frame(width: 76, height: 28)
                        .background(RoundedRectangle(cornerRadius: Theme.Radius.small).fill(Art.sunken))
                        .overlay(RoundedRectangle(cornerRadius: Theme.Radius.small).stroke(phase == .pressSearch ? Art.action : Art.line,
                                                                          lineWidth: phase == .pressSearch ? 2 : 1))
                }
                HStack(spacing: 6) {
                    if phase == .done {
                        Image(systemName: "checkmark.circle.fill").foregroundStyle(Art.ok)
                    }
                    Text(result).font(T.mono).foregroundStyle(Art.ink2)
                }
            }
            .padding(.horizontal, 16).padding(.top, 14)
            .frame(width: Self.card.width, height: Self.card.height, alignment: .topLeading)
            .background(RoundedRectangle(cornerRadius: Theme.Radius.card).fill(Art.paper))
            .shadow(color: P.shadow.opacity(0.18), radius: 18, y: 10)
            .offset(x: Self.card.minX, y: Self.card.minY)

            if phase == .asked {
                Text("\u{201C}Search the directory for Jev\u{201D}")
                    .font(T.headline).foregroundStyle(Art.ink)
                    .padding(.horizontal, 12).frame(height: 32)
                    .background(Capsule().fill(Art.paper))
                    .shadow(color: P.shadow.opacity(0.14), radius: 8, y: 4)
                    .fixedSize()
                    .offset(x: 470, y: 64)
            }
            // The Drop's tip sits on the target.
            BuddyView(state: buddy).scaleEffect(1.4)
                .frame(width: 28, height: 28)
                .offset(x: target.x - 4, y: target.y - 4)
            if phase.running && phase != .asked {
                Text(phase.caption).font(T.label).foregroundStyle(Art.paper)
                    .padding(.horizontal, 10).frame(height: 26)
                    .background(Capsule().fill(Art.action))
                    .fixedSize()
                    .offset(x: target.x + 30, y: target.y + 22)
            }
        }
        .frame(width: 720, height: OnboardingView.practiceHeight)
        .environment(\.colorScheme, .light)
    }
}
