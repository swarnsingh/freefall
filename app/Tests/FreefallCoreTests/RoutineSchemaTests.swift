import Foundation
import Testing
@testable import FreefallCore

/// Schema v2 of a saved routine: slot, expect and version pass through the client
/// untouched, and a version 1 plan keeps its exact wire form.
@Suite struct RoutineSchemaTests {
    @Test func versionOnePlanRoundTripsWithoutNewKeys() throws {
        let json = #"{"request":"search for Jev","target":"FixtureApp","steps":[{"action":"press","role":"AXButton","label":"Search"}]}"#
        let plan = try JSONDecoder().decode(RoutinePlan.self, from: Data(json.utf8))
        #expect(plan.version == nil && plan.steps[0].slot == nil && plan.steps[0].expect == nil)
        let out = String(decoding: try JSONEncoder().encode(plan), as: UTF8.self)
        #expect(!out.contains("version") && !out.contains("slot") && !out.contains("expect"))
    }

    @Test func versionTwoKeepsSlotAndExpect() throws {
        let json = #"{"request":"make a new note saying [body]","target":"Notes","version":2,"steps":[{"action":"press","role":"AXButton","label":"New Note","expect":{"appears":{"role":"AXTextArea"}}},{"action":"type","role":"AXTextArea","label":"Body","slot":"body","expect":{"focused_value_contains":"slot:body"}}]}"#
        let plan = try JSONDecoder().decode(RoutinePlan.self, from: Data(json.utf8))
        #expect(plan.version == 2 && plan.steps[1].slot == "body" && plan.steps[0].expect != nil)
        let again = try JSONDecoder().decode(RoutinePlan.self, from: try JSONEncoder().encode(plan))
        #expect(again == plan)
        let out = String(decoding: try JSONEncoder().encode(plan), as: UTF8.self)
        #expect(out.contains("slot:body") && out.contains("\"version\":2"))
    }
}
