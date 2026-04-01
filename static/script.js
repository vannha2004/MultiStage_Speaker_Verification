let mediaRecorder;
let audioChunks = [];
let isRecording = false;

// Yêu cầu quyền truy cập micro ngay khi vào trang
navigator.mediaDevices.getUserMedia({ audio: true })
    .then(stream => {
        window.audioStream = stream;
        console.log("Microphone access granted");
    })
    .catch(err => {
        alert("Không thể truy cập Microphone! " + err);
        console.error("Mic error:", err);
    });

// Hàm dùng chung để bắt đầu record
function initRecord(btnClass) {
    if (!window.audioStream) return alert("Chưa cấp quyền mic!");
    mediaRecorder = new MediaRecorder(window.audioStream);
    audioChunks = [];
    isRecording = true;

    mediaRecorder.ondataavailable = event => {
        if (event.data.size > 0) {
            audioChunks.push(event.data);
        }
    };

    mediaRecorder.start();
    document.querySelector(btnClass).classList.add("recording");
}

function stopRecord(btnClass, callback) {
    if (!isRecording || !mediaRecorder) return;

    mediaRecorder.onstop = () => {
        const audioBlob = new Blob(audioChunks, { type: 'audio/wav' });
        callback(audioBlob);
    };

    mediaRecorder.stop();
    isRecording = false;
    document.querySelector(btnClass).classList.remove("recording");
}

function logResult(text, isError = false) {
    const logDiv = document.getElementById("result-log");
    logDiv.innerText = text;
    logDiv.style.color = isError ? "#ffcccc" : "#e6ffe6";
}

// ============== ENROLL ==============
function startEnroll() {
    const username = document.getElementById("username").value.trim();
    if (!username) {
        alert("Vui lòng nhập tên người dùng trước khi đăng ký!");
        return;
    }
    initRecord("#enroll-btn");
    document.getElementById("enroll-status").innerText = "Đang ghi âm mẫu...";
    document.getElementById("enroll-status").style.color = "#007bff";
}

function stopEnroll() {
    if (!isRecording || !mediaRecorder) return;
    
    const username = document.getElementById("username").value.trim();
    if (!username) return;

    stopRecord("#enroll-btn", audioBlob => {
        document.getElementById("enroll-status").innerText = "Đang xử lý...";
        
        // Hiển thị khung phát lại âm thanh vừa thu
        const audioUrl = URL.createObjectURL(audioBlob);
        const playback = document.getElementById("enroll-audio-playback");
        if (playback) {
            playback.src = audioUrl;
            playback.style.display = "block";
        }

        let formData = new FormData();
        formData.append("audio", audioBlob, "enroll.wav");
        formData.append("username", username);

        fetch("/enroll", { method: "POST", body: formData })
            .then(res => res.json())
            .then(data => {
                const statusDiv = document.getElementById("enroll-status");
                statusDiv.innerText = data.text;
                statusDiv.style.color = data.status === "success" ? "#28a745" : "#dc3545";

                if (data.status === "success") {
                    logResult(">> Đăng ký giọng nói (Enroll) thành công! Hãy chuyển sang bước 2.");
                } else {
                    logResult(">> Lỗi đăng ký: " + data.text, true);
                }
            })
            .catch(err => {
                document.getElementById("enroll-status").innerText = "Lỗi mạng!";
                logResult("Lỗi API kết nối: " + err, true);
            });
    });
}

// ============== AUTHENTICATE ==============
function fetchPhrase() {
    fetch("/get_phrase")
        .then(res => res.json())
        .then(data => {
            document.getElementById("phrase-box").style.display = "block";
            document.getElementById("target-phrase").innerText = data.phrase;
            logResult(">> Hãy đọc to câu văn bản vừa hiển thị.");
        })
        .catch(err => {
            alert("Không lấy được câu văn bản!");
        });
}

function startAuth() {
    initRecord("#auth-btn");
    logResult("Đang thu âm...");
}

function stopAuth() {
    stopRecord("#auth-btn", audioBlob => {
        logResult("Đang xác thực...");
        const targetPhrase = document.getElementById("target-phrase").innerText;

        let formData = new FormData();
        formData.append("audio", audioBlob, "auth.wav");
        formData.append("phrase", targetPhrase);

        fetch("/authenticate", { method: "POST", body: formData })
            .then(res => res.json())
            .then(data => {
                let logStr = `Status: ${data.status.toUpperCase()}\n`;
                logStr += `Message: ${data.text}\n`;
                if (data.score !== undefined) logStr += `Voice Score: ${data.score}\n`;
                if (data.similarity !== undefined) logStr += `Text Similarity: ${data.similarity.toFixed(2)}`;

                logResult(logStr, data.status !== "success");
            })
            .catch(err => {
                logResult("Lỗi mạng: " + err, true);
            });
    });
}