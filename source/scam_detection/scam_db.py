"""
scam_db.py  –  Step 3 of the Kopymatch Giveaway/Airdrop Fake pipeline.

Pipeline:
  (1) paddle_ocr.py  → OCR text + important_tokens
  (2) rule_engine    → rule hits  (labels, risk_score_delta, tags)
  (3) THIS MODULE    → maps rule hits to high-level scam patterns
                       and produces a final ScamDB verdict.

Usage (standalone):
    python scam_db.py

Usage (import):
    from scam_db import ScamDB
    db = ScamDB()
    result = db.analyze(ocr_output)   # ocr_output is the dict from paddle_ocr.process_image()
"""

from __future__ import annotations

import os
import re
import json
import unicodedata
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any

import yaml

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
_THIS_DIR = Path(__file__).parent
_RULES_DIR = _THIS_DIR / "kopymatch_rule_store" / "kopymatch_rule_store" / "rules"
_TAXONOMY_PATH = _THIS_DIR / "kopymatch_rule_store" / "kopymatch_rule_store" / "taxonomy.yml"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _strip_accents(text: str) -> str:
    """Normalize accented Vietnamese characters to ASCII, lowercase."""
    nfkd = unicodedata.normalize("NFKD", text)
    ascii_bytes = nfkd.encode("ascii", "ignore")
    return ascii_bytes.decode("ascii").lower()


def _flatten_text(ocr_output: dict[str, Any]) -> str:
    """Return the full OCR text, accent-stripped and lowercased."""
    raw = ocr_output.get("full_text", "")
    return _strip_accents(raw)


def _collect_fields(ocr_output: dict[str, Any]) -> dict[str, str]:
    """
    Build a field-map consumed by the rule conditions:
      field=content  → stripped full text
      field=handle   → space-joined handles from important_tokens
      field=domain   → space-joined domains
      field=url      → space-joined urls
    Metadata flags are not evaluated here (no external lookups in step 3).
    """
    tokens: list[dict] = ocr_output.get("important_tokens", [])
    by_type: dict[str, list[str]] = {}
    for t in tokens:
        by_type.setdefault(t["type"], []).append(t["value"])

    full_stripped = _flatten_text(ocr_output)
    return {
        "content":  full_stripped,
        "text":     full_stripped,
        "ocr_text": full_stripped,
        "handle":   " ".join(by_type.get("handle", [])).lower(),
        "domain":   " ".join(by_type.get("domain", [])).lower(),
        "url":      " ".join(by_type.get("url", [])).lower(),
        "wallet":   " ".join(by_type.get("wallet", [])).lower(),
    }


# ---------------------------------------------------------------------------
# Condition evaluators
# ---------------------------------------------------------------------------

class _ConditionEvaluator:
    """Stateless evaluator for a single condition node from a YAML rule."""

    def __init__(self, fields: dict[str, str], active_labels: set[str]):
        self._fields = fields
        self._active_labels = active_labels

    def evaluate(self, condition: dict[str, Any]) -> bool:
        ctype = condition.get("type")

        if ctype == "regex":
            return self._eval_regex(condition)
        if ctype == "keyword_set":
            return self._eval_keyword_set(condition)
        if ctype == "has_label":
            return condition.get("value", "") in self._active_labels
        if ctype in ("entity_present", "registry_lookup", "metadata_flag"):
            # External-verification checks are skipped in step 3.
            return False
        if ctype == "any_of":
            return any(self.evaluate(r) for r in condition.get("rules", []))
        if ctype == "all_of":
            return all(self.evaluate(r) for r in condition.get("rules", []))

        return False

    # -- helpers --

    def _get_field(self, condition: dict) -> str:
        return self._fields.get(condition.get("field", "content"), "")

    def _eval_regex(self, condition: dict) -> bool:
        text = self._get_field(condition)
        pattern = condition.get("pattern", "")
        try:
            return bool(re.search(pattern, text))
        except re.error:
            return False

    def _eval_keyword_set(self, condition: dict) -> bool:
        text = self._get_field(condition)
        keywords: list[str] = condition.get("keywords", [])
        min_match: int = condition.get("min_match", 1)
        count = sum(1 for kw in keywords if _strip_accents(kw) in text)
        return count >= min_match


# ---------------------------------------------------------------------------
# Rule loader
# ---------------------------------------------------------------------------

@dataclass
class _Rule:
    id: str
    version: int
    status: str
    module: str
    category: str
    severity: str
    priority: int
    applies_to: list[str]
    conditions: dict[str, Any]
    risk_score_delta: int
    labels: list[str]
    tags: list[str]
    reason_template: str


def _load_rules(rules_dir: Path) -> list[_Rule]:
    rules: list[_Rule] = []
    for yml_file in sorted(rules_dir.glob("*.yml")):
        with open(yml_file, encoding="utf-8") as f:
            data = yaml.safe_load(f)
        for r in data.get("rules", []):
            if r.get("status") != "active":
                continue
            signals = r.get("signals", {})
            rules.append(_Rule(
                id=r["id"],
                version=r.get("version", 1),
                status=r["status"],
                module=r.get("module", ""),
                category=r.get("category", ""),
                severity=r.get("severity", "low"),
                priority=r.get("priority", 0),
                applies_to=r.get("applies_to", []),
                conditions=r.get("conditions", {}),
                risk_score_delta=signals.get("risk_score_delta", 0),
                labels=signals.get("labels", []),
                tags=signals.get("tags", []),
                reason_template=r.get("reason_template", ""),
            ))
    # Highest priority evaluated first
    rules.sort(key=lambda x: x.priority, reverse=True)
    return rules


# ---------------------------------------------------------------------------
# High-level Scam Pattern taxonomy
# ---------------------------------------------------------------------------

# Maps a set of labels → canonical scam pattern name.
# Order matters: first match wins.
_PATTERN_MAP: list[tuple[frozenset[str], str]] = [
    # --- Original crypto/giveaway patterns ---
    (frozenset({"advance_fee_reward"}),           "advance_fee_scam"),
    (frozenset({"recovery_refund_bait"}),         "recovery_refund_scam"),
    (frozenset({"send_x_get_y"}),                 "send_x_get_y_giveaway"),
    (frozenset({"wallet_drain_risk"}),            "wallet_drain_attack"),
    (frozenset({"connect_wallet_risk"}),          "wallet_connect_drain"),
    (frozenset({"impersonation_brand"}),          "brand_impersonation"),
    (frozenset({"fake_support_admin"}),           "fake_support_scam"),
    (frozenset({"off_platform_contact"}),         "contact_diversion"),
    (frozenset({"official_source_mismatch"}),     "official_source_spoof"),
    (frozenset({"suspicious_domain",
                "suspicious_url_structure"}),     "phishing_url"),
    (frozenset({"fake_airdrop"}),                 "fake_airdrop_generic"),
    (frozenset({"fake_giveaway"}),                "fake_giveaway_generic"),
    (frozenset({"urgency_pressure"}),             "urgency_pressure_tactic"),
    # --- Vietnamese phone/social scam patterns ---
    (frozenset({"fake_police"}),                  "gia_danh_cong_an"),
    (frozenset({"government_impersonation"}),     "gia_danh_co_quan_nha_nuoc"),
    (frozenset({"fake_bank_staff"}),              "gia_mao_nhan_vien_ngan_hang"),
    (frozenset({"money_transfer_scam"}),          "lua_dao_chuyen_tien"),
    (frozenset({"deposit_scam"}),                 "lua_dao_dat_coc"),
    (frozenset({"ecommerce_scam"}),               "lua_dao_thuong_mai_dien_tu"),
    (frozenset({"fake_prize"}),                   "lua_dao_trung_thuong"),
    (frozenset({"fake_delivery"}),                "lua_dao_giao_hang_gia"),
    (frozenset({"identity_theft"}),               "lua_dao_danh_cap_danh_tinh"),
    (frozenset({"cccd_scam"}),                    "lua_dao_cccd"),
    (frozenset({"sim_lock_scam"}),                "lua_dao_khoa_sim"),
    (frozenset({"personal_info_theft"}),          "thu_thap_thong_tin_ca_nhan"),
    (frozenset({"fake_job"}),                     "lua_dao_viec_lam"),
    (frozenset({"fake_recruitment"}),             "lua_dao_tuyen_dung"),
    (frozenset({"fake_loan"}),                    "lua_dao_vay_von"),
    (frozenset({"fake_relative"}),                "gia_mao_nguoi_than"),
    (frozenset({"fake_charity"}),                 "lua_dao_tu_thien"),
    (frozenset({"sextortion"}),                   "tong_tien_phat_tan_hinh_anh"),
    (frozenset({"fake_doctor"}),                  "gia_mao_bac_si"),
    (frozenset({"fire_safety_scam"}),             "lua_dao_pccc"),
    (frozenset({"customs_scam"}),                 "lua_dao_hai_quan"),
    (frozenset({"insurance_scam"}),               "lua_dao_bao_hiem"),
    (frozenset({"malware"}),                      "cai_dat_ung_dung_doc_hai"),
    (frozenset({"screen_share_scam"}),            "chiem_quyen_man_hinh"),
    (frozenset({"phishing_website"}),             "trang_web_gia_mao"),
    (frozenset({"ewallet_scam"}),                 "lua_dao_vi_dien_tu"),
    (frozenset({"fake_investment"}),              "lua_dao_dau_tu"),
    (frozenset({"romance_scam"}),                 "lua_dao_tinh_cam"),
    (frozenset({"pig_butchering"}),               "lua_dao_pig_butchering"),
    (frozenset({"otp_theft"}),                    "danh_cap_ma_otp"),
    (frozenset({"seed_phrase_theft"}),            "danh_cap_seed_phrase"),
    (frozenset({"credential_theft"}),             "danh_cap_thong_tin_dang_nhap"),
    (frozenset({"fake_support"}),                 "gia_mao_ho_tro_khach_hang"),
    (frozenset({"regulatory_scam"}),              "lua_dao_quy_dinh_phap_luat"),
    (frozenset({"loan_scam"}),                    "lua_dao_cho_vay"),
    (frozenset({"emotional_manipulation"}),       "thao_tung_cam_xuc"),
]

_RISK_BANDS: list[tuple[int, int, str]] = [
    (0,  39,  "safe"),
    (40, 59,  "suspicious"),
    (60, 84,  "high_risk"),
    (85, 100, "likely_scam"),
]


# ---------------------------------------------------------------------------
# Public result dataclass
# ---------------------------------------------------------------------------

@dataclass
class RuleHit:
    rule_id: str
    category: str
    severity: str
    priority: int
    risk_score_delta: int
    labels: list[str]
    tags: list[str]
    reason: str


@dataclass
class ScamDBResult:
    ocr_text_stripped: str
    risk_score: int
    risk_band: str
    matched_patterns: list[str]
    rule_hits: list[RuleHit]
    active_labels: list[str]
    verdict: str

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["rule_hits"] = [asdict(h) for h in self.rule_hits]
        return d

    def to_json(self, **kwargs) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, **kwargs)


# ---------------------------------------------------------------------------
# Main Engine
# ---------------------------------------------------------------------------

class ScamDB:
    """
    Lightweight rule-based scam pattern matcher for the Kopymatch pipeline.

    Parameters
    ----------
    rules_dir  : path to the YAML rules directory
    taxonomy   : path to taxonomy.yml (used for risk-band config if present)
    """

    def __init__(
        self,
        rules_dir: Path | str = _RULES_DIR,
        taxonomy: Path | str = _TAXONOMY_PATH,
    ):
        self._rules = _load_rules(Path(rules_dir))
        self._taxonomy = self._load_taxonomy(Path(taxonomy))

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def analyze(self, ocr_output: dict[str, Any]) -> ScamDBResult:
        """
        Analyze the output dict from paddle_ocr.process_image() and return
        a ScamDBResult with rule hits, risk score, and matched scam patterns.

        Parameters
        ----------
        ocr_output : dict produced by paddle_ocr.process_image()
        """
        fields = _collect_fields(ocr_output)
        ocr_weight = ocr_output.get("ocr_summary", {}).get("ocr_signal_weight", 1.0)

        # Pass 1 – evaluate all rules, accumulate labels first
        hits: list[RuleHit] = []
        active_labels: set[str] = set()

        for rule in self._rules:
            if not self._applies(rule, ocr_output):
                continue
            evaluator = _ConditionEvaluator(fields, active_labels)
            if self._evaluate_conditions(rule.conditions, evaluator):
                hit = RuleHit(
                    rule_id=rule.id,
                    category=rule.category,
                    severity=rule.severity,
                    priority=rule.priority,
                    risk_score_delta=rule.risk_score_delta,
                    labels=rule.labels,
                    tags=rule.tags,
                    reason=rule.reason_template,
                )
                hits.append(hit)
                active_labels.update(rule.labels)

        # Score – apply ocr confidence weight, then clamp to [0, 100]
        raw_score = sum(h.risk_score_delta for h in hits)
        score = int(min(100, max(0, raw_score * ocr_weight)))

        risk_band = self._band(score)
        matched_patterns = self._map_patterns(active_labels)
        verdict = self._build_verdict(score, risk_band, matched_patterns)

        return ScamDBResult(
            ocr_text_stripped=fields["content"],
            risk_score=score,
            risk_band=risk_band,
            matched_patterns=matched_patterns,
            rule_hits=hits,
            active_labels=sorted(active_labels),
            verdict=verdict,
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _load_taxonomy(path: Path) -> dict:
        if path.exists():
            with open(path, encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
        return {}

    @staticmethod
    def _applies(rule: _Rule, ocr_output: dict[str, Any]) -> bool:
        """
        Filter rules by applies_to vs. what data is actually present.
        Rules that apply to 'text' or 'ocr_text' always pass (we have OCR).
        Rules also requiring 'url', 'domain', 'handle', 'wallet' pass only
        when we have those tokens in the OCR output.
        """
        text_types = {"text", "ocr_text"}
        token_types = {"url", "domain", "handle", "wallet"}
        has_text = bool(text_types & set(rule.applies_to))
        if has_text:
            return True
        # pure structural rules (domain-only, metadata-only) — skip in OCR mode
        token_overlap = token_types & set(rule.applies_to)
        if not token_overlap:
            return False
        tokens = ocr_output.get("important_tokens", [])
        present = {t["type"] for t in tokens}
        return bool(token_overlap & present)

    @staticmethod
    def _evaluate_conditions(conditions: dict[str, Any], ev: _ConditionEvaluator) -> bool:
        """Evaluate top-level condition block (any / all / none)."""
        results: list[bool] = []

        if "any" in conditions:
            results.append(any(ev.evaluate(c) for c in conditions["any"]))
        if "all" in conditions:
            results.append(all(ev.evaluate(c) for c in conditions["all"]))
        if "none" in conditions:
            results.append(not any(ev.evaluate(c) for c in conditions["none"]))

        # If multiple top-level operators are present, all must be true
        return all(results) if results else False

    @staticmethod
    def _band(score: int) -> str:
        for lo, hi, name in _RISK_BANDS:
            if lo <= score <= hi:
                return name
        return "safe"

    @staticmethod
    def _map_patterns(active_labels: set[str]) -> list[str]:
        matched: list[str] = []
        seen: set[str] = set()
        for label_set, pattern_name in _PATTERN_MAP:
            if label_set & active_labels and pattern_name not in seen:
                matched.append(pattern_name)
                seen.add(pattern_name)
        return matched

    @staticmethod
    def _build_verdict(score: int, band: str, patterns: list[str]) -> str:
        if not patterns:
            return f"[{band.upper()}] No scam pattern detected (score={score})."
        top = patterns[0].replace("_", " ").title()
        return (
            f"[{band.upper()}] Detected: {top}"
            + (f" + {len(patterns)-1} more" if len(patterns) > 1 else "")
            + f" (score={score})."
        )


# ---------------------------------------------------------------------------
# Standalone demo
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    # Import step-1 output here to keep scam_db.py self-contained for testing.
    import sys
    sys.path.insert(0, str(_THIS_DIR))
    from paddle_ocr import process_image  # type: ignore

    import argparse
    parser = argparse.ArgumentParser(description="Kopymatch ScamDB – step 3")
    parser.add_argument(
        "image",
        nargs="?",
        default=r"C:\Users\van_n\Downloads\content_mess_2.png",
        help="Path to the screenshot/image to analyse",
    )
    args = parser.parse_args()

    print("\n========== [Step 1] Running PaddleOCR ==========\n")
    ocr_out = process_image(args.image)
    print("OCR text:\n", ocr_out["full_text"])

    print("\n========== [Step 3] Running ScamDB ==========\n")
    db = ScamDB()
    result = db.analyze(ocr_out)

    print(f"VERDICT      : {result.verdict}")
    print(f"Risk Score   : {result.risk_score} / 100  [{result.risk_band}]")
    print(f"Patterns     : {result.matched_patterns or ['(none)']}")
    print(f"Active Labels: {result.active_labels or ['(none)']}")
    print(f"\nRule Hits ({len(result.rule_hits)}):")
    for h in result.rule_hits:
        print(f"  [{h.severity.upper()}] {h.rule_id}  +{h.risk_score_delta}pts  | {h.reason}")

    print("\n========== Full JSON Result ==========\n")
    print(result.to_json(indent=2))
