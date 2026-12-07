# Football-AI v2 owner guide

Football-AI is the NLKE application use case for sourced club knowledge and match chat. The Supporter tab uses Luna when configured. The English Predictor tab compares clubs and fixtures from verified league records and displays eligible calculated forecasts.

## Run and verify

Follow [local setup](README.md#run-locally). Build the packaged interfaces with `npm run build:release`. Run `python -m pytest -q files/pipeline/tests/test_predictor.py` from the project environment. Expect all Predictor checks to pass, including the pinned December forecast and its reopened source.

To preview, install the football pack into a fresh workspace and launch the checkout's server on an unused loopback port. Open `/predictor?project=predictor-review`. The pinned test clock in `tests/serve_reference.py` lets you ask “Forecast the next Liverpool match.” Expect three probabilities and a receipt link. Ask “What about their away form?” and reload to verify the same thread reopens.

## Cold-start Codex

Read [README.md](README.md), [recovery status](release/recovery-status.md), and the [approved integration record](release/approved-108-implementation.md). This checkout owns the UI and Python package. Use `files/pipeline/kg_rag_pipeline/predictor.py` to trace the chat path into the shared forecast model and receipt code. The checked-in `.wiki-source.json` pins the current sourcing contract. The next release check is to test the preview with current verified feeds and a fit valid for that month before merging the review branch.
