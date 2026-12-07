from kg_rag_pipeline import voice_slot


def test_scorer_gap_preserves_app_answer_before_generation():
    answer = dict(response="The saved record doesn't name the scorer.",
                  facts=[dict(text="The saved record doesn't name the scorer.", refs=["match"])])
    def invented_scorer(*args):
        raise AssertionError("A missing scorer must never reach voice generation")
    reply = voice_slot.render("phi", invented_scorer, None, "Fulham", "Who scored?", answer, [])
    assert reply["facts"] == answer["facts"]
    assert reply["response"] == answer["response"]
    assert reply["persona"]["voice_status"] == "protected_gap"


def test_nickname_preference_can_still_be_spoken():
    preferred = ("I love the Cottagers nickname because it reminds me of the cozy, "
                 "homey feeling of our local pubs and community.")
    def supporter(_, instructions, data, schema):
        return {"ok": True} if instructions == voice_slot.CHECK else {"reply": preferred}
    result = voice_slot.render("phi", supporter, None, "Fulham", "Why do you like that nickname?",
                               dict(response="", facts=[], mood="neutral"), ["the Cottagers"], social=True)
    assert result["response"] == preferred
    assert result["facts"] == [dict(text=preferred, refs=[])]


def test_saved_family_visit_invention_rejected_even_if_judge_would_accept():
    def permissive_judge(*args):
        return {"ok": True}
    assert not voice_slot.acceptable(permissive_judge, None, {},
                                    ["I remember watching a match there with my family."])
