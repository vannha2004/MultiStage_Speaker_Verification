# -*- coding: utf-8 -*-
"""
scam_pipeline.py – Step 4 & Step 5 of the Kopymatch giveaway/airdrop fake detection pipeline.

1️⃣  Load official sources (domains / handles / accounts) from a YAML file.
2️⃣  Verify the tokens extracted by paddle_ocr against that list.
3️⃣  Run ScamDB (step 3) to obtain pattern matches.
4️⃣  Build a short prompt and call the Gemini model (or any LLM) to generate a user‑friendly
   Vietnamese explanation.

Usage (stand‑alone):
    python AI_MODULE/scam_pipeline.py <image_path>

Usage (import):
    from AI_MODULE.scam_pipeline import ScamPipeline
    pipeline = ScamPipeline()
    result = pipeline.run_with_chat(image_path)
    print(result["chatbot_reply"])
"""

from __future__ import annotations

import os
import yaml
from pathlib import Path
from typing import Dict, List, Any

# ---------------------------------------------------------------------------
# Local imports – ScamDB and PaddleOCR are part of the same project
# ---------------------------------------------------------------------------
import sys
sys.stdout.reconfigure(encoding='utf-8')
import os
# Set protobuf implementation to pure python to avoid compatibility issues with Paddle
os.environ.setdefault("PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION", "python")

# Ensure the AI_MODULE folder is on sys.path when this file is imported directly
CURRENT_DIR = Path(__file__).resolve().parent
if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))

from scam_db import ScamDB
from paddle_ocr import process_image

# ---------------------------------------------------------------------------
# Official source handling
# ---------------------------------------------------------------------------

def load_official_sources(path: Path | str = None) -> Dict[str, List[str]]:
    """Load official domains / handles / accounts from a YAML file.

    The default location is ``AI_MODULE/official_sources.yml`` relative to the project root.
    All entries are lower‑cased for case‑insensitive comparison.
    """
    if path is None:
        path = CURRENT_DIR / "official_sources.yml"
    path = Path(path)
    if not path.is_file():
        # Return empty lists – the pipeline will simply treat everything as non‑official.
        return {"domains": [], "handles": [], "accounts": []}
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return {
        "domains": [str(d).lower() for d in data.get("domains", [])],
        "handles": [str(h).lower() for h in data.get("handles", [])],
        "accounts": [str(a).lower() for a in data.get("accounts", [])],
    }


def verify_tokens(tokens: List[dict], official: Dict[str, List[str]]) -> Dict[str, List[dict]]:
    """Cross‑check extracted tokens with the official list.

    Returns a dict with three keys (domains, handles, wallets) where each entry is a
    dict ``{"value": <str>, "is_official": <bool>}``.
    """
    result = {"domains": [], "handles": [], "wallets": []}
    for t in tokens:
        typ = t.get("type")
        val = str(t.get("value", "")).lower()
        if typ == "domain":
            result["domains"].append({"value": val, "is_official": val in official["domains"]})
        elif typ == "handle":
            result["handles"].append({"value": val, "is_official": val in official["handles"]})
        elif typ == "wallet":
            result["wallets"].append({"value": val, "is_official": val in official["accounts"]})
    return result

# ---------------------------------------------------------------------------
# LLM (Gemini) helper – falls back to OpenAI if Gemini env var not set
# ---------------------------------------------------------------------------

def _init_gemini_model():
    """Initialise the Gemini model.

    The API key is read from the environment variable ``GEMINI_API_KEY``.
    Falls back to the hardcoded key used in app.py for consistency.
    """
    api_key = os.getenv("GEMINI_API_KEY") or "AIzaSyDvUhJH3GWlxp7ggfU03VDzDUd7OZ3zMgA"
    import google.generativeai as genai
    genai.configure(api_key=api_key)
    return genai.GenerativeModel("gemini-2.5-flash")


def generate_chatbot_reply(result: dict) -> str:
    """Build a detailed Vietnamese prompt and call the LLM.

    ``result`` is the dictionary returned by ``ScamPipeline.run`` (contains the
    ScamDBResult fields and the official verification dict).
    """
    # Vietnamese pattern name mapping for human-readable output
    _VN_PATTERN_NAMES = {
        "advance_fee_scam": "Lừa đảo ứng trước phí",
        "recovery_refund_scam": "Lừa đảo hoàn tiền giả",
        "send_x_get_y_giveaway": "Lừa đảo gửi X nhận Y",
        "wallet_drain_attack": "Tấn công rút ví",
        "wallet_connect_drain": "Rút ví qua kết nối ví",
        "brand_impersonation": "Mạo danh thương hiệu",
        "fake_support_scam": "Giả mạo hỗ trợ khách hàng",
        "contact_diversion": "Chuyển hướng liên lạc",
        "official_source_spoof": "Giả mạo nguồn chính thức",
        "phishing_url": "Liên kết lừa đảo (Phishing)",
        "urgency_pressure_tactic": "Gây áp lực khẩn cấp",
        "gia_danh_cong_an": "Giả danh Công an / Cơ quan điều tra",
        "gia_danh_co_quan_nha_nuoc": "Giả danh cơ quan nhà nước",
        "gia_mao_nhan_vien_ngan_hang": "Giả mạo nhân viên ngân hàng",
        "lua_dao_chuyen_tien": "Lừa đảo chuyển tiền",
        "lua_dao_dat_coc": "Lừa đảo yêu cầu đặt cọc",
        "lua_dao_thuong_mai_dien_tu": "Lừa đảo sàn TMĐT (Shopee/Lazada/Tiki)",
        "lua_dao_trung_thuong": "Lừa đảo trúng thưởng",
        "lua_dao_giao_hang_gia": "Lừa đảo giao hàng giả",
        "lua_dao_danh_cap_danh_tinh": "Đánh cắp danh tính",
        "lua_dao_cccd": "Lừa đảo định danh CCCD",
        "lua_dao_khoa_sim": "Lừa đảo khóa SIM",
        "thu_thap_thong_tin_ca_nhan": "Thu thập thông tin cá nhân trái phép",
        "lua_dao_viec_lam": "Lừa đảo việc làm",
        "lua_dao_tuyen_dung": "Lừa đảo tuyển dụng / XKLĐ",
        "lua_dao_vay_von": "Lừa đảo vay vốn / tín dụng đen",
        "gia_mao_nguoi_than": "Giả mạo người thân",
        "lua_dao_tu_thien": "Lừa đảo từ thiện",
        "tong_tien_phat_tan_hinh_anh": "Tống tiền / phát tán hình ảnh",
        "gia_mao_bac_si": "Giả mạo bác sĩ / cơ sở y tế",
        "lua_dao_pccc": "Lừa đảo phòng cháy chữa cháy",
        "lua_dao_hai_quan": "Lừa đảo phí hải quan",
        "lua_dao_bao_hiem": "Lừa đảo bảo hiểm",
        "cai_dat_ung_dung_doc_hai": "Cài đặt ứng dụng độc hại",
        "chiem_quyen_man_hinh": "Chiếm quyền màn hình từ xa",
        "trang_web_gia_mao": "Trang web giả mạo",
        "lua_dao_vi_dien_tu": "Lừa đảo ví điện tử",
        "lua_dao_dau_tu": "Lừa đảo đầu tư",
        "lua_dao_tinh_cam": "Lừa đảo tình cảm",
        "lua_dao_pig_butchering": "Lừa đảo Pig Butchering",
        "danh_cap_ma_otp": "Đánh cắp mã OTP",
        "danh_cap_seed_phrase": "Đánh cắp Seed Phrase",
        "danh_cap_thong_tin_dang_nhap": "Đánh cắp thông tin đăng nhập",
    }

    raw_patterns = result.get('matched_patterns') or []
    vn_patterns = [_VN_PATTERN_NAMES.get(p, p.replace("_", " ").title()) for p in raw_patterns]

    risk_score = result.get('risk_score', 0)
    risk_band = result.get('risk_band', 'safe')
    ocr_text = result.get('ocr_text_stripped', '')
    rule_hits = result.get('rule_hits', [])

    # Build rule hits summary
    hits_summary = ""
    for h in rule_hits[:10]:  # limit to 10 most important
        hits_summary += f"  - [{h.get('severity','').upper()}] {h.get('rule_id','')}: {h.get('reason','')}\n"

    prompt = (
        "Bạn là chuyên gia phân tích lừa đảo của hệ thống VoiceGuard.\n"
        "Nhiệm vụ: Phân tích nội dung văn bản từ ảnh chụp cuộc hội thoại và giải thích cho người dùng.\n\n"
        f"📋 VĂN BẢN OCR TỪ ẢNH:\n\"{ocr_text[:2000]}\"\n\n"
        f"🔍 KẾT QUẢ PHÂN TÍCH HỆ THỐNG:\n"
        f"  • Điểm rủi ro: {risk_score}/100 ({risk_band})\n"
        f"  • Mẫu lừa đảo phát hiện: {', '.join(vn_patterns) if vn_patterns else 'Không có'}\n"
        f"  • Số quy tắc vi phạm: {len(rule_hits)}\n"
        f"{hits_summary}\n"
        "📌 YÊU CẦU TRẢ LỜI (ĐẢM BẢO CÂN BẰNG TỶ LỆ NHẬN DIỆN):\n"
        "1. **Bối cảnh hội thoại**: Cần sự nhạy bén! Nếu cuộc hội thoại có tính chất hối thúc (như yêu cầu chuyển tiền gấp), đe dọa, dụ bước lấy mã OTP, hoặc có link rác -> HÃY CẢNH BÁO LỪA ĐẢO.\n"
        "2. **Kết luận (1 câu)**: Dựa trên điểm rủi ro và các dấu hiệu ở văn bản OCR, đánh giá tóm tắt đây có phải lừa đảo không. Tuy nhiên, nếu là đoạn chat mua bán/ hỏi thăm gia đình hoãn toàn trong sáng (không chuyển tiền gấp, không ép buộc), hãy kết luận an toàn.\n"
        "3. **Loại lừa đảo (nếu có)**: Giải thích ngắn gọn về cách thức lừa đảo nhận diện.\n"
        "4. **Dấu hiệu / Khuyến cáo**: Nêu 2-3 gạch đầu dòng căn cứ vào văn bản.\n\n"
        "⚠️ Trả lời bằng tiếng Việt, ngắn gọn, dễ hiểu. Sử dụng emoji phù hợp."
    )
    model = _init_gemini_model()
    response = model.generate_content(prompt)
    return response.text.strip()


# ---------------------------------------------------------------------------
# Main pipeline class
# ---------------------------------------------------------------------------
class ScamPipeline:
    """Orchestrates steps 1‑5 of the detection pipeline.

    - Step 1: PaddleOCR (already provided by ``process_image``).
    - Step 2: Rule engine (``ScamDB``).
    - Step 3: Pattern matching (inside ``ScamDB``).
    - Step 4: Official‑source verification.
    - Step 5: LLM (Gemini) explanation.
    """

    def __init__(self, official_path: Path | str = None):
        self.db = ScamDB()
        self.official = load_official_sources(official_path)

    # ------------------------------------------------------------------
    def run(self, image_path: str | Path) -> dict:
        """Execute steps 1‑4 and return a plain dict (no LLM)."""
        ocr_output = process_image(str(image_path))
        # Step 3 – ScamDB pattern matching
        scam_result = self.db.analyze(ocr_output)
        # Step 4 – Official source verification
        verification = verify_tokens(ocr_output.get("important_tokens", []), self.official)
        # Merge everything into a serialisable dict
        out = scam_result.to_dict()
        out["official_verification"] = verification
        return out

    # ------------------------------------------------------------------
    def run_with_chat(self, image_path: str | Path) -> dict:
        """Full pipeline including Gemini chat response (step 5)."""
        data = self.run(image_path)
        data["chatbot_reply"] = generate_chatbot_reply(data)
        return data

# ---------------------------------------------------------------------------
# CLI entry point – convenient for quick testing
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Kopymatch Scam detection pipeline (steps 1‑5)")
    parser.add_argument("image", help="Path to the screenshot / image to analyse")
    args = parser.parse_args()

    pipeline = ScamPipeline()
    result = pipeline.run_with_chat(args.image)

    # Human‑readable summary
    print("\n=== VERDICT ===")
    print(result.get("verdict"))
    print("\n=== LLM EXPLANATION ===")
    print(result.get("chatbot_reply"))
    print("\n=== RAW JSON ===")
    import json
    print(json.dumps(result, ensure_ascii=False, indent=2))

