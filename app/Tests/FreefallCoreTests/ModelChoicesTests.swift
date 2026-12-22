import Testing
@testable import FreefallCore

@Suite struct ModelChoicesTests {
    @Test func everyProviderOffersItsDefaultModel() {
        for p in BrainLaunch.providers where p.vendor != "fake" {
            #expect(BrainLaunch.models(for: p.vendor, current: p.defaultModel).contains(p.defaultModel),
                    "\(p.name) has no drop-down choice for its default")
        }
    }

    @Test func aModelInUseStaysInTheListAtTheTop() {
        let list = BrainLaunch.models(for: "anthropic", current: "claude-custom-9")
        #expect(list.first == "claude-custom-9")
        #expect(list.contains("claude-sonnet-5-5"))
    }

    @Test func thePlanOffersSonnet() {
        let p = BrainLaunch.provider(named: "Claude plan with Terra fallback")
        #expect(p.defaultModel == "sonnet")
        #expect(BrainLaunch.models(for: p.vendor, current: p.defaultModel).first == "sonnet")
    }

    @Test func customEntryIsExplicitAndPreservesValidProviderIDs() {
        #expect(BrainLaunch.customModelID("  my-future-model  ") == "my-future-model")
        #expect(BrainLaunch.customModelID("qwen3-vl:4b-instruct") == "qwen3-vl:4b-instruct")
        #expect(BrainLaunch.customModelID("  ") == nil)
        #expect(BrainLaunch.customModelID("two models") == nil)
    }
}
