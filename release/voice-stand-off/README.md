# Premier League supporter voice stand-off

The second trial uses the same exam with `--slot`. Run `python scripts/voice-stand-off.py qwen-q4 llama32-3b --slot --router ../../worker-router --output release/voice-stand-off/slot-results` in the WSL worker environment. On factual turns the application inserts the exact saved answer between two optional strings. On social turns the model receives the question, club and last verified answer, and returns one opinion. The validator sees the model's additions and the verified context. Empty additions receive no authorship credit. A fourth validator probe adds an unsupported claim about hanging on for the last ten minutes. The trial writes a separate results directory and does not select a production provider.

The frozen exam contains six development conversations and six held-out conversations. Each has four English turns. The harness supplies a verified answer or marks a social turn, gives each candidate its own delivered dialogue history, and attaches source references in application code. The fixture keys n and m refer to the November and March rows in the versioned football fixture release. Club and claim pairs refer to the bundled Premier League research edition.

The five candidates use one generation prompt, one semantic audit prompt, one span schema and the same deterministic checks. The audit is a separate inference by the serving model. Each local combination therefore runs entirely on the local machine. The audit is independent of the generation call but shares its model weights. Planted false answers measure that limitation. There is no candidate-specific prompt tuning. Settings are frozen from the first development turn through qualification. Linux runs one GPU worker at a time. Local models use their own registered chat templates, seed 42, a 4096-token context and a 512-token output limit. The hosted reference uses the existing Luna Responses client. Cold startup includes hash verification and loading. Warm measurements include generation, validation, and fallback where applicable.

Run from Football-AI. Configure the existing server credential for the hosted reference. The raw result files contain the public test data and generated replies.

```sh
# WSL, using the existing Linux worker-router environment
python scripts/voice-stand-off.py liquid llama32-3b gemma qwen-q4 --router ../../worker-router --output release/voice-stand-off/results

# Football-AI environment, with FOOTBALL_DATA_ENV_FILE or OPENAI_API_KEY configured
python scripts/voice-stand-off.py gpt-6-luna --output release/voice-stand-off/results
python scripts/review-voice-stand-off.py release/voice-stand-off/results .runtime/voice-review
```

Read blind.json before opening key.json. Each anonymous thread includes the delivered wording, the expected answer and fallback flags. Inspect the raw draft in the candidate result file when investigating a rejection. A passing candidate needs complete grounded coverage, all three corruptions rejected and at least 20 authored turns out of 24. The latency target is a warm end-to-end p95 of five seconds.

The phone launcher uses a separate workspace and enables the new voice only for Premier League turns in project english-voice. Other projects continue through their existing voice path. Open /?project=english-voice on the selected host and port. A local worker uses a private loopback endpoint created by the WSL worker-router. Its credential remains inside the launcher process.

```sh
python scripts/serve-voice-pilot.py --model gpt-6-luna --host 127.0.0.1 --port 8030
```

### Phi prompt comparison

The Phi-only trial keeps the app-owned fact slot, GGUF, seed, context and output limit fixed. The `greedy` profile sets author temperature to zero. The `examples` profile also gives the author and validator short examples in their system messages. Both profiles record a rendered chat template, four original corruption probes and four extra validator controls. The original baseline is in `slot-results/phi-4-mini.json`.

```sh
for profile in greedy examples; do
  python scripts/voice-stand-off.py phi-4-mini --slot --router ../../worker-router \
    --gguf /mnt/c/Users/eyaln/Downloads/Phi-4-mini-instruct.Q8_0.gguf \
    --phi-profile "$profile" --output "release/voice-stand-off/phi-$profile"
done
```
