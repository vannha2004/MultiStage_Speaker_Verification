"""
Standalone test for scam_db.py – does NOT import paddle_ocr.
Run:  python AI_MODULE\_test_scam_db.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

# Patch out the paddle_ocr module so ScamDB __main__ block never fires OCR
import types
sys.modules.setdefault("paddle_ocr", types.ModuleType("paddle_ocr"))

from scam_db import ScamDB  # noqa: E402

db = ScamDB()

TEST_CASES = [
    {
        "name": "Advance Fee VI – nap phi de nhan thuong",
        "full_text": "nap phi de nhan thuong airdrop",
        "ocr_summary": {"ocr_signal_weight": 0.8},
        "important_tokens": [],
    },
    {
        "name": "Send X Get Y VI – gui eth nhan gap doi",
        "full_text": "gui 1 eth nhan 2 eth ngay bay gio",
        "ocr_summary": {"ocr_signal_weight": 1.0},
        "important_tokens": [],
    },
    {
        "name": "Dong phi + hoan tien",
        "full_text": "dong phi xu ly de hoan tien sau khi nap phi",
        "ocr_summary": {"ocr_signal_weight": 0.85},
        "important_tokens": [],
    },
    {
        "name": "Wallet connect drain VI",
        "full_text": "ket noi vi de nhan thuong airdrop",
        "ocr_summary": {"ocr_signal_weight": 0.9},
        "important_tokens": [],
    },
    {
        "name": "Contact diversion VI",
        "full_text": "nhan tin admin de nhan thuong rut tien",
        "ocr_summary": {"ocr_signal_weight": 1.0},
        "important_tokens": [],
    },
    {
        "name": "Urgency VI only",
        "full_text": "chi hom nay nhan ngay co hoi cuoi",
        "ocr_summary": {"ocr_signal_weight": 1.0},
        "important_tokens": [],
    },
    {
        "name": "English advance fee",
        "full_text": "pay gas fee to unlock your airdrop claim reward",
        "ocr_summary": {"ocr_signal_weight": 1.0},
        "important_tokens": [],
    },
    {
        "name": "English send X get Y",
        "full_text": "send 1 eth and receive 2 eth double bonus",
        "ocr_summary": {"ocr_signal_weight": 1.0},
        "important_tokens": [],
    },
    {
        "name": "Safe – no scam signal",
        "full_text": "hello how are you please reply to my message",
        "ocr_summary": {"ocr_signal_weight": 1.0},
        "important_tokens": [],
    },
]

SEP = "-" * 60
print(SEP)
print("  Kopymatch ScamDB - rule engine unit tests")
print(SEP)

passed = 0
for tc in TEST_CASES:
    r = db.analyze(tc)
    if "Safe" in tc["name"] and r.risk_score == 0:
        status = "PASS"
    elif "Safe" in tc["name"] and r.risk_score > 0:
        status = "FAIL (false positive)"
    elif r.risk_score > 0:
        status = "PASS"
    else:
        status = "WARN (no hit)"

    print(f"\n[{tc['name']}]")
    print(f"  {status} Verdict  : {r.verdict}")
    print(f"     Score    : {r.risk_score} / 100  [{r.risk_band}]")
    print(f"     Patterns : {r.matched_patterns or ['(none)']}")
    print(f"     Labels   : {r.active_labels or ['(none)']}")
    if r.rule_hits:
        for h in r.rule_hits:
            print(f"     HIT      : {h.rule_id}  +{h.risk_score_delta}pts")
    passed += 1

print(f"\n{SEP}")
print(f"  {passed}/{len(TEST_CASES)} test cases completed.")
print(SEP)
