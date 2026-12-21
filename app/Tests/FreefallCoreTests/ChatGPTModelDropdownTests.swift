import Foundation
import Testing
@testable import FreefallCore

/// The ChatGPT plan gets a model drop-down like the other providers, with Terra selected by default.
@Suite struct ChatGPTModelDropdownTests {
    @Test func terraIsTheDefaultAndFirst() {
        let p = BrainLaunch.provider(named: ChatGPTPlan.providerName)
        #expect(p.defaultModel == "gpt-6.1-terra")
        #expect(BrainLaunch.models(for: p.vendor, current: p.defaultModel).first == "gpt-6.1-terra")
    }

    @Test func theListOffersTheOtherModelsAndLetsCodexDecide() {
        let list = BrainLaunch.models(for: "chatgpt", current: "gpt-6.1-terra")
        #expect(list == ["gpt-6.1-terra", "gpt-6.2-sol", "gpt-6-luna", "default"])
    }

    @Test func aSavedCustomChoiceIsKeptAtTheTop() {
        let list = BrainLaunch.models(for: "chatgpt", current: "my-custom")
        #expect(list.first == "my-custom" && list.contains("gpt-6.1-terra"))
    }

    @Test func theSpecPassedToTheBrainNamesTheModel() {
        #expect(BrainLaunch.spec(provider: ChatGPTPlan.providerName, model: "gpt-6.1-terra") == "chatgpt:gpt-6.1-terra")
        #expect(BrainLaunch.spec(provider: ChatGPTPlan.providerName, model: "") == "chatgpt:gpt-6.1-terra")
    }
}
