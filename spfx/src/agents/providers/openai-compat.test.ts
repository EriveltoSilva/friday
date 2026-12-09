import { FakeModel } from "../../testing/fake-model";
import type { CallInfo } from "../types";
import { type Endpoint, streamChat, TextCalls, toMessages } from "./openai-compat";

const endpoint = (model: FakeModel): Endpoint => ({ url: "https://api.deepseek.com/", headers: async () => ({}), fetch: model.fetch });

describe("streamChat", () => {
  it("yields the text and fills the tool calls and tokens", async () => {
    const model = new FakeModel([{ text: "Um momento.", calls: [{ name: "calculator", args: { expression: "2*3" } }] }]);
    const info: CallInfo = {};
    let text = "";
    const tools = [{ name: "calculator", description: "", parameters: {} }];
    for await (const piece of streamChat(endpoint(model), "deepseek-flash", "sistema", [], info, tools)) text += piece;

    expect(text).toBe("Um momento.");
    expect(info.toolCalls).toEqual([{ id: "call_0", name: "calculator", args: { expression: "2*3" } }]);
    expect(info.tokens).toBe(120);
    expect(model.requests[0].tools?.[0].function.name).toBe("calculator");
  });
});

describe("TextCalls", () => {
  it("holds back a tool call written in the text and reads it at the end", () => {
    const calls = new TextCalls(new Set(["calculator"]));
    const shown = calls.push("Vou calcular. <tool_") + calls.push('call>{"name": "calculator", "arguments": {"expression": "1+1"}}</tool_call>');
    const [rest, found] = calls.finish();
    expect(shown).toBe("Vou calcular. ");
    expect(rest).toBe("");
    expect(found).toEqual([{ id: "text0", name: "calculator", args: { expression: "1+1" } }]);
  });
});

describe("toMessages", () => {
  it("puts tool rounds in the OpenAI shape, with the reasoning DeepSeek asks back", () => {
    const messages = toMessages("sistema", [
      { role: "user", text: "Quanto é 2*3?" },
      { role: "model", text: "", tool_calls: [{ id: "c1", name: "calculator", args: { expression: "2*3" } }], reasoning: "somar" },
      { role: "tool", id: "c1", name: "calculator", result: { result: "6" } },
    ]);
    expect(messages[2]).toMatchObject({ role: "assistant", content: null, reasoning_content: "somar" });
    expect(messages[3]).toEqual({ role: "tool", tool_call_id: "c1", content: '{"result":"6"}' });
  });
});
