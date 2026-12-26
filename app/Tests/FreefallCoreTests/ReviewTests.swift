import CoreGraphics
import Testing
@testable import FreefallCore

struct ReviewTests {
    final class Node: ContextNode {
        let role: String, subrole = "", title: String, label: String
        var value: String?
        var children: [Node] = []
        weak var parent: Node?
        init(_ role: String, title: String = "", label: String = "", value: String? = nil) {
            (self.role, self.title, self.label, self.value) = (role, title, label, value)
        }
        func add(_ n: Node) -> Node { n.parent = self; children.append(n); return n }
    }

    struct Mail {
        let window = Node("AXWindow", title: "New message")
        let to: Node, subject: Node, body: Node, send: Node
        init() {
            body = window.add(Node("AXTextArea", value: "The train leaves at 8:10."))
            subject = window.add(Node("AXTextField", title: "Subject:", value: "Trip"))
            to = window.add(Node("AXTextField", label: "To", value: "Sam Rao <sam@example.com>"))
            send = window.add(Node("AXButton", title: "Send"))
        }
        func details(_ target: Node? = nil) throws -> ReviewDetails {
            try ApprovalScope.read(target: target ?? send, same: { $0 === $1 }).details
        }
    }

    @Test func theCardShowsWhoAndWhatFromTheWindow() throws {
        let c = ReviewCard.make(line: "press #4", summary: "press #4 (button \"Send\")", details: try Mail().details())
        #expect(c.title == "Send this email?" && c.approve == "Send to Sam Rao" && c.warning == nil)
        #expect(c.rows.map(\.name) == ["To", "Subject", "Message"])  // whatever order the window has
        #expect(c.rows.map(\.value) == ["Sam Rao <sam@example.com>", "Trip", "The train leaves at 8:10."])
        #expect(c.spoken.contains("sam@example.com"))
    }

    @Test func sendingByKeyIsASendToo() throws {
        let m = Mail()
        #expect(ReviewCard.make(line: "press cmd+return", summary: "", details: try m.details(m.body)).title == "Send this email?")
        #expect(ReviewCard.make(line: "press cmd+w", summary: "", details: nil).title == "Close this window?")
        #expect(ReviewCard.make(line: "press cmd+q", summary: "", details: nil).approve == "Quit it")
    }

    @Test func aCloseButtonSaysWhatItCloses() {
        func card(_ what: String) -> ReviewCard { ReviewCard.make(line: "press #5", summary: "press #5 (button \"Close\") (closes \(what))", details: nil) }
        #expect(card("a tab").title == "Close this tab?" && card("a tab").approve == "Close it")
        #expect(card("a window").title == "Close this window?" && card("the app").title == "Quit this app?")
    }

    /// It never pretends to know who gets it.
    @Test func anUnreadableRecipientIsSaidPlainly() throws {
        let m = Mail()
        m.to.value = ""
        _ = m.window.add(Node("AXStaticText", value: "Replying to bo@example.org"))
        let c = ReviewCard.make(line: "press #4", summary: "", details: try m.details())
        #expect(c.approve == "Send" && c.warning != nil)
        #expect(c.rows.first == .init(kind: .to, name: "Addresses seen", value: "bo@example.org"))
    }

    @Test func severalPeopleAreCounted() throws {
        let m = Mail()
        m.to.value = "a@x.io, b@x.io, c@x.io"
        #expect(ReviewCard.make(line: "press #4", summary: "", details: try m.details()).approve == "Send to 3 people")
    }

    @Test func passwordsAndSearchBoxesAreNeverShown() throws {
        let m = Mail()
        _ = m.window.add(Node("AXSearchField", value: "secret search"))
        #expect(try !m.details().rows.contains { $0.value.contains("secret") })
        _ = m.window.add(Node("AXSecureTextField", value: "hunter2"))
        #expect(throws: (any Error).self) { try m.details() }
    }

    @Test func aChangeIsNamed() throws {
        let m = Mail()
        let before = try m.details()
        m.to.value = "Ana Ruiz <ana@example.com>"
        #expect(ReviewDetails.change(from: before, to: try m.details()) == "The recipient is now Ana Ruiz <ana@example.com>, not who you approved.")
        m.to.value = "Sam Rao <sam@example.com>"
        m.body.value = "Other"
        #expect(ReviewDetails.change(from: before, to: try m.details()) == "The message changed after you approved it.")
        #expect(ReviewDetails.change(from: before, to: nil).contains("can't check"))
    }

    @Test func aQuestionWithoutAStepIsShownAsItIs() {
        let c = ReviewCard.make(line: nil, summary: "Continue with OpenAI? Claude is out of usage.")
        #expect(c.title == "Continue with OpenAI? Claude is out of usage." && c.rows.isEmpty)
    }

    // MARK: the keyboard

    @Test func theKeyboardStartsOnCancelAndTypingGoesBackToIt() {
        var k = CardKeys()
        #expect(k.handle(.press, count: 2) == .press(0))
        _ = k.handle(.next, count: 2)
        #expect(k.focus == 1)
        #expect(k.handle(.press, count: 2, repeated: true) == .ignored)  // a held Return
        #expect(k.handle(.other, count: 2) == .ignored && k.focus == 0)
        #expect(k.handle(.press, count: 2) == .press(0))
        _ = k.handle(.back, count: 2)
        #expect(k.handle(.press, count: 2) == .press(1))
        #expect(k.handle(.escape, count: 2) == .close && k.handle(.escape, count: 0) == .close)
    }

    // MARK: answers to press

    @Test func onlyPlainChoicesAreOffered() {
        #expect(ReplyChoices.of("Which seat?\n1. Window\n2. **Aisle**").choices == ["Window", "Aisle"])
        #expect(ReplyChoices.of("Which seat?\n1. Window\n2. Aisle").text == "Which seat?")
        #expect(ReplyChoices.of("I found two. Should I open the first?").choices == ["Yes", "No"])
        for t in ["Do you want tea or coffee?", "Which one?", "It leaves at 8.", "- a\n- b", "Can you see it? I can't."] {
            #expect(ReplyChoices.of(t).choices.isEmpty, "\(t)")
            #expect(ReplyChoices.of(t).text == t)
        }
    }
}
