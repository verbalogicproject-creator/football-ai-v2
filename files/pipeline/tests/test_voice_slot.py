from kg_rag_pipeline import voice_slot


def test_fact_is_inserted_once_with_original_reference():
    fact = {"text": "We drew 1-1 away.", "refs": ["original"]}

    def call(_, instruction, data, schema):
        if instruction == voice_slot.FRAME:
            return {"before": "I'd take it.", "after": ""}
        return {"ok": True}

    result = voice_slot.render(
        "test", call, None, "Arsenal", "Result?", {"facts": [fact]}, []
    )
    assert result["facts"] == [{"text": "I'd take it.", "refs": []}, fact]
    assert result["response"].count("1-1") == 1


def test_social_reaction_receives_context_and_has_no_citation():
    def call(_, instruction, data, schema):
        assert data["verified_context"] == ["Away draw."]
        return (
            {"reply": "I'll take it."}
            if instruction == voice_slot.SOCIAL
            else {"ok": True}
        )

    result = voice_slot.render(
        "test",
        call,
        None,
        "Arsenal",
        "Happy?",
        {"facts": []},
        ["Away draw."],
        social=True,
    )
    assert result["facts"] == [{"text": "I'll take it.", "refs": []}]


def test_empty_or_rejected_additions_preserve_fact_without_authorship_credit():
    fact = {"text": "We won.", "refs": ["original"]}
    for addition in ("", "We dominated them."):

        def call(_, instruction, data, schema):
            return (
                {"before": "", "after": addition}
                if instruction == voice_slot.FRAME
                else {"ok": False}
            )

        result = voice_slot.render(
            "test", call, None, "Arsenal", "Score?", {"facts": [fact]}, []
        )
        assert result["mode"] == "offline" and result["facts"] == [fact]
