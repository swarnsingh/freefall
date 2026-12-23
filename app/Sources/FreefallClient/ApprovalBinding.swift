import ApplicationServices
import Foundation
import FreefallCore

/// What was read around the target: `key` decides, `details` are for the card.
struct ApprovalSeen: Equatable {
    let key: String
    var details = ReviewDetails()
    static func == (a: ApprovalSeen, b: ApprovalSeen) -> Bool { a.key == b.key }
}

/// One yes, tied to what was on screen when the question was asked.
struct ApprovalBinding {
    /// Reads what the yes covers, now; nil when it cannot be read in time.
    typealias Reader = (_ expired: () -> Bool) -> ApprovalSeen?

    let confirmID: String
    let line: String
    let mode: String
    let point: CGPoint?
    let madeAt: Double
    let seen: ApprovalSeen
    let read: Reader

    /// A yes that is not used within this long is gone.
    static let life = 120.0
    static let captureTime = 1.5
    static let recheckTime = 1.0

    /// It is this command, at the same place, and still fresh.
    func covers(line: String, mode: String, point: CGPoint?, now: Double) -> Bool {
        self.line == line && self.mode == mode && self.point == point && now - madeAt <= Self.life
    }

    /// Everything read again just now is what the user said yes to.
    /// `changed` hears, in plain words, why not.
    func holds(until expired: () -> Bool, changed: (String) -> Void = { _ in }) -> Bool {
        let now = read(expired)
        if now == seen { return true }
        changed(ReviewDetails.change(from: seen.details, to: now?.details))
        return false
    }
}

extension AXNode {
    /// One call to the app per element, not six: a mail window has thousands.
    var approvalFacts: ApprovalScope.Facts<AXNode> {
        let head = attributes([kAXRoleAttribute, kAXSubroleAttribute, kAXTitleAttribute, kAXDescriptionAttribute, kAXChildrenAttribute])
        let role = head.string(kAXRoleAttribute) ?? "", subrole = head.string(kAXSubroleAttribute) ?? ""
        let children = (head.values[kAXChildrenAttribute] as? [AXUIElement] ?? []).map(AXNode.init)
        return ApprovalScope.Facts(role: role, subrole: subrole, title: head.string(kAXTitleAttribute) ?? "",
                                   label: head.string(kAXDescriptionAttribute) ?? "",
                                   value: ElementContext.isSecure(role: role, subrole: subrole) ? nil : value,
                                   children: children)
    }
}

extension ApprovalBinding {
    /// Quit and close: the app itself asks about unsaved work, and the yes is
    /// about which window or app goes away, not about the text in it.
    static let closeChords: [Set<String>] = [
        ["cmd", "q"], ["cmd", "w"], ["cmd", "shift", "w"], ["cmd", "option", "w"],
    ]

    /// How to read what a yes to `command` covers. nil = this kind of command
    /// cannot be tied to a yes, so it is refused.
    /// `node`: the element an element line names.
    static func reader(for command: Command, node: AXNode?, point: CGPoint?, executor: Executor) -> Reader? {
        switch command {
        case .open(let name):
            // Nothing on screen decides it: the same name must still mean the
            // same app, folder or address.
            return { _ in
                if let url = try? OpenTarget.linkURL(name) {
                    return ApprovalSeen(key: "\(url.absoluteString) in \(executor.defaultHandler(url)?.path ?? "")")
                }
                return executor.resolveOpen(name).map { ApprovalSeen(key: "\($0)") }
            }
        case .press(let keys) where closeChords.contains(Executor.chordKeys(keys)):
            return windowReader(executor)
        case .press, .type:
            return contentReader {
                guard let pid = executor.targetPID(at: nil, waitForLaunch: false) else { return nil }
                return AXNode.application(pid: pid).focused
            }
        case .pressElement, .typeElement, .focusElement:
            guard let node else { return nil }
            return contentReader { node }
        case .click, .double:
            guard let point else { return nil }
            let mode = executor.mode
            return contentReader {
                guard let pid = executor.clickRecipient(at: point)?.pid else { return nil }
                if mode == .drive, executor.targetApp == nil { return AXNode.application(pid: pid).elementOrDeepest(at: point) }
                // In Drive the click lands on whatever window is on top there.
                if mode == .drive, Apps.pidAt(point, excluding: [executor.ownPID]) != pid { return nil }
                return AXNode.application(pid: pid).elementOrDeepest(at: point)
            }
        default:
            return nil  // a drag, a held key: more than one place or moment
        }
    }

    /// The element `find` gives, the first time and every time after, and the
    /// text of the dialog or window around it.
    static func contentReader(_ find: @escaping () -> AXNode?) -> Reader {
        var first: AXNode?
        return { expired in
            guard let node = find() else { return nil }
            if let first, !CFEqual(first.element, node.element) { return nil }
            first = node
            guard let r = try? ApprovalScope.read(target: node, same: { CFEqual($0.element, $1.element) }, expired: expired,
                                                  facts: { $0.approvalFacts }),
                  ApprovalScope.unchanged(r.fields) else { return nil }
            return ApprovalSeen(key: "\(r.snapshot.place) \(r.snapshot.digest)", details: r.details)
        }
    }

    /// A password field around `node` is why nothing could be read there.
    static func besidePassword(_ node: AXNode?, expired: () -> Bool) -> Bool {
        guard let node else { return false }
        do {
            _ = try ApprovalScope.read(target: node, same: { CFEqual($0.element, $1.element) }, expired: expired, facts: { $0.approvalFacts })
            return false
        } catch { return error as? ApprovalScope.Unreadable == .password }
    }

    static func windowReader(_ executor: Executor) -> Reader {
        var first: AXNode?
        return { _ in
            guard let pid = executor.targetPID(at: nil, waitForLaunch: false), let process = ProcessIdentity.of(pid) else { return nil }
            let app = AXNode.application(pid: pid)
            // An app without a window can still be quit.
            let window = app.node(kAXFocusedWindowAttribute) ?? app.node(kAXMainWindowAttribute)
            if let first, window.map({ !CFEqual(first.element, $0.element) }) ?? true { return nil }
            first = window
            return ApprovalSeen(key: "\(process) \(window?.title ?? "-")")
        }
    }
}

// MARK: - Session: asking, and using the yes

extension ClientSession {
    /// Ask the user. When the question is about a line, first read what is on
    /// screen around its target: the yes is for that, and for nothing else.
    /// When that cannot be read there is no yes to give, so none is asked for.
    func confirm(_ r: ConfirmRequest) {
        guard let action = r.action, action.mode != InputMode.dryRun.rawValue else {
            ask(r)
            return
        }
        approval = nil
        let mapping = action.frame_seq.flatMap { frames[$0] } ?? latest
        let command = CommandParser.parse(action.line, width: mapping?.shotW, height: mapping?.shotH)?.command
        let point = Self.globalPoint(command, mapping: mapping)
        let node = action.element.flatMap { tables.lookup(table: $0.table, n: $0.n)?.ref }
        guard let command, let read = approvalReader(command, node, point) else {
            leaveToUser(r, "this kind of step cannot be tied to a yes")
            return
        }
        let ticket = generation
        let deadline = Date().addingTimeInterval(ApprovalBinding.captureTime)
        axWork.async { [weak self] in
            guard let self else { return }
            let seen = read { self.generation != ticket || Date() > deadline }
            let again = Date().addingTimeInterval(ApprovalBinding.recheckTime)
            let password = seen == nil && ApprovalBinding.besidePassword(node) { self.generation != ticket || Date() > again }
            DispatchQueue.main.async {
                guard self.generation == ticket, !self.takeoverPending else {
                    self.send(EventType.confirmReply, ConfirmReply(confirmID: r.confirm_id, approved: false))
                    return
                }
                guard let seen else {
                    self.leaveToUser(r, password ? "a password field is there" : "the window could not be read",
                                     reason: password ? Executor.approvalPassword : Executor.approvalUnbound)
                    return
                }
                self.approval = ApprovalBinding(confirmID: r.confirm_id, line: action.line, mode: action.mode, point: point,
                                                madeAt: self.clock.now(), seen: seen, read: read)
                self.ask(r, seen: seen.details, near: node?.frame ?? point.map { CGRect(origin: $0, size: .zero).insetBy(dx: -20, dy: -14) })
            }
        }
    }

    private func leaveToUser(_ r: ConfirmRequest, _ why: String, reason: String = Executor.approvalUnbound) {
        events.log("confirmation not asked: \(why)")
        send(EventType.confirmReply, ConfirmReply(confirmID: r.confirm_id, approved: false, reason: reason))
    }

    static func globalPoint(_ command: Command?, mapping: Mapping?) -> CGPoint? {
        guard let p = command?.point, let g = mapping?.toGlobal(Double(p.x), Double(p.y)) else { return nil }
        return CGPoint(x: g.x, y: g.y)
    }

    /// The yes this command came with, used up here whatever happens next.
    /// nil when it is not for exactly this command.
    func takeApproval(_ cmd: WireCommand, point: CGPoint?) -> ApprovalBinding? {
        let held = approval
        approval = nil
        guard let held, held.confirmID == cmd.confirm_id,
              held.covers(line: cmd.line, mode: cmd.mode ?? "", point: point, now: clock.now()) else { return nil }
        return held
    }

    /// What the executor asks right before each effect of a command.
    func effectCheck(ticket: UUID, approved: ApprovalBinding?) -> EffectCheck {
        let current = { [weak self] in self?.generation == ticket }
        return EffectCheck(isCurrent: current, approval: approved.map { b in
            { [weak self] in
                let deadline = Date().addingTimeInterval(ApprovalBinding.recheckTime)
                return b.holds(until: { !current() || Date() > deadline }, changed: { why in
                    guard current() else { return }  // a stop, not a change
                    DispatchQueue.main.async { self?.reviewChange = why }
                })
            }
        })
    }
}
