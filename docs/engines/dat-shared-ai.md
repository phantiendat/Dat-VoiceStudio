# Dat-VoiceStudio: profile AI local trên Apple Silicon

Branch `mac-local-ai` giữ nguyên VoiceStudio/AGPL-3.0 upstream. Không tải thêm trọng số VieNeu hoặc WhisperX, không cài runtime/model ở Codex, không thay đổi oMLX, Codex hay DeepSeek Harness.

## Kiến trúc

| Thành phần | Dịch vụ |
|---|---|
| TTS tiếng Việt mặc định | DAT VieNeu v3 Turbo 48 kHz, SDK 3.8.7, `127.0.0.1:18766` |
| ASR offline/dictation | DAT WhisperX 3.8.6, large-v3-turbo CPU INT8, `127.0.0.1:18767` |
| LLM | Gemma 4 E4B 8-bit đã cài trong oMLX, `127.0.0.1:8000/v1` |
| Voice Design/đa ngôn ngữ | OmniVoice tùy chọn qua Model Catalogue |
| API/MCP | VoiceStudio loopback :3900, MCP `/mcp/` |

Chỉ khi `DAT_SHARED_AI=1` (launcher đặt) thì các adapter được đăng ký, VieNeu là mặc định cho profile mới, ASR dùng chung và dịch qua oMLX. Cấu hình TTS đã lưu vẫn được tôn trọng để có thể đổi sang OmniVoice. Profile khóa ASR và LLM vào dịch vụ local; dịch video dùng LLM kể cả khi một lựa chọn dịch cũ của UI là Google. Hãy chọn LLM trong UI để nhãn hiển thị đúng. Không tự fallback sang model/nhà cung cấp cloud. Các tính năng cloud tự chọn khác của upstream không bị xóa; từ chối tài khoản, telemetry hoặc upload nếu không cần.

## Cập nhật service VieNeu hiện có (không cài lại model)

Dùng [Dat-LiveSub, mac-local-ai, shared-vieneu](https://github.com/phantiendat/Dat-LiveSub/tree/mac-local-ai/shared-vieneu). Bản mới phải báo `clone_wav` trong `/health`. Dừng server đang chạy khi không có tác vụ; sao lưu riêng file `service.py` trong runtime hiện tại. Chép **chỉ** file service.py mới vào đúng `DAT_VIENEU_HOME` (mặc định `~/Library/Application Support/DAT-AI/VieNeu`) rồi chạy lại `run.sh` offline. Không chạy installer nếu venv và model đã có. Nếu chưa cài, theo hướng dẫn và xin chủ máy duyệt dung lượng trước.

Endpoint speech cũ không thay đổi. Endpoint clone nhận WAV PCM16 mono đã giới hạn tối đa 8 giây, gửi qua loopback dưới dạng base64; file tham chiếu tạm được xóa sau inference; không gửi đường dẫn local hay log text. Chỉ clone giọng được phép sử dụng. Batch VoiceStudio có priority thấp hơn các client live trong hàng đợi; không thể ngắt đoạn đang suy luận. Mỗi request văn bản tối đa 360 ký tự để nhường live giữa các request. Không có thêm server hoặc bản model khác.

## Chuẩn bị app trên Mac thực

Sau khi chủ máy duyệt manifest/dung lượng, clone branch này vào thư mục ứng dụng ngoài Codex. Dùng dependency lock của upstream, cài Node/Bun/Python/UV nếu thật sự thiếu (không ghi đè môi trường đã có). App Python dependencies cần một runtime VoiceStudio riêng, **không dùng venv của VieNeu/WhisperX**. Dùng `UV_PROJECT_ENVIRONMENT` đặt venv ngoài source tree, ví dụ:

```bash
export DAT_HOME="$HOME/Library/Application Support/DAT-AI"
export UV_PROJECT_ENVIRONMENT="$DAT_HOME/VoiceStudio/venv"
# Chỉ sau khi đã duyệt dependency và dung lượng (không chạy trong Codex):
bun install --frozen-lockfile
bun run setup:api
```

Upstream setup có thể tải dependency hoặc FFmpeg; kiểm tra trước, dùng FFmpeg có sẵn. Không tải OmniVoice hay các model phụ nếu chưa được duyệt. Giữ ít nhất 200 GiB trống; dùng cùng HF_HOME/HF_HUB_CACHE của các service. Không sửa hoặc nâng cấp oMLX.

## Chạy

Mở đúng các server shared (không mở bản thứ hai), kiểm tra:
```bash
curl -fsS http://127.0.0.1:18766/health
curl -fsS http://127.0.0.1:18767/health
curl -fsS http://127.0.0.1:8000/v1/models
```

Trong checkout ngoài Codex:

```bash
# Dùng chính xác id Gemma 4 E4B 8-bit đã được oMLX quảng bá, không đoán tên.
export DAT_GEMMA_MODEL='exact model id from /v1/models'
export DAT_WHISPERX_LANGUAGE=en  # source mặc định; chọn vi khi nhập giọng Việt
bash scripts/dat-local.sh
```

Launcher chỉ chạy (không install), dùng interpreter ngoài repo qua `DAT_VOICESTUDIO_PYTHON`, data riêng tại DAT-AI/VoiceStudio/data, chỉ các request model loopback, HF offline. Nếu runtime không tương thích, dừng và kiểm tra; không tự sửa runtime. Đổi model TTS trong Model Catalogue; muốn tải OmniVoice phải duyệt riêng và thoát chế độ HF offline cho lần tải được phép. Trọng số OmniVoice gốc phi thương mại; VieNeu v3 Turbo Apache-2.0: [model card](https://huggingface.co/pnnbao-ump/VieNeu-TTS-v3-Turbo).

## Giới hạn và nghiệm thu

- ASR chia tối đa 25 giây và cộng đúng offset; phải chọn ngôn ngữ nguồn rõ ràng. Không có forced alignment ở mức từ hoặc speaker diarization từ shared API; pipeline có thể cung cấp diarization tùy cấu hình/model phụ đã cài. Không tự tải chúng.
- Voice Design từ mô tả chưa có với VieNeu; chuyển OmniVoice nếu cần. Mỗi ref clone lấy tối đa 8 giây đầu của reference đã chọn; giữ pitch khi chỉnh speed qua atempo, thời lượng chính xác do Smart Fit/renderer upstream xử lý.
- Preset roster theo model card v3 Turbo; phiên bản SDK đang chạy là nguồn cuối. Không tự fallback âm thầm nếu voice không hợp lệ. Batch có thể phải chờ live; tác vụ đang phát không bị ngắt.
- MCP giữ nguyên; nếu kết nối agent trên máy: `http://127.0.0.1:3900/mcp/`. Không bind WAN/LAN.
- Nghiệm thu trên M1 Max: kiểm tra preset, reference có quyền, video 60 s với phụ đề và 60 s không phụ đề, voiceover tiếng Việt, timing/cue export, 2 app live + batch, RAM, TTFA, RTF, dung lượng. Chưa benchmark/verify VoiceStudio full build ở Mac thật.
- Rollback: tắt launcher, dùng main upstream hoặc khôi phục service.py đã sao lưu; không xóa cache hay môi trường dùng chung.

Tests without models: `python -m unittest discover -s tests/dat_local -v`.
