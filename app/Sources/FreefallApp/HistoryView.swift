import FreefallClient
import SwiftUI

/// History: one card of jobs per day. A row opens to its actions, each with
/// its six clocks (See, Send, Think, Act, App, Check). Stretches.
struct HistoryView: View {
    @ObservedObject var state: AppState
    /// The row that is open.
    @ViewState var open: String?
    @ViewState var query = ""

    private static func searchTerm(_ query: String) -> String {
        query.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    static func filter(_ tasks: [TaskRecord], matching query: String) -> [TaskRecord] {
        let term = searchTerm(query)
        return term.isEmpty ? tasks : tasks.filter { $0.title.localizedCaseInsensitiveContains(term) }
    }

    var groups: [(String, [TaskRecord])] {
        let cal = Calendar.current
        var today: [TaskRecord] = [], yesterday: [TaskRecord] = [], earlier: [TaskRecord] = []
        for t in Self.filter(state.tasks, matching: query) {
            if cal.isDateInToday(t.started) { today.append(t) } else if cal.isDateInYesterday(t.started) { yesterday.append(t) } else { earlier.append(t) }
        }
        return [("Today", today), ("Yesterday", yesterday), ("Earlier", earlier)].filter { !$0.1.isEmpty }
    }

    /// How it went, in one line: what Freefall said, else how it ended.
    static func result(_ t: TaskRecord) -> String {
        if let note = t.notes.last(where: { !$0.isEmpty }) { return note }
        if t.state == "active" { return "Running now" }
        if t.landed { return "Done" }
        return t.steps.last { !$0.ok }.map { "Stopped at: \($0.text)" } ?? "Stopped before it was done"
    }

    var body: some View {
        CardPage(title: "History") {
            TextField("Search", text: $query, prompt: Text("Search your jobs")).labelsHidden().modifier(FieldBox())
                .voiceControl("Search your jobs", hint: "Shows only jobs with these words", value: query)
            if groups.isEmpty {
                NoteRow(Self.searchTerm(query).isEmpty ? "Nothing yet. What you ask for shows up here." : "No job matches your search.")
            }
            ForEach(groups, id: \.0) { g in
                Card(g.0) {
                    ForEach(g.1) { t in
                        VStack(alignment: .leading, spacing: 14) {
                            row(t)
                            if open == t.id { detail(t) }
                        }
                    }
                }
            }
        }
        .frame(minWidth: 560, idealWidth: 780, maxWidth: .infinity, minHeight: 420, idealHeight: 520, maxHeight: .infinity)
    }

    func row(_ t: TaskRecord) -> some View {
        HStack(spacing: 14) {
            Button { open = open == t.id ? nil : t.id } label: {
                HStack(spacing: 14) {
                    ResultMark(running: t.state == "active", ok: t.landed)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(t.title).font(T.headline).foregroundStyle(P.ink).lineLimit(1)
                        Text(Self.result(t)).font(T.callout).foregroundStyle(P.ink2).lineLimit(1)
                    }
                    Spacer(minLength: 8)
                    Text(formatDuration(t.duration)).font(T.callout.monospacedDigit()).foregroundStyle(P.ink2)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityElement(children: .ignore)
            .voiceControl("\(t.title). \(Self.result(t))", hint: open == t.id ? "Closes its actions" : "Shows its actions", value: formatDuration(t.duration))
            // Only into the bar: the title may be the model's words, so
            // nothing runs until the user reads it and presses Return.
            Button("Run again") { state.putInBar(t.title) }
                .disabled(t.state == "active")
                .accessibilityLabel("Run again: \(t.title), from \(t.started.formatted(date: .omitted, time: .standard))")
                .accessibilityHint("Puts it in the bar. Return starts it.")
        }
    }

    func detail(_ t: TaskRecord) -> some View {
        let scale = max(1, t.steps.map(\.totalMs).max() ?? 1)
        let waited = t.steps.compactMap(\.waitedMs).reduce(0, +)
        return VStack(alignment: .leading, spacing: 12) {
            Text(meta(t, waited: waited)).font(T.callout).foregroundStyle(P.ink2)
            if !t.notes.isEmpty { NoteRow(t.notes.joined(separator: " "), color: P.ink) }
            if !t.steps.isEmpty {
                legend
                VStack(spacing: 0) {
                    ForEach(Array(t.steps.enumerated()), id: \.1.id) { i, s in
                        actionRow(i + 1, s, scale: scale)
                        if i < t.steps.count - 1 { Rectangle().fill(P.hairline).frame(height: 1) }
                    }
                }
            }
            HStack(spacing: 8) {
                Button("Replay in Dry-run") {
                    state.mode = .dryRun
                    state.ask(t.title, replay: true)  // never remembered: the title may be model text
                }
                Button("Copy log") {
                    let log = t.steps.map { "\($0.line)\t\(String(format: "%.2f s", $0.totalMs / 1000))" }.joined(separator: "\n")
                    NSPasteboard.general.clearContents()
                    NSPasteboard.general.setString(log, forType: .string)
                }
            }
        }
        .padding(.leading, 40)
    }

    func meta(_ t: TaskRecord, waited: Double) -> String {
        let cal = Calendar.current
        let day = cal.isDateInToday(t.started) ? "Today" : cal.isDateInYesterday(t.started) ? "Yesterday"
            : t.started.formatted(.dateTime.day().month(.abbreviated))
        var s = "\(day) \(t.started.formatted(date: .omitted, time: .shortened)) · \(t.mode.capitalized) · \(t.steps.count) actions · \(String(format: "%.1f s", t.duration))"
        if waited > 0 { s += String(format: ", %.1f s of it waiting for you", waited / 1000) }
        return s
    }

    static let clockNames = ["See", "Send", "Think", "Act", "App", "Check"]
    static let clockColors: [Color] = [P.ink3, P.ink3.opacity(0.5), P.canopy, P.canopyHi.opacity(0.6), P.sky, P.sky.opacity(0.45)]

    var legend: some View {
        HStack(spacing: 12) {
            ForEach(0..<6) { i in
                HStack(spacing: 4) {
                    RoundedRectangle(cornerRadius: Theme.Radius.bar).fill(Self.clockColors[i]).frame(width: 8, height: 8)
                    Text(Self.clockNames[i]).font(T.caption).foregroundStyle(P.ink2)
                }
            }
            HStack(spacing: 4) {
                Hatch().frame(width: 8, height: 8).clipShape(RoundedRectangle(cornerRadius: Theme.Radius.bar))
                Text("Waited for you").font(T.caption).foregroundStyle(P.ink2)
            }
        }
        .accessibilityHidden(true)
    }

    func actionRow(_ n: Int, _ s: Step, scale: Double) -> some View {
        let values = [s.see, s.send, s.think, s.act, s.app, s.check].map { $0 ?? 0 }
        let width: Double = 230
        return HStack(spacing: 10) {
            Text("\(n)").font(T.mono).foregroundStyle(P.ink3).frame(width: 16, alignment: .leading)
            VStack(alignment: .leading, spacing: 2) {
                Text(s.line).font(T.mono).foregroundStyle(P.ink).lineLimit(1)
                Text(s.text).font(T.caption).foregroundStyle(P.ink3).lineLimit(1)
            }
            .frame(minWidth: 120, idealWidth: 170, maxWidth: .infinity, alignment: .leading)
            Image(systemName: s.ok ? "checkmark" : "xmark").font(T.icon(9, .bold)).foregroundStyle(s.ok ? P.landed : P.cutaway)
            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 1) {
                    ForEach(0..<6) { i in
                        let w = max(0, values[i] / scale * width)
                        if w > 0 {
                            if i == 3, let waited = s.waitedMs, waited > 0 {
                                let ww = min(w, waited / scale * width)
                                HStack(spacing: 0) {
                                    RoundedRectangle(cornerRadius: Theme.Radius.bar).fill(Self.clockColors[3]).frame(width: max(1, w - ww))
                                    Hatch().frame(width: ww).clipShape(RoundedRectangle(cornerRadius: Theme.Radius.bar))
                                }
                            } else {
                                RoundedRectangle(cornerRadius: Theme.Radius.bar).fill(Self.clockColors[i]).frame(width: max(1.5, w))
                            }
                        }
                    }
                }
                .frame(width: width, height: 10, alignment: .leading)
                if let waited = s.waitedMs, waited > 0 {
                    Text(String(format: "waited %.1f s for you", waited / 1000)).font(T.icon(9.5, .regular)).foregroundStyle(P.hold)
                }
            }
            .help(zip(Self.clockNames, values).map { "\($0) \(Int($1)) ms" }.joined(separator: "  "))
            Text(String(format: "%.2f s", s.totalMs / 1000)).font(T.monoStrong.monospacedDigit()).foregroundStyle(P.ink)
                .fixedSize().frame(width: 58, alignment: .trailing)
        }
        .padding(.vertical, 9)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Action \(n), \(s.text), \(String(format: "%.1f", s.totalMs / 1000)) seconds: think \(Int(s.think ?? 0)) milliseconds, act \(Int(s.act ?? 0))")
    }
}

/// A tick or a cross in a soft circle; a dot while it runs.
struct ResultMark: View {
    let running: Bool, ok: Bool
    var body: some View {
        let color = running ? P.hold : ok ? P.landed : P.cutaway
        Image(systemName: running ? "ellipsis" : ok ? "checkmark" : "xmark").font(T.icon(11, .bold)).foregroundStyle(color)
            .frame(width: 26, height: 26).background(Circle().fill(color.opacity(0.14)))
            .accessibilityHidden(true)
    }
}

/// Amber diagonal stripes for time spent waiting on a confirmation.
struct Hatch: View {
    var body: some View {
        Canvas { ctx, size in
            ctx.fill(Path(CGRect(origin: .zero, size: size)), with: .color(P.hold.opacity(0.25)))
            var x: CGFloat = -size.height
            while x < size.width {
                var p = Path()
                p.move(to: CGPoint(x: x, y: size.height))
                p.addLine(to: CGPoint(x: x + size.height, y: 0))
                ctx.stroke(p, with: .color(P.hold), lineWidth: 1.6)
                x += 4
            }
        }
    }
}
