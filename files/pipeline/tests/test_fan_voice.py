from kg_rag_pipeline.fan_voice import render

ANSWER = dict(response="We’re first.", mood="confident", facts=[dict(text="We’re first.", refs=["fd-1-2"])])


def test_voice_can_only_select_saved_source_rows():
    calls = []
    def model(key, instructions, data, schema):
        calls.append(data)
        return {"reaction":"I'm buzzing.", "indices":[0]} if len(calls)==1 else {"ok":True}
    reply = render("test","Liverpool",{},"How do you feel?",[["Hi","Hello"]],ANSWER,model)
    assert reply["response"] == "I'm buzzing. We’re first."
    assert reply["facts"][-1] == ANSWER["facts"][0]
    assert calls[0]["history"] == [["Hi","Hello"]]


def test_invalid_claim_reference_and_rejected_reaction_fall_back():
    for draft, ok in [({"reaction":"Great.", "indices":[99]}, True), ({"reaction":"We won.", "indices":[]}, False)]:
        values = iter([draft, {"ok":ok}])
        result = render("test","Liverpool",{},"Hi",[],ANSWER,lambda *args: next(values))
        assert result == dict(ANSWER, mode="offline")


def test_offline_does_not_need_network():
    assert render(None,"Liverpool",{},"Hi",[],ANSWER)["mode"] == "offline"


def test_rivals_share_a_region_but_keep_their_own_voice():
    from kg_rag_pipeline.fan_voice import voice_profile
    from kg_rag_pipeline.fan import LIBRARY
    def voice(name):
        return voice_profile(name, LIBRARY["profiles"].get(name, {}))
    assert voice("Everton")["region"] == voice("Liverpool")["region"] == "Scouse"
    assert voice("Liverpool")["club_vocabulary"] != voice("Everton")["club_vocabulary"]
    assert voice("Manchester City")["regional_examples"] == ["our kid", "nowt"]
    assert voice("Newcastle United")["region"] == "Geordie"
    assert voice("Real Betis")["regional_examples"] == []


def test_personal_reaction_can_omit_unrelated_evidence():
    values = iter([{"reaction":"Sound, la.", "indices":[]}, {"ok":True}])
    result = render("test", "Liverpool", {}, "Your opinion?", [], ANSWER, lambda *args: next(values))
    assert result["facts"] == [dict(text="Sound, la.", refs=[])]

def test_bournemouth_player_opinion_stays_in_the_thread():
    from kg_rag_pipeline.matchday import player_opinion, SQUAD_ROWS
    ask = lambda q,h: player_opinion(q,h,"PL-2026-1044","Bournemouth",[])
    first = ask("Who's the best player ever?", [])
    again = ask("Im asking for your opinion", [("Who's the best player ever?",first["response"])])
    assert first == again
    assert first["facts"][0]["refs"] == []
    current = ask("Who is our best current player?", [])
    assert SQUAD_ROWS[current["facts"][0]["refs"][0]]["team"] == "AFC Bournemouth"
    assert ask("Best player in the world?", []) is None


def test_implicit_current_pick_uses_season_squad():
    from kg_rag_pipeline.matchday import player_opinion
    answer = player_opinion("Who's our best right now?", [], "PL-2026-1044", "Bournemouth", [])
    assert answer["discussion"]["player"]["label"] == "Fraser Forster"
    assert answer["facts"][0]["refs"] == ["supporter-PL-2026-1044-8079"]
