# 🛡️ VoiceGuard - Smart Voice Banking

VoiceGuard là một nền tảng mô phỏng Ngân hàng Điện tử ứng dụng Trí tuệ Nhân tạo (AI), sở hữu hệ thống **Xác thực Sinh trắc học Giọng nói Đa tầng (Multi-Layer Voice Authentication)** dựa trên phân cấp rủi ro giao dịch, và **Hệ thống Phát hiện Lừa đảo (Scam Detection)** tự động qua hình ảnh.

---

## ✨ Tính năng Nổi bật

### 🔐 Xác thực Đa tầng (Risk-Based Authorization)

| Tầng | Rủi ro | Hành động | Công nghệ |
|------|--------|-----------|-----------|
| **1** | 🟢 Thấp | Xem số dư, đăng nhập | Speaker Verification (SimAM-ResNet34) |
| **2** | 🟡 Trung bình | Chuyển tiền < 5 triệu | Voice + STT (Zipformer) |
| **3** | 🔴 Cao | Chuyển tiền lớn | Voice + STT + Liveness Detection |

### 🔍 Phát hiện Lừa đảo qua Hình ảnh (Scam Analysis)
- Người dùng có thể upload ảnh (tin nhắn rác, thông báo giả mạo) trong Chatbot.
- Hệ thống sử dụng **PaddleOCR** để bóc tách biên bản chữ.
- **Rule Engine (Kopymatch Rule Store)** đánh giá rủi ro dựa trên cơ sở dữ liệu các chiêu trò lừa đảo (ScamDB).
- LLM **Gemini 2.5 Flash** sẽ phân tích giải thích rủi ro từ kết quả Rule Engine cho người dùng dễ hiểu.

### 💰 Giao dịch Ngân hàng Thực
- **Số dư động:** Bắt đầu với 1,000,000,000 VNĐ, trừ/cộng realtime.
- **Lịch sử giao dịch:** Tự động ghi nhận mọi giao dịch kèm thời gian.
- **Nạp tiền qua Email OTP:** Mô phỏng luồng xác thực OTP qua email.

### 🤖 Trợ lý Ảo AI (VoiceGuard Assistant)
- Giao diện giống Chat App chuyên biệt tích hợp gửi tin nhắn thoại và ảnh (`/chatbot`).
- Kết nối **Gemini 2.5 Flash** — trả lời câu hỏi về project và tư vấn tài chính.
- Hỗ trợ nhập bằng văn bản, thu âm giọng nói, và upload ảnh check scam.

### 👤 Xác minh Sinh trắc học (Biometric ID Card)
- Khi Voice Verification thành công, hoạt ảnh 3D thẻ ID Card kèm hologram, quét vân tay, sóng âm và tick xanh nổi lên rất hoành tráng.

### 🛡️ Admin Security Console (`/admin`)
- **Login bảo vệ** bằng mật khẩu (mặc định: `voiceguard2025`).
- **Lịch sử Anti-Fraud** — thống kê các cuộc tấn công bị chặn/phát hiện.

---

## 📂 Cấu trúc Thư mục

```text
source/
├── app.py                      # Flask Backend Endpoint / Routes
├── requirements.txt            # Danh sách thư viện Python
├── README.md                   # Tệp hướng dẫn này
│
├── source/                     # Logic AI Backend Engine
│   ├── emphasis.py             # Liveness Detection (Peak RMS/dB)
│   ├── speech_engine.py        # STT Engine (Zipformer)
│   ├── speaker_verification.py # Voice Biometrics (SimAM-ResNet34)
│   ├── scam_detection/         # Phân hệ phát hiện lừa đảo (OCR + NLP)
│   │   ├── paddle_ocr.py
│   │   ├── scam_db.py
│   │   ├── scam_pipeline.py
│   │   └── kopymatch_rule_store/ # Cấu hình YAML phân loại gian lận
│   │
│   └── models/                 # Chứa model weights
│       ├── zipformers/         
│       └── samresnet34/        
│
├── templates/                  # HTML Templates
│   ├── landing.html            # Trang chủ giới thiệu (/)
│   ├── dashboard.html          # Dashboard ngân hàng (/dashboard)
│   ├── chatbot.html            # AI Assistant + Scam Detect (/chatbot)
│   └── admin.html              # Admin Security Console (/admin)
│
├── static/                     # CSS, JS, Image assets
└── registered_voices/          # Kho chứa âm thanh đã được người dùng đăng ký
```

---

## 🚀 Hướng dẫn Cài đặt

### Yêu cầu:
- Python 3.8 - 3.11
- FFmpeg (cài đặt và thêm vào PATH)
- Trình duyệt hiện đại + Microphone

### 1. Cài đặt thư viện
```bash
pip install -r requirements.txt
pip install paddlepaddle paddleocr   # AI OCR framework
pip install google-generativeai      # Gemini LLM Backend
```

### 2. Thiết lập môi trường
Nếu bạn muốn dùng tính năng LLM Chatbot, hãy khai báo Key Gemini (Mặc định trong mã nguồn đã khai báo tạm 1 key free).

### 3. Chạy ứng dụng
```bash
python app.py
```
Mở `http://127.0.0.1:5000` — Bắt đầu từ Landing Page.

---

## 🎮 Cách Trải nghiệm

| # | Bước | Đường dẫn |
|---|------|-----------|
| 1 | Xem Landing Page giới thiệu | `/` |
| 2 | Bấm "Try Demo" → Dashboard | `/dashboard` |
| 3 | Đăng ký giọng nói (nút Đăng ký màu tím) | — |
| 4 | Test Tier 1: Click "Xem số dư" | — |
| 5 | Test Tier 2: Click "Chuyển ₫5,000,000" | — |
| 6 | Test Tier 3: Click "Chuyển ₫500,000,000" | — |
| 7 | Nạp tiền thêm qua nút "Nạp tiền" | — |
| 8 | Trò chuyện với AI Assistant + **Gửi ảnh Check Lừa Đảo** | `/chatbot` |
| 9 | Xem Admin Security Console | `/admin` (pass: `voiceguard2025`) |

---

> **© 2026 VoiceGuard · AI Festival — Hanoi University of Industry**
