import FreefallClient
import Foundation
import Testing

/// One design system: Theme.swift sets every font, colour and corner, and
/// Controls.swift every control. A page that sets its own fails here, so a
/// change in one place really does change every page.
struct DesignSystemTests {
    static let app = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()

    /// Not pages: the theme, and sample screens drawn only for screenshots.
    static let exempt: Set<String> = ["Theme.swift", "DemoStage.swift", "DrawShots.swift"]

    static let banned: [(what: String, pattern: String)] = [
        ("its own font", #"\.font\(\s*\.(system|custom|largeTitle|title|title2|title3|headline|subheadline|body|callout|footnote|caption|caption2)\b"#),
        ("its own font", #"Font\.(system|custom)|NSFont\.(systemFont|boldSystemFont|monospaced\w*)"#),
        ("its own colour", #"Color\(\s*(red|white|hue|hex|nsColor|\.sRGB)\b|NSColor\(\s*(hex|srgbRed|calibrated\w*|white|red|deviceRed)\b"#),
        ("its own colour", #"(?<![A-Za-z])(NS)?Color\.(white|black|red|green|blue|orange|yellow|pink|purple|gray|teal|indigo|mint|brown|cyan|primary|secondary|accentColor)\b"#),
        ("its own colour", #"(foregroundStyle|foregroundColor|fill|stroke|tint|background)\(\s*\.(white|black|red|green|blue|orange|yellow|pink|purple|gray|primary|secondary)\b"#),
        ("its own colour", #"color: \.(white|black|red|gray)\b"#),
        ("its own colour", #"[?:] *\.(white|black|red|green|blue|orange|yellow|gray|primary|secondary)\b"#),
        ("its own corner", #"cornerRadius:\s*[0-9]"#),
        ("a system button style", #"buttonStyle\(\.(bordered|borderedProminent|link)\b"#),
    ]

    static func problems(_ text: String, file: String) -> [String] {
        text.components(separatedBy: "\n").enumerated().flatMap { n, line -> [String] in
            guard !line.trimmingCharacters(in: .whitespaces).hasPrefix("//") else { return [] }
            return banned.filter { line.range(of: $0.pattern, options: .regularExpression) != nil }
                .map { "\(file):\(n + 1) sets \($0.what): \(line.trimmingCharacters(in: .whitespaces))" }
        }
    }

    static func files() throws -> [URL] {
        let dirs = ["Sources/FreefallApp", "Sources/FreefallClient/UI"].map { app.appendingPathComponent($0) }
        return try dirs.flatMap { try FileManager.default.contentsOfDirectory(at: $0, includingPropertiesForKeys: nil) }
            .filter { $0.pathExtension == "swift" && !exempt.contains($0.lastPathComponent) }
    }

    @Test func noPageSetsItsOwnFontColourOrCorner() throws {
        let files = try Self.files()
        #expect(files.count > 20)  // the check really looked at the pages
        for f in files {
            let found = Self.problems(try String(contentsOf: f, encoding: .utf8), file: f.lastPathComponent)
            #expect(found.isEmpty, "\(found.joined(separator: "\n"))")
        }
    }

    /// The check itself catches each kind.
    @Test(arguments: [".font(.system(size: 13))", ".font(.callout)", "Color(red: 1, green: 0, blue: 0)", "Color.white.opacity(0.1)",
                      ".foregroundStyle(.red)", "RoundedRectangle(cornerRadius: 9)", ".shadow(color: .black.opacity(0.1), radius: 2)",
                      ".buttonStyle(.borderedProminent)", ".foregroundStyle(on ? .white : P.ink)", "NSColor(srgbRed: 1, green: 0, blue: 0, alpha: 1)"])
    func theCheckCatches(_ line: String) { #expect(!Self.problems(line, file: "x").isEmpty) }

    @Test(arguments: [".font(T.body)", ".foregroundStyle(P.ink)", "RoundedRectangle(cornerRadius: Theme.Radius.card)", "Color.clear", ".buttonStyle(.plain)"])
    func theCheckAllows(_ line: String) { #expect(Self.problems(line, file: "x").isEmpty) }

    /// Corners follow the one base size.
    @Test func cornersFollowOneBase() {
        #expect(Theme.Radius.button == Theme.Radius.base && Theme.Radius.field == Theme.Radius.base)
        #expect(Theme.Radius.small < Theme.Radius.base && Theme.Radius.base < Theme.Radius.large)
    }
}
