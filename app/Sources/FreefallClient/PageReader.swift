import AppKit
import FreefallCore

/// Reads what a browser's front window shows (`AXElements.page`): which
/// document, its address and title, and the window's tabs. Only for the app
/// whose element table is being read, and only when it is a web browser.
/// Nothing inside a page is walked. Used from one queue at a time.
final class PageReader {
    /// Numbers for accessibility elements, stable while the element lives. A
    /// browser gives each tab's document its own web area element.
    struct Numbers<Ref> {
        let same: (Ref, Ref) -> Bool
        var known: [(ref: Ref, n: Int)] = []
        var last = 0
        init(same: @escaping (Ref, Ref) -> Bool) { self.same = same }

        mutating func number(_ ref: Ref) -> Int {
            if let i = known.firstIndex(where: { same($0.ref, ref) }) {
                let hit = known.remove(at: i)
                known.append(hit)  // the most recently seen stay
                return hit.n
            }
            last += 1
            known.append((ref, last))
            if known.count > 64 { known.removeFirst() }
            return last
        }
    }

    struct Found<Node> {
        var area: Node?
        var tabs: Int?
        var tab: Int?
    }

    static let maxNodes = 600

    /// The largest web area of a window (a page, not a side panel) and its
    /// tab strip. Web areas are never entered, so a page cannot fake tabs.
    static func find<Node>(in window: Node, maxNodes: Int = maxNodes, read: (Node, [String]) -> AXAttributes,
                           children: (Node) -> [Node]) -> Found<Node> {
        var found = Found<Node>()
        var best: CGFloat = -1
        var queue = [window], next = 0
        while next < queue.count, next < maxNodes {
            let n = queue[next]
            next += 1
            switch read(n, [kAXRoleAttribute]).string(kAXRoleAttribute) ?? "" {
            case "AXWebArea":
                let f = read(n, [kAXPositionAttribute, kAXSizeAttribute]).frame ?? .zero
                if f.width * f.height > best {
                    best = f.width * f.height
                    found.area = n
                }
            case "AXTabGroup" where found.tabs == nil:
                let tabs = self.tabs(under: n, read: read, children: children)
                if tabs.isEmpty {
                    queue += children(n)
                } else {
                    found.tabs = tabs.count
                    found.tab = tabs.firstIndex(of: true).map { $0 + 1 }
                }
            case "AXMenu", "AXMenuBar", "AXTextField", "AXTextArea", "AXButton": break
            default: queue += children(n)
            }
        }
        return found
    }

    /// One entry per tab of a strip, true for the selected one. Tabs may sit
    /// in groups inside the strip.
    static func tabs<Node>(under strip: Node, read: (Node, [String]) -> AXAttributes, children: (Node) -> [Node]) -> [Bool] {
        var out: [Bool] = []
        func walk(_ n: Node, _ depth: Int) {
            for c in children(n) where out.count < 500 {
                let a = read(c, [kAXRoleAttribute, kAXSubroleAttribute, kAXValueAttribute, kAXSelectedAttribute])
                switch a.string(kAXRoleAttribute) ?? "" {
                case "AXRadioButton", "AXTab":
                    out.append(a.string(kAXValueAttribute) == "1" || (a.values[kAXSelectedAttribute] as? Bool) == true)
                case "AXWebArea": break
                default: if depth < 4 { walk(c, depth + 1) }
                }
            }
        }
        walk(strip, 0)
        return out
    }

    static func address(_ a: AXAttributes) -> String? {
        guard let v = a.values["AXURL"] else { return nil }
        return (v as? URL)?.absoluteString ?? v as? String
    }

    private var windows = Numbers<AXNode> { CFEqual($0.element, $1.element) }
    private var docs = Numbers<AXNode> { CFEqual($0.element, $1.element) }
    private var browsers: [URL: Bool] = [:]

    func isBrowser(_ app: NSRunningApplication) -> Bool {
        guard let bundle = app.bundleURL?.standardizedFileURL else { return false }
        if let known = browsers[bundle] { return known }
        let yes = URL(string: "https://example.com").map {
            NSWorkspace.shared.urlsForApplications(toOpen: $0).contains { $0.standardizedFileURL == bundle }
        } ?? false
        browsers[bundle] = yes
        return yes
    }

    /// The running app that opens web links, or nil.
    static func defaultBrowser() -> NSRunningApplication? {
        guard let link = URL(string: "https://example.com"),
              let bundle = NSWorkspace.shared.urlForApplication(toOpen: link)?.standardizedFileURL else { return nil }
        return NSWorkspace.shared.runningApplications.first { $0.bundleURL?.standardizedFileURL == bundle }
    }

    /// Which app's page to report: `app` when it is a browser, else the
    /// default browser, but only when the whole screen is shared.
    static func source<App>(_ app: App?, isBrowser: (App) -> Bool, wholeScreen: Bool, defaultBrowser: () -> App?) -> App? {
        if let app, isBrowser(app) { return app }
        return wholeScreen ? defaultBrowser() : nil
    }

    /// The name to send with a page that is not from the app being worked in.
    static func otherApp(_ name: String?, pid: pid_t, worked: pid_t?) -> String? {
        guard let worked, worked != pid else { return nil }
        return name ?? "browser"
    }

    func read(_ app: NSRunningApplication?, orDefaultBrowser wholeScreen: Bool = false) -> BrowserPageInfo? {
        let worked = app
        guard let app = Self.source(worked, isBrowser: isBrowser, wholeScreen: wholeScreen, defaultBrowser: Self.defaultBrowser)
        else { return nil }
        let root = AXNode.application(pid: app.processIdentifier)
        guard let window = root.node(kAXFocusedWindowAttribute) ?? root.node(kAXMainWindowAttribute) ?? root.windows.first else { return nil }
        let found = Self.find(in: window, read: { $0.attributes($1) }, children: { $0.children })
        guard let area = found.area else { return nil }
        let a = area.attributes(["AXURL", kAXTitleAttribute, kAXDescriptionAttribute])
        let title = [kAXTitleAttribute, kAXDescriptionAttribute].compactMap { a.string($0) }.first { !$0.isEmpty }
        return BrowserPageInfo(window: windows.number(window), doc: docs.number(area), url: Self.address(a),
                               title: title ?? window.title, tabs: found.tabs, tab: found.tab,
                               app: Self.otherApp(app.localizedName, pid: app.processIdentifier, worked: worked?.processIdentifier))
    }
}
