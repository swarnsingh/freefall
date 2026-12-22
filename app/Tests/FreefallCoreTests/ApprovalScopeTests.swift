import Foundation
import Testing
@testable import FreefallCore

/// What a yes covers: a made-up mail window, one thing changed at a time.
/// No screen, no app, no Accessibility.
struct ApprovalScopeTests {
    struct Mail {
        var account = "work@example.test", to = "ana@example.test", subject = "Plan", body = "See you at 3."
        var attachment = "plan.pdf"
        var extraTo: String?
    }

    func window(_ m: Mail, scroll: String = "0.1") -> (root: FakeNode, send: FakeNode) {
        let app = FakeNode("AXApplication", title: "Mail")
        let w = app.add(FakeNode("AXWindow", title: "New Message"))
        w.add(FakeNode("AXPopUpButton", title: "From", value: m.account))
        w.add(FakeNode("AXTextField", label: "To", value: m.to))
        if let extra = m.extraTo { w.add(FakeNode("AXStaticText", value: extra)) }
        w.add(FakeNode("AXTextField", label: "Subject", value: m.subject))
        w.add(FakeNode("AXTextArea", label: "Message", value: m.body))
        w.add(FakeNode("AXStaticText", label: "Attachment", value: m.attachment))
        w.add(FakeNode("AXScrollBar", value: scroll))
        let send = w.add(FakeNode("AXButton", title: "Send"))
        return (app, send)
    }

    func snapshot(_ m: Mail, scroll: String = "0.1") throws -> ApprovalScope.Snapshot {
        let (app, send) = window(m, scroll: scroll)
        return try withExtendedLifetime(app) { try ApprovalScope.read(target: send, same: { $0 === $1 }).snapshot }
    }

    @Test func theSameMessageReadsTheSame() throws {
        #expect(try snapshot(Mail()) == snapshot(Mail()))
        #expect(try snapshot(Mail()) == snapshot(Mail(), scroll: "0.9"))  // scrolling changes nothing that is sent
    }

    @Test func everyPartOfTheMessageIsCovered() throws {
        let agreed = try snapshot(Mail())
        var changes: [Mail] = []
        func change(_ f: (inout Mail) -> Void) { var m = Mail(); f(&m); changes.append(m) }
        change { $0.account = "home@example.test" }
        change { $0.to = "ana@other.test" }  // same name, another address
        change { $0.extraTo = "bob@example.test" }
        change { $0.subject = "Plans" }
        change { $0.body = "See you at 4." }
        change { $0.attachment = "salary.pdf" }
        change { $0.body = "See you at 3. " }
        for m in changes { #expect(try snapshot(m) != agreed, "\(m)") }
    }

    /// Text that moves from one field to the next is a different message.
    @Test func fieldsDoNotRunIntoEachOther() throws {
        #expect(try snapshot(Mail(subject: "ab", body: "c")) != snapshot(Mail(subject: "a", body: "bc")))
    }

    @Test func aTwinButtonIsNotTheSameTarget() throws {
        let app = FakeNode("AXApplication")
        let w = app.add(FakeNode("AXWindow", title: "List"))
        let first = w.add(FakeNode("AXButton", title: "Delete"))
        let second = w.add(FakeNode("AXButton", title: "Delete"))
        let a = try ApprovalScope.read(target: first, same: { $0 === $1 }).snapshot
        let b = try ApprovalScope.read(target: second, same: { $0 === $1 }).snapshot
        #expect(a != b)
        withExtendedLifetime(app) {}  // parents are weak
    }

    @Test func whatCannotBeReadIsNeverAYes() {
        func why(_ target: FakeNode, expired: Bool = false) -> ApprovalScope.Unreadable? {
            do {
                _ = try ApprovalScope.read(target: target, same: { $0 === $1 }, expired: { expired })
                return nil
            } catch { return error as? ApprovalScope.Unreadable }
        }
        #expect(why(FakeNode("AXButton", title: "Send")) == .noWindow)

        let (app, send) = window(Mail())
        withExtendedLifetime(app) { #expect(why(send, expired: true) == .tooSlow) }

        let login = FakeNode("AXWindow", title: "Sign in")
        login.add(FakeNode("AXTextField", subrole: "AXSecureTextField", value: "never read"))
        let ok = login.add(FakeNode("AXButton", title: "Sign in"))
        #expect(why(ok) == .password)

        let bare = FakeNode("AXWindow")
        let button = bare.add(FakeNode("AXButton", title: "Send"))
        #expect(why(button) == .nothingToCheck)

        let huge = FakeNode("AXWindow", title: "Huge")
        let last = huge.add(FakeNode("AXButton", title: "Send"))
        for i in 0...ApprovalScope.maxNodes { huge.add(FakeNode("AXStaticText", value: "\(i)")) }
        #expect(why(last) == .tooLarge)

        // The app dropped the button from its window: the old one is not it.
        let gone = FakeNode("AXWindow", title: "Mail")
        let old = gone.add(FakeNode("AXButton", title: "Send"))
        gone.children = [FakeNode("AXButton", title: "Send")]
        #expect(why(old) == .targetMissing)
        withExtendedLifetime([login, bare, huge, gone]) {}  // parents are weak
    }

    @Test func aFieldEditedWhileTheRestWasReadIsSeen() throws {
        final class Live: ContextNode {
            let role: String, subrole = "", title: String, label = ""
            var value: String?
            var children: [Live] = []
            weak var parent: Live?
            init(_ role: String, _ title: String, _ value: String? = nil) { (self.role, self.title, self.value) = (role, title, value) }
        }
        let w = Live("AXWindow", "Mail"), to = Live("AXTextField", "To", "ana"), send = Live("AXButton", "Send")
        w.children = [to, send]
        w.children.forEach { $0.parent = w }
        let r = try ApprovalScope.read(target: send, same: { $0 === $1 })
        #expect(ApprovalScope.unchanged(r.fields))
        to.value = "bob"
        #expect(!ApprovalScope.unchanged(r.fields))
        withExtendedLifetime(w) {}
    }
}
