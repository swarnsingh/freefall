import AppKit
import ApplicationServices
import Testing
@testable import FreefallClient
@testable import FreefallCore

/// The browser page report on made-up accessibility trees; no app is read.
@Suite struct PageReaderTests {
    typealias Node = AXReadTests.Node

    static func area(_ key: String, _ w: CGFloat = 800, _ h: CGFloat = 500, children: [Node] = []) -> Node {
        let n = Node(key, role: "AXWebArea")
        n.values[kAXSizeAttribute] = AXReadTests.size(w, h)
        n.children = children
        return n
    }
    static func tab(_ key: String, on: Bool) -> Node {
        let n = Node(key, role: "AXRadioButton")
        n.values[kAXValueAttribute] = NSNumber(value: on ? 1 : 0)
        return n
    }
    static func group(_ key: String, role: String = "AXGroup", _ children: [Node]) -> Node {
        let n = Node(key, role: role)
        n.children = children
        return n
    }
    func find(_ window: Node, maxNodes: Int = PageReader.maxNodes) -> (found: PageReader.Found<Node>, tree: AXReadTests.Tree) {
        let t = AXReadTests.Tree()
        return (PageReader.find(in: window, maxNodes: maxNodes, read: t.read, children: t.children), t)
    }

    @Test func findsThePageAndTheSelectedTab() {
        let strip = Self.group("strip", role: "AXTabGroup",
                               [Self.tab("a", on: false), Self.group("g", [Self.tab("b", on: false), Self.tab("c", on: true)])])
        let w = Self.group("w", role: "AXWindow", [Self.group("bar", [strip]), Self.area("side", 200), Self.area("page")])
        let r = find(w).found
        #expect(r.area?.key == "page" && r.tabs == 3 && r.tab == 3)
    }

    @Test func aPageCannotFakeTabsOrAnAddress() {
        let fake = Self.group("fake", role: "AXTabGroup", [Self.tab("x", on: true)])
        let w = Self.group("w", role: "AXWindow", [Self.area("page", children: [fake, Self.area("inner", 9000, 9000)])])
        let (r, tree) = find(w)
        #expect(r.area?.key == "page" && r.tabs == nil && r.tab == nil)
        #expect(!tree.childReads.contains("page"))  // nothing in the page is read
    }

    @Test func noPageIsNoReport() {
        #expect(find(Self.group("w", role: "AXWindow", [Self.group("g", [])])).found.area == nil)
        let deep = Self.group("w", role: "AXWindow", (0..<50).map { Self.group("g\($0)", []) } + [Self.area("page")])
        #expect(find(deep, maxNodes: 10).found.area == nil)  // bounded
    }

    @Test func theBrowserIsReportedBehindAnotherAppOnlyOnTheWholeScreen() {
        func pick(_ app: String?, wholeScreen: Bool) -> String? {
            PageReader.source(app, isBrowser: { $0 == "Safari" || $0 == "Chrome" }, wholeScreen: wholeScreen, defaultBrowser: { "Chrome" })
        }
        #expect(pick("Safari", wholeScreen: true) == "Safari")  // the browser in use wins
        #expect(pick("Freefall", wholeScreen: true) == "Chrome")
        #expect(pick(nil, wholeScreen: true) == "Chrome")
        #expect(pick("Notes", wholeScreen: false) == nil)  // one app shared: nothing about any other
    }

    @Test func numbersStayWithTheirElement() {
        var n = PageReader.Numbers<String>(same: ==)
        #expect(n.number("tab1") == 1 && n.number("tab2") == 2 && n.number("tab1") == 1)
        for i in 0..<63 { _ = n.number("other\(i)") }
        #expect(n.number("tab1") == 1)  // seen after tab2, so it stays
        #expect(n.number("tab2") == 66)  // forgotten: a new number, never a reused one
    }

    @Test func readsTheAddressAsURLOrText() {
        let u = "https://example.com/?q=a%20b"
        #expect(PageReader.address(AXAttributes(values: ["AXURL": URL(string: u)! as CFURL])) == u)
        #expect(PageReader.address(AXAttributes(values: ["AXURL": u as CFString])) == u)
        #expect(PageReader.address(AXAttributes(values: [:])) == nil)
    }

    @Test func aLongAddressIsLeftOutNotCut() throws {
        let long = "https://example.com/?q=" + String(repeating: "x", count: BrowserPageInfo.maxURL)
        #expect(BrowserPageInfo(window: 1, doc: 1, url: long).url == nil)
        let msg = AXElements(table: "t", frameSeq: 1, frame: [2, 3], elements: [],
                             page: .init(window: 1, doc: 4, url: "https://example.com/", title: "Example", tabs: 3, tab: 3))
        let back = try JSONDecoder().decode(AXElements.self, from: JSONEncoder().encode(msg))
        #expect(back == msg)
        let none = try JSONEncoder().encode(AXElements(table: "t", frameSeq: 1, frame: [2, 3], elements: []))
        #expect(!String(decoding: none, as: UTF8.self).contains("page"))
    }
}
