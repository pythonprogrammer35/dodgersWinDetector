"""Tests for mlb_core (results, standings, promo status) and preview.py's safety check.

No network: MLB is mocked with respx using the real Sep-Oct 2026 schedule fixture,
which has final scores. The language model is replaced with a fake.
"""

from __future__ import annotations

import copy
import json
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
import respx

import kalshi_core as kc
import mlb_core
import preview

FIX = Path(__file__).parent / "fixtures"
SCHEDULE = json.loads((FIX / "mlb_schedule_2026_sep_oct.json").read_text())


@pytest.fixture(autouse=True)
def _fresh_cache(monkeypatch):
    kc.clear_cache()
    monkeypatch.delenv("PROMO_CODE", raising=False)
    yield
    kc.clear_cache()


def at(monkeypatch, when: datetime) -> None:
    """Pretend it's `when` (Pacific): MLB only returns games up to that date."""
    monkeypatch.setattr(kc, "_now", lambda: when)
    monkeypatch.setattr(kc, "_today_pacific", lambda: when.date())
    data = copy.deepcopy(SCHEDULE)
    data["dates"] = [d for d in data["dates"] if d["date"] <= when.date().isoformat()]
    respx.get(f"{kc.MLB_BASE}/schedule").respond(json=data)
    return data


def pt(y, m, d, hh=12, mm=0) -> datetime:
    return datetime(y, m, d, hh, mm, tzinfo=kc.PACIFIC)


# ------------------------------------------------------------------ last game


@respx.mock
def test_last_game_is_most_recent_final(monkeypatch):
    at(monkeypatch, pt(2026, 10, 16))
    out = mlb_core.last_game_result()
    assert out["available"] is True
    g = out["game"]
    assert (g["date"], g["opponent"], g["home"]) == ("2026-10-15", "Milwaukee Brewers", True)
    assert (g["dodgers_score"], g["opponent_score"], g["dodgers_won"]) == (4, 6, False)
    assert out["result"] == "L 4-6"


@respx.mock
def test_last_game_skips_unfinished_and_away_scores_are_flipped(monkeypatch):
    data = at(monkeypatch, pt(2026, 9, 26, 14))
    # Sep 26 @ Giants is in progress: the last *final* game is Sep 25 @ Giants,
    # a Dodgers 2-0 win (the Giants are the "home" team in MLB's data).
    data["dates"][-1]["games"][0]["status"] = {"abstractGameState": "Live", "detailedState": "In Progress"}
    respx.get(f"{kc.MLB_BASE}/schedule").respond(json=data)
    out = mlb_core.last_game_result()
    g = out["game"]
    assert (g["date"], g["home"], g["opponent"]) == ("2026-09-25", False, "San Francisco Giants")
    assert (g["dodgers_score"], g["opponent_score"], g["dodgers_won"]) == (2, 0, True)
    assert out["result"] == "W 2-0"


@respx.mock
def test_postponed_game_without_score_is_ignored(monkeypatch):
    data = at(monkeypatch, pt(2026, 10, 16))
    last = data["dates"][-1]["games"][0]
    last["status"] = {"abstractGameState": "Final", "detailedState": "Postponed"}
    last["teams"]["home"].pop("score")
    last["teams"]["away"].pop("score")
    respx.get(f"{kc.MLB_BASE}/schedule").respond(json=data)
    assert mlb_core.last_game_result()["game"]["date"] == "2026-10-14"


@respx.mock
def test_no_recent_games(monkeypatch):
    monkeypatch.setattr(kc, "_today_pacific", lambda: date(2026, 9, 1))
    respx.get(f"{kc.MLB_BASE}/schedule").respond(json={"dates": []})
    assert mlb_core.last_game_result()["available"] is False


# ------------------------------------------------------------------ promo


@respx.mock
def test_promo_active_day_after_home_win(monkeypatch):
    # Oct 3 home W 5-3, Oct 4 home L 2-3: the loss doesn't cancel the win's code.
    at(monkeypatch, pt(2026, 10, 4, 21))
    out = mlb_core.promo_status()
    assert out["active"] is True
    assert out["code"] == "DODGERSWIN"
    assert out["valid_until"] == "2026-10-04T23:59:59-07:00"
    assert out["unlocked_by"]["date"] == "2026-10-03"
    assert out["how_to_redeem"]


@respx.mock
def test_promo_expires_after_midnight_next_day(monkeypatch):
    at(monkeypatch, pt(2026, 10, 5, 0, 1))
    out = mlb_core.promo_status()
    assert out["active"] is False
    assert out["code"] is None
    assert "expired" in out["reason"]


@respx.mock
def test_away_wins_never_unlock_a_code(monkeypatch):
    # Sep 25 @ Giants is a Dodgers win, but away. The last home win is Sep 22
    # (Sep 23-24 were home losses), whose code expired Sep 23 -> nothing active.
    at(monkeypatch, pt(2026, 9, 25, 22))
    assert mlb_core.last_game_result()["game"]["dodgers_won"] is True
    out = mlb_core.promo_status()
    assert out["active"] is False
    assert out["unlocked_by"]["date"] == "2026-09-22"


@respx.mock
def test_doubleheader_wins_share_one_expiry(monkeypatch):
    data = at(monkeypatch, pt(2026, 9, 20, 22))
    first = data["dates"][0]["games"][0]  # Sep 20 home W 3-1
    second = copy.deepcopy(first)
    second.update(gamePk=999, gameNumber=2, gameDate="2026-09-21T01:10:00Z")
    second["teams"]["home"]["score"], second["teams"]["away"]["score"] = 6, 2
    data["dates"][0]["games"].append(second)
    respx.get(f"{kc.MLB_BASE}/schedule").respond(json=data)
    out = mlb_core.promo_status()
    assert out["active"] is True
    assert out["unlocked_by"]["game_number"] == 2
    assert out["valid_until"] == "2026-09-21T23:59:59-07:00"


@respx.mock
def test_promo_code_comes_from_env(monkeypatch):
    monkeypatch.setenv("PROMO_CODE", "NEWCODE26")
    at(monkeypatch, pt(2026, 10, 4))
    assert mlb_core.promo_status()["code"] == "NEWCODE26"


# ------------------------------------------------------------------ standings


@respx.mock
def test_season_standings(monkeypatch):
    monkeypatch.setattr(kc, "_today_pacific", lambda: date(2026, 12, 4))
    respx.get(f"{kc.MLB_BASE}/standings").respond(json={"records": [{"teamRecords": [
        {"team": {"id": 137}, "wins": 80, "losses": 82},
        {"team": {"id": 119}, "wins": 100, "losses": 62, "winningPercentage": ".617",
         "divisionRank": "1", "gamesBack": "-", "streak": {"streakCode": "W3"},
         "records": {"splitRecords": [
             {"type": "home", "wins": 51, "losses": 30},
             {"type": "lastTen", "wins": 8, "losses": 2}]}},
    ]}]})
    out = mlb_core.season_standings()
    assert out["season"] == 2026
    assert (out["record"], out["home_record"], out["last_ten"], out["streak"]) == ("100-62", "51-30", "8-2", "W3")


def test_season_is_last_year_before_march(monkeypatch):
    monkeypatch.setattr(kc, "_today_pacific", lambda: date(2027, 2, 10))
    assert mlb_core.current_season() == 2026


# ------------------------------------------------------------------ preview check

GAME = {"game_pk": 1, "opponent": "Atlanta Braves", "start_time_utc": "2027-03-26T02:10:00+00:00",
        "start_time_pacific": "2027-03-25T19:10:00-07:00", "when": "Thursday, March 25, 2027 at 7:10 PM Pacific"}
WITH_ODDS = {"prob": {"available": True, "dodgers_win_percent": 62.0, "game": GAME},
             "promo": {"available": True, "active": False}}
NO_ODDS = {"prob": {"available": False, "game": GAME}, "promo": {"available": True, "active": False}}
CODE_ACTIVE = {"prob": WITH_ODDS["prob"], "promo": {
    "available": True, "active": True, "code": "DODGERSWIN",
    "valid_until": "2027-03-25T23:59:59-07:00", "valid_until_text": "Thursday, March 25 at 11:59 PM Pacific"}}


@pytest.mark.parametrize("text", [
    "The Dodgers host the Braves on March 25. Kalshi gives them a 62% chance to win.",
    "Dodgers vs. Braves, March 25: Kalshi traders see 61.8 percent odds.",
    "The Braves visit LA on March 25, with Atlanta at 38% on Kalshi.",
])
def test_check_accepts_text_that_matches_the_data(text):
    assert preview.check_text(text, WITH_ODDS) is None


@pytest.mark.parametrize("text, why", [
    ("The Dodgers host the Braves on March 25 with a 70% chance to win.", "Kalshi says 62.0%"),
    ("The Dodgers host the Padres on March 25 with a 62% chance to win.", "opponent"),
    ("The Dodgers host the Braves on June 15 with a 62% chance to win.", "June"),
    ("The Dodgers host the Braves on March 25. Use code DODGERSWIN for Panda Express!", "DODGERSWIN"),
    ("Braves.", "too short"),
])
def test_check_rejects_invented_facts(text, why):
    assert why in preview.check_text(text, WITH_ODDS)


TBD_GAME = {**GAME, "start_time_tbd": True, "start_time_utc": "2027-03-25T10:33:00+00:00",
            "start_time_pacific": "2027-03-25T03:33:00-07:00",
            "when": "Thursday, March 25, 2027, start time TBD"}
TBD = {"prob": {"available": False, "game": TBD_GAME}, "promo": {"available": True, "active": False}}


def test_check_rejects_clock_time_when_start_is_tbd():
    assert "TBD" in preview.check_text("The Dodgers host the Braves on March 25 at 3:33 AM.", TBD)
    assert preview.check_text("The Dodgers host the Braves on March 25; start time TBD.", TBD) is None
    assert "TBD" in preview.template_text(TBD) and "3:33" not in preview.template_text(TBD)


def test_check_rejects_wrong_clock_time():
    assert "7:10" in preview.check_text("The Dodgers host the Braves on March 25 at 6:05 PM, 62% on Kalshi.", WITH_ODDS)
    assert preview.check_text("The Dodgers host the Braves on March 25 at 7:10 PM, 62% on Kalshi.", WITH_ODDS) is None


def test_check_rejects_odds_when_no_market():
    assert "no Kalshi probability" in preview.check_text(
        "The Dodgers host the Braves on March 25 and are 55% favorites.", NO_ODDS)
    assert preview.check_text(
        "The Dodgers host the Braves on March 25; Kalshi hasn't opened a market yet.", NO_ODDS) is None


def test_check_allows_the_active_code():
    text = ("The Dodgers host the Braves on March 25 at 62% on Kalshi. "
            "Code DODGERSWIN is good until 11:59 PM tonight.")
    assert preview.check_text(text, CODE_ACTIVE) is None


def test_template_states_only_known_facts():
    assert preview.template_text(NO_ODDS) == (
        "The Dodgers host the Atlanta Braves on Thursday, March 25, 2027 at 7:10 PM Pacific. "
        "Kalshi hasn't opened a market for this game yet, so there are no odds to report.")
    assert "62% chance" in preview.template_text(WITH_ODDS)
    assert "Code DODGERSWIN" in preview.template_text(CODE_ACTIVE)
    for facts in (NO_ODDS, WITH_ODDS, CODE_ACTIVE):
        assert preview.check_text(preview.template_text(facts), facts) is None


# ------------------------------------------------------------------ generate / cache


def fake_model(monkeypatch, result):
    monkeypatch.setattr(preview, "gather_facts", lambda: WITH_ODDS)
    monkeypatch.setattr(kc, "_now", lambda: pt(2027, 3, 25, 9))

    async def _ai_text():
        if isinstance(result, BaseException):
            raise result
        return result

    monkeypatch.setattr(preview, "_ai_text", _ai_text)


def test_generate_keeps_good_ai_text(monkeypatch):
    fake_model(monkeypatch, "The Dodgers host the Braves on March 25, and Kalshi gives them a 62% chance.")
    out = preview.generate()
    assert (out["available"], out["source"]) == (True, "ai")
    assert out["win_percent"] == 62.0


def test_generate_falls_back_to_template_on_bad_text(monkeypatch):
    fake_model(monkeypatch, "The Dodgers host the Braves on March 25 as 90% favorites.")
    out = preview.generate()
    assert (out["available"], out["source"]) == (True, "template")
    assert "62% chance" in out["text"]


def test_generate_unavailable_when_model_unreachable(monkeypatch):
    fake_model(monkeypatch, ExceptionGroup("mcp", [ConnectionError("refused")]))
    out = preview.generate()
    assert out["available"] is False
    assert "Ollama isn't running" in out["reason"]


def test_is_stale():
    now = pt(2027, 3, 25, 12)
    fresh = {"available": True, "generated_at": (now - timedelta(minutes=10)).isoformat(),
             "game_start_utc": GAME["start_time_utc"]}
    assert preview.is_stale(None, now)
    assert not preview.is_stale(fresh, now)
    assert preview.is_stale({**fresh, "generated_at": (now - timedelta(minutes=61)).isoformat()}, now)
    assert preview.is_stale(fresh, pt(2027, 3, 25, 19, 15))  # previewed game has started
    failed = {"available": False, "generated_at": (now - timedelta(minutes=3)).isoformat()}
    assert not preview.is_stale(failed, now)
    assert preview.is_stale({**failed, "generated_at": (now - timedelta(minutes=6)).isoformat()}, now)
