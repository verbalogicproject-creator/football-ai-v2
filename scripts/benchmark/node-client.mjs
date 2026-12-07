import OpenAI from "openai";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { performance } from "node:perf_hooks";

const start = performance.now();
const result = { status: null, answer: "", finish_reason: null, usage: null, first_answer_s: null, error: null };
const input = JSON.parse(readFileSync(0, "utf8"));
const client = new OpenAI({
  apiKey: process.env.NVIDIA_API_KEY,
  baseURL: input.base,
  maxRetries: 0,
  timeout: input.timeout * 1000,
  logLevel: "off",
  fetch: async (url, options) => {
    const body = options.body;
    result.serialized_sha256 = createHash("sha256").update(body).digest("hex");
    result.sent_payload = JSON.parse(body);
    const response = await fetch(url, options);
    result.status = response.status;
    return response;
  },
});
try {
  const stream = await client.chat.completions.create(input.payload, {
    signal: AbortSignal.timeout(input.timeout * 1000),
  });
  for await (const chunk of stream) {
    const first = chunk.choices?.[0];
    const content = first?.delta?.content;
    if (typeof content === "string" && content) {
      if (result.first_answer_s === null) result.first_answer_s = (performance.now() - start) / 1000;
      result.answer += content;
    }
    if (first?.finish_reason) result.finish_reason = first.finish_reason;
    if (chunk.usage) result.usage = chunk.usage;
  }
} catch (error) {
  result.error = error.name;
  if (error.code && /^[\w-]{1,80}$/.test(error.code)) result.error += "/" + error.code;
}
result.elapsed_s = (performance.now() - start) / 1000;
process.stdout.write(JSON.stringify(result));
