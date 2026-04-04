# Kopymatch Rule Store – Giveaway / Airdrop Fake Detection

## Overview
The project implements a **5‑step detection pipeline** for giveaway / airdrop scams:
1️⃣ **PaddleOCR** – extract raw text and important tokens (domains, handles, wallets) from an image.
2️⃣ **Rule Engine** – match the OCR text against the YAML rule store (`rules/*.yml`).
3️⃣ **ScamDB** – map rule hits to high‑level scam patterns and compute a risk score.
4️⃣ **Official‑source verification** – compare extracted domains/handles/accounts with a whitelist of official sources.
5️⃣ **LLM (Gemini) explanation** – generate a short Vietnamese summary for the end‑user.

All steps are implemented in the `AI_MODULE` package.
---

## Prerequisites
- **Python 3.10+** (the repo uses a virtual environment `venv310`).
- Install dependencies:
  ```powershell
  .\venv310\Scripts\pip install -r requirements.txt
  .\venv310\Scripts\pip install pyyaml google-generativeai
  ```
- Set the Gemini API key in the environment:
  ```powershell
  $env:GEMINI_API_KEY = "YOUR_GEMINI_API_KEY"
  ```

---

## Project layout (relevant files)
```
AI_MODULE/
│   paddle_ocr.py          # Step 1 – OCR + token extraction
│   scam_db.py            # Step 3 – pattern matching & risk scoring
│   scam_pipeline.py      # Step 4 & 5 – official verification + LLM reply
│   official_sources.yml  # Whitelist of official domains / handles / accounts
│   _test_scam_db.py      # Unit‑test for ScamDB

kopymatch_rule_store/kopymatch_rule_store/
│   rules/                # YAML rule definitions (OCR‑friendly, ASCII only)
│   taxonomy.yml          # Labels, risk bands, scoring policy
│   schema/rule.schema.json
│   README.md             # <‑ this file (now contains the full guide)
```

---

## Step‑by‑step execution
### 1️⃣ PaddleOCR (Step 1)
```python
from paddle_ocr import process_image
ocr_output = process_image("path/to/image.png")
# `ocr_output` contains:
#   - full_text (raw OCR string)
#   - important_tokens (list of {type, value})
#   - ocr_summary (confidence, etc.)
```

### 2️⃣ Rule Engine (Step 2)
The rule engine is invoked **inside** `ScamDB`. No extra code is needed – just pass the `ocr_output` to `ScamDB.analyze()`.

### 3️⃣ ScamDB pattern matching (Step 3)
```python
from scam_db import ScamDB
db = ScamDB()
result = db.analyze(ocr_output)
print(result.verdict)          # e.g. "[SUSPICIOUS] Detected: Advance Fee Scam"
print(result.matched_patterns) # list of high‑level scam patterns
```
`ScamDBResult` also provides `risk_score`, `risk_band`, `rule_hits`, …

### 4️⃣ Official‑source verification (Step 4)
The whitelist lives in `AI_MODULE/official_sources.yml`. The pipeline automatically loads it and checks each extracted token:
```yaml
# official_sources.yml (example)

domains:
  - kopymatch.com
  - kopymatch.io

handles:
  - @kopymatch_official
  - @km_support

accounts:
  - 0x1234abcd5678ef90abcdef1234567890abcdef12
```
The verification result is a dict:
```json
"official_verification": {
  "domains": [{"value": "example.com", "is_official": false}],
  "handles": [{"value": "@fake_handle", "is_official": false}],
  "wallets": []
}
```

### 5️⃣ Gemini chatbot explanation (Step 5)
`scam_pipeline.py` builds a short prompt and calls Gemini:
```python
from AI_MODULE.scam_pipeline import ScamPipeline
pipeline = ScamPipeline()
out = pipeline.run_with_chat("path/to/image.png")
print(out["chatbot_reply"])   # Vietnamese one‑sentence summary + recommendation
```
If you prefer another LLM, replace the `_init_gemini_model()` function in `scam_pipeline.py` with your own client.

---

## Running the full pipeline from the command line
```powershell
# 1️⃣ Ensure the virtual env is activated
.\venv310\Scripts\activate

# 2️⃣ Set the Gemini key (once per session)
$env:GEMINI_API_KEY = "YOUR_GEMINI_API_KEY"

# 3️⃣ Execute the pipeline on an image
.\venv310\Scripts\python AI_MODULE\scam_pipeline.py "C:\Users\van_n\Downloads\content_mess_2.png"
```
The script prints:
1. **VERDICT** – risk band & pattern.
2. **LLM EXPLANATION** – short user‑friendly advice.
3. **RAW JSON** – full structured result (useful for downstream services).

---

## Import‑style usage (for a web service / chatbot)
```python
from AI_MODULE.scam_pipeline import ScamPipeline
pipeline = ScamPipeline()
result = pipeline.run_with_chat(image_path)
# Send `result["chatbot_reply"]` back to the user, store the JSON if needed.
```
You can also call `pipeline.run(image_path)` if you only need the raw ScamDB data without the LLM.

---

## Updating rules / taxonomy
- Add or edit YAML files under `kopymatch_rule_store/kopymatch_rule_store/rules/`.
- Keep all regex/keyword strings **ASCII, lower‑cased, no Vietnamese diacritics** (the OCR output is already stripped).
- If you introduce a new label, add it to `taxonomy.yml` under the `labels:` list.
- The next instantiation of `ScamPipeline` (or `ScamDB`) will automatically pick up the changes.

---

## Troubleshooting
- **No verdict / score = 0** – likely the OCR text does not match any rule. Verify the image quality or add more rules.
- **Gemini error** – ensure `GEMINI_API_KEY` is correct and the environment can reach the internet.
- **Official verification always false** – check that `official_sources.yml` contains the exact domain/handle strings (lower‑cased, no protocol).

---

## License & contribution
The rule store and pipeline are open‑source under the MIT license. Feel free to submit pull requests for new scam patterns, improved OCR preprocessing, or alternative LLM integrations.
