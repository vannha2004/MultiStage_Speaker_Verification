"""
emphasis.py - Phát hiện từ nhấn mạnh (Emphasis Detection) trong file âm thanh tiếng Việt.

Pipeline:
  1. Chuyển đổi audio sang WAV 16kHz mono (nếu cần)
  2. STT + Word-level alignment bằng Sherpa-ONNX Zipformer
  3. Tính Peak RMS energy (percentile cao) từ waveform cho mỗi từ
  4. Outlier detection: từ nhấn mạnh = từ có âm lượng đỉnh nổi bật hơn hẳn

Input:  file .wav hoặc .m4a
Output: danh sách từ kèm trạng thái nhấn mạnh
"""

import os
import sys
import tempfile
import warnings
import numpy as np
import librosa

warnings.filterwarnings("ignore")

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_DIR = os.path.join(CURRENT_DIR, "models", "zipformers")


# Bước 1: Chuyển đổi audio sang WAV 16kHz
def convert_to_wav_16k(audio_path):
    from pydub import AudioSegment
    audio = AudioSegment.from_file(audio_path)
    audio = audio.set_frame_rate(16000).set_channels(1).set_sample_width(2)
    fd, wav_path = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    audio.export(wav_path, format="wav")
    return wav_path


# Bước 2: STT + Word-level Alignment (Sherpa-ONNX)
def get_word_alignments(audio_path):
    """
    STT + token-level timestamps → gom thành words.
    Trả về thêm raw samples để tính energy.
    """
    import sherpa_onnx

    encoder_path = os.path.join(MODEL_DIR, "encoder-epoch-20-avg-10.int8.onnx")
    decoder_path = os.path.join(MODEL_DIR, "decoder-epoch-20-avg-10.int8.onnx")
    joiner_path = os.path.join(MODEL_DIR, "joiner-epoch-20-avg-10.int8.onnx")
    config_path = os.path.join(MODEL_DIR, "config.json")

    recognizer = sherpa_onnx.OfflineRecognizer.from_transducer(
        tokens=config_path,
        encoder=encoder_path,
        decoder=decoder_path,
        joiner=joiner_path,
        num_threads=2,
        sample_rate=16000,
        feature_dim=80,
        decoding_method="greedy_search",
        debug=False,
    )

    samples, sr = librosa.load(audio_path, sr=16000, mono=True)
    samples = np.ascontiguousarray(samples, dtype=np.float32)
    audio_duration = len(samples) / 16000

    stream = recognizer.create_stream()
    stream.accept_waveform(sr, samples)
    recognizer.decode_stream(stream)

    result = stream.result
    tokens = result.tokens
    timestamps = result.timestamps

    if not tokens:
        return "", [], samples

    # Gom tokens thành words
    words = []
    current_word = ""
    current_start = 0.0

    for i, (token, ts) in enumerate(zip(tokens, timestamps)):
        if token.startswith(" "):
            if current_word:
                words.append({
                    "word": current_word.strip(),
                    "start": current_start,
                    "end": ts,
                })
            current_word = token.strip()
            current_start = ts
        else:
            current_word += token

    if current_word:
        last_ts = timestamps[-1] if timestamps else 0
        estimated_end = min(last_ts + 0.3, audio_duration)
        words.append({
            "word": current_word.strip(),
            "start": current_start,
            "end": estimated_end,
        })

    transcript = " ".join(w["word"] for w in words)
    return transcript, words, samples


# Bước 3: Tính Peak energy cho mỗi từ
def compute_peak_energy(samples, start_time, end_time, sr=16000):
    """
    Tính năng lượng "đỉnh" của từ bằng RMS của top 20% frames mạnh nhất.
    Cách này chống được việc khoảng im lặng trong segment pha loãng RMS.

    Cũng trả về peak amplitude (giá trị tuyệt đối lớn nhất).
    """
    start_sample = max(0, int(start_time * sr))
    end_sample = min(len(samples), int(end_time * sr))

    if end_sample <= start_sample:
        return -100.0, -100.0

    word_samples = samples[start_sample:end_sample]

    # Peak amplitude (dB)
    peak_amp = float(np.max(np.abs(word_samples)))
    peak_db = 20.0 * np.log10(peak_amp + 1e-10)

    # Short-time RMS trong windows 20ms, lấy percentile 80 (top 20% mạnh nhất)
    frame_len = int(0.02 * sr)  # 20ms
    if len(word_samples) < frame_len:
        rms = np.sqrt(np.mean(word_samples ** 2))
        rms_db = 20.0 * np.log10(rms + 1e-10)
        return rms_db, peak_db

    n_frames = len(word_samples) // frame_len
    frame_rms = []
    for f in range(n_frames):
        frame = word_samples[f * frame_len : (f + 1) * frame_len]
        rms = np.sqrt(np.mean(frame ** 2))
        if rms > 1e-10:  # Bỏ qua frames im lặng
            frame_rms.append(rms)

    if not frame_rms:
        return -100.0, peak_db

    # Lấy percentile 80 (top 20% frames mạnh nhất)
    top_rms = np.percentile(frame_rms, 80)
    top_rms_db = 20.0 * np.log10(top_rms + 1e-10)

    return top_rms_db, peak_db


# Bước 4: Pipeline chính
def analyze_emphasis(audio_path):
    """
    Pipeline: file audio → phát hiện từ nhấn mạnh.

    Nguyên lý: Từ nhấn mạnh = từ được nói TO HƠN HẲN so với các từ còn lại.
    Dùng peak energy (top 20% RMS) + peak amplitude để phát hiện outlier.
    """
    print("=" * 60)
    print("🔍 EMPHASIS DETECTION - Phát hiện từ nhấn mạnh")
    print("=" * 60)
    print(f"📁 File: {audio_path}")

    if not os.path.exists(audio_path):
        print(f"❌ Không tìm thấy file: {audio_path}")
        return None

    # Bước 1: Chuyển đổi audio
    wav_path = None
    need_cleanup = False
    ext = os.path.splitext(audio_path)[1].lower()
    if ext != ".wav":
        print(f"🔄 Chuyển đổi {ext} → WAV 16kHz...")
        wav_path = convert_to_wav_16k(audio_path)
        need_cleanup = True
    else:
        wav_path = audio_path

    try:
        # Bước 2: STT + Alignment
        print("🎙️ Đang nhận dạng giọng nói...")
        transcript, alignments, samples = get_word_alignments(wav_path)

        if not alignments:
            print("❌ Không nhận dạng được nội dung từ audio.")
            return None

        print(f"📝 Transcript: \"{transcript}\"")
        print(f"📊 Số từ nhận dạng: {len(alignments)}")
        print()

        # Bước 3: Tính energy cho từng từ
        word_data = []
        for w in alignments:
            top_rms_db, peak_db = compute_peak_energy(samples, w["start"], w["end"])
            word_data.append({
                "word": w["word"],
                "start": w["start"],
                "end": w["end"],
                "duration": w["end"] - w["start"],
                "top_rms_db": top_rms_db,
                "peak_db": peak_db,
            })

        # Bước 4: Outlier detection trên Peak Amplitude
        # Peak = biên độ tức thời lớn nhất → không bị ảnh hưởng bởi silence/alignment
        # Từ nhấn mạnh = từ có PEAK cao hơn hẳn so với các từ khác
        valid_peaks = [w["peak_db"] for w in word_data if w["peak_db"] > -60]

        if not valid_peaks:
            print("❌ Không đủ dữ liệu energy để phân tích.")
            return None

        peak_mean = np.mean(valid_peaks)
        peak_median = np.median(valid_peaks)
        peak_std = np.std(valid_peaks) if len(valid_peaks) > 1 else 1.0

        # MAD (robust outlier detection)
        mad = np.median(np.abs(np.array(valid_peaks) - peak_median))
        mad_scale = mad * 1.4826 if mad > 0 else peak_std

        # Ngưỡng: từ nhấn mạnh phải có peak cao hơn hẳn
        EMPHASIS_Z_THRESHOLD = 1.5  # Z-score tối thiểu
        MIN_DB_ABOVE = 3.0          # Ít nhất +3 dB so với trung bình

        results = []
        for w in word_data:
            if w["peak_db"] > -60:
                z_mad = (w["peak_db"] - peak_median) / mad_scale if mad_scale > 0.01 else 0
                z_std = (w["peak_db"] - peak_mean) / peak_std if peak_std > 0.01 else 0
                z_score = max(z_mad, z_std)
                db_above = w["peak_db"] - peak_mean
            else:
                z_score = -99.0
                db_above = -99.0

            is_emphasized = (
                w["peak_db"] > -60
                and z_score >= EMPHASIS_Z_THRESHOLD
                and db_above >= MIN_DB_ABOVE
            )

            results.append({
                "word": w["word"],
                "start": w["start"],
                "end": w["end"],
                "duration": w["duration"],
                "top_rms_db": w["top_rms_db"],
                "peak_db": w["peak_db"],
                "energy_z": z_score,
                "db_above_mean": db_above,
                "is_emphasized": is_emphasized,
            })
        # Bước 5: Adjacent suppression
        # Khi 2 từ liền kề đều vượt ngưỡng → chỉ giữ từ có z-score cao nhất
        # (do alignment không chính xác, energy có thể "tràn" sang từ kế bên)
        for i in range(len(results) - 1):
            if results[i]["is_emphasized"] and results[i + 1]["is_emphasized"]:
                if results[i]["energy_z"] >= results[i + 1]["energy_z"]:
                    results[i + 1]["is_emphasized"] = False
                else:
                    results[i]["is_emphasized"] = False

        # Bước 6: In kết quả
        emphasized_words = [r for r in results if r["is_emphasized"]]

        print("─" * 60)
        print("📊 CHI TIẾT PHÂN TÍCH TỪNG TỪ")
        print("─" * 60)
        print(f"  Peak trung bình: {peak_mean:.1f} dB | Median: {peak_median:.1f} dB | Std: {peak_std:.1f} dB")
        print("─" * 60)
        print(f"{'STT':<4} {'Từ':<10} {'Thời gian':<14} {'TopRMS':<9} {'Peak':<9} {'Z-score':<9} {'Δ dB':<8} {'Kết quả'}")
        print("─" * 60)

        for i, r in enumerate(results):
            status = "⭐ NHẤN" if r["is_emphasized"] else "  bình thường"
            time_range = f"{r['start']:.2f}-{r['end']:.2f}s"
            print(
                f"{i+1:<4} {r['word']:<10} {time_range:<14} "
                f"{r['top_rms_db']:<9.1f} {r['peak_db']:<9.1f} "
                f"{r['energy_z']:<9.2f} "
                f"{r['db_above_mean']:<+8.1f} {status}"
            )

        print()
        print("=" * 60)
        print("🎯 KẾT QUẢ: TỪ ĐƯỢC NHẤN MẠNH")
        print("=" * 60)

        if emphasized_words:
            for ew in emphasized_words:
                print(f"\n  ⭐ \"{ew['word']}\" (z={ew['energy_z']:.2f}, +{ew['db_above_mean']:.1f} dB)")
                print(f"     └─ 🔊 Âm lượng to hơn hẳn (Peak={ew['peak_db']:.1f} dB, TopRMS={ew['top_rms_db']:.1f} dB)")
        else:
            print("  Không phát hiện từ nào được nhấn mạnh đặc biệt.")

        print()
        print("─" * 60)
        print(f"📝 Nội dung: \"{transcript}\"")
        highlighted = ""
        for r in results:
            if r["is_emphasized"]:
                highlighted += f"**{r['word']}** "
            else:
                highlighted += f"{r['word']} "
        print(f"📌 Highlight: {highlighted.strip()}")
        print("─" * 60)

        return {
            "transcript": transcript,
            "words": results,
            "emphasized": [r["word"] for r in emphasized_words],
        }

    finally:
        if need_cleanup and wav_path and os.path.exists(wav_path):
            try:
                os.remove(wav_path)
            except:
                pass


if __name__ == "__main__":
    DEFAULT_AUDIO = os.path.join(
        os.path.dirname(CURRENT_DIR), "registered_voices", "vannha-emphasis.m4a"
    )
    audio_file = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_AUDIO
    result = analyze_emphasis(audio_file)
    if result:
        print(f"\n✅ Hoàn tất! Phát hiện {len(result['emphasized'])} từ nhấn mạnh.")
    else:
        print("\n❌ Không thể phân tích file audio.")