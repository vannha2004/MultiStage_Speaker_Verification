import os
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"

import re
import json
from pathlib import Path
from typing import List, Dict, Any

from paddleocr import PaddleOCR
from PIL import Image


IMAGE_PATH = r"C:\Users\van_n\Downloads\content_mess_2.png"


SCAM_KEYWORDS = [
    "scam", "lừa đảo", "fake", "fraud", "phishing", "hack", "hacked",
    "wallet", "seed phrase", "private key", "airdrop", "claim now",
    "urgent", "verify account", "support", "investment", "profit guaranteed",
    "double your money", "transfer now", "send now", "recovery", "unlock funds"
]

URL_PATTERN = re.compile(
    r'((?:https?://|www\.)[^\s<>"\'`]+)',
    re.IGNORECASE
)

DOMAIN_PATTERN = re.compile(
    r'\b(?:[a-zA-Z0-9-]+\.)+(?:com|net|org|io|ai|xyz|co|app|site|finance|top|vip|ru|cn|info|biz|me|gg|link)\b',
    re.IGNORECASE
)

HANDLE_PATTERN = re.compile(
    r'(?<!\w)@[a-zA-Z0-9_.]{2,32}\b'
)

WALLET_PATTERNS = [
    re.compile(r'\b0x[a-fA-F0-9]{40}\b'),
    re.compile(r'\b[13][a-km-zA-HJ-NP-Z1-9]{25,34}\b'),
    re.compile(r'\bbc1[a-zA-HJ-NP-Z0-9]{11,71}\b', re.IGNORECASE),
    re.compile(r'\bT[a-zA-Z0-9]{33}\b'),
    re.compile(r'\b[1-9A-HJ-NP-Za-km-z]{32,44}\b')
]


def init_ocr() -> PaddleOCR:
    return PaddleOCR(
        use_angle_cls=True,
        lang="vi"
    )


def _sort_key_from_box(box):
    if not box:
        return (10**9, 10**9)

    xs, ys = [], []
    for pt in box:
        if isinstance(pt, (list, tuple)) and len(pt) >= 2:
            try:
                xs.append(float(pt[0]))
                ys.append(float(pt[1]))
            except Exception:
                pass

    if not xs or not ys:
        return (10**9, 10**9)

    return (min(ys), min(xs))


def run_ocr(ocr: PaddleOCR, image_path: str) -> List[Dict[str, Any]]:
    result = ocr.ocr(image_path, cls=True)

    lines = []
    if not result:
        return lines

    page = result[0]
    if not page:
        return lines

    for item in page:
        if not item or len(item) < 2:
            continue

        box = item[0]
        rec = item[1]

        if not rec or len(rec) < 2:
            continue

        text = str(rec[0]).strip()
        conf = float(rec[1])

        if text:
            lines.append({
                "text": text,
                "confidence": conf,
                "box": box
            })

    lines.sort(key=lambda x: _sort_key_from_box(x["box"]))
    return lines


def normalize_text(text: str) -> str:
    text = text.replace("\u200b", " ").replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n+", "\n", text).strip()
    return text


def reconstruct_text(lines: List[Dict[str, Any]]) -> str:
    return "\n".join(x["text"] for x in lines)


def avg_confidence(lines: List[Dict[str, Any]]) -> float:
    if not lines:
        return 0.0
    return sum(x["confidence"] for x in lines) / len(lines)


def ocr_signal_weight(avg_conf: float) -> float:
    if avg_conf >= 0.90:
        return 1.0
    if avg_conf >= 0.80:
        return 0.85
    if avg_conf >= 0.65:
        return 0.60
    return 0.30


def find_matches_with_context(pattern: re.Pattern, text: str, label: str) -> List[Dict[str, str]]:
    return [{"type": label, "value": m.group(0)} for m in pattern.finditer(text)]


def extract_wallets(text: str) -> List[Dict[str, str]]:
    found = []
    seen = set()
    for pat in WALLET_PATTERNS:
        for m in pat.finditer(text):
            val = m.group(0)
            key = val.lower()
            if key not in seen:
                seen.add(key)
                found.append({"type": "wallet", "value": val})
    return found


def extract_keywords(text: str) -> List[Dict[str, str]]:
    lower_text = text.lower()
    found = []
    seen = set()
    for kw in SCAM_KEYWORDS:
        key = kw.lower()
        if key in lower_text and key not in seen:
            seen.add(key)
            found.append({"type": "keyword_scam", "value": kw})
    return found


def attach_line_level_flags(lines: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    enriched = []

    for line in lines:
        text = line["text"]
        flags = []

        if URL_PATTERN.search(text):
            flags.append("url")
        if DOMAIN_PATTERN.search(text):
            flags.append("domain")
        if HANDLE_PATTERN.search(text):
            flags.append("handle")
        if any(p.search(text) for p in WALLET_PATTERNS):
            flags.append("wallet")
        if any(kw.lower() in text.lower() for kw in SCAM_KEYWORDS):
            flags.append("keyword_scam")

        item = dict(line)
        item["flags"] = flags
        enriched.append(item)

    return enriched


def process_image(image_path: str) -> Dict[str, Any]:
    if not Path(image_path).exists():
        raise FileNotFoundError(f"Không tìm thấy ảnh: {image_path}")

    Image.open(image_path).convert("RGB")

    ocr = init_ocr()
    lines = run_ocr(ocr, image_path)
    lines = attach_line_level_flags(lines)

    full_text = normalize_text(reconstruct_text(lines))
    mean_conf = avg_confidence(lines)
    signal_weight = ocr_signal_weight(mean_conf)

    tokens = []
    tokens.extend(find_matches_with_context(URL_PATTERN, full_text, "url"))
    tokens.extend(find_matches_with_context(DOMAIN_PATTERN, full_text, "domain"))
    tokens.extend(find_matches_with_context(HANDLE_PATTERN, full_text, "handle"))
    tokens.extend(extract_wallets(full_text))
    tokens.extend(extract_keywords(full_text))

    unique_tokens = []
    seen = set()
    for t in tokens:
        key = (t["type"], t["value"].lower())
        if key not in seen:
            seen.add(key)
            unique_tokens.append(t)

    return {
        "image_path": image_path,
        "full_text": full_text,
        "ocr_summary": {
            "num_lines": len(lines),
            "avg_confidence": round(mean_conf, 4),
            "ocr_signal_weight": signal_weight,
            "low_confidence_warning": mean_conf < 0.65
        },
        "important_tokens": unique_tokens,
        "text_regions": lines
    }


if __name__ == "__main__":
    output = process_image(IMAGE_PATH)

    print("\n========== OCR TEXT ==========\n")
    print(output["full_text"])

    print("\n========== OCR SUMMARY ==========\n")
    print(json.dumps(output["ocr_summary"], ensure_ascii=False, indent=2))

    print("\n========== IMPORTANT TOKENS ==========\n")
    print(json.dumps(output["important_tokens"], ensure_ascii=False, indent=2))

    print("\n========== TEXT REGIONS ==========\n")
    print(json.dumps(output["text_regions"], ensure_ascii=False, indent=2))