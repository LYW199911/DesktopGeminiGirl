import threading
from brain.plain_orders import type_order
from PyQt6.QtCore import QTimer
from lang import LANGUAGES, info, tr
from perception import pet_names
from perception.simplified import simplified
from perception.window_tracker import get_foreground_window_info


def recogniser(cfg):
    """The speech recognition chosen in the settings as a function of 16 kHz sound, or None when it is not set up."""
    hear, language = _recogniser(cfg), _language(cfg)
    if not hear:
        return None
    names = pet_names.corrector(cfg)
    return lambda pcm: names(simplified(hear(pcm)) if language == "zh" else hear(pcm) or "")


def _language(cfg) -> str:
    language = cfg.get("asr_language", "zh")
    return language if language == "auto" or language in LANGUAGES else "zh"


def _recogniser(cfg):
    way, language = str(cfg.get("asr_provider", "tencent") or "").strip(), _language(cfg)
    if way == "local_asr":
        from perception import voice_model
        from perception.local_asr import transcribe_pcm_local
        if not voice_model.ready():
            return None
        return lambda pcm: transcribe_pcm_local(pcm, language)
    if way == "gemini_audio":
        key = str(cfg.get("api_key", "") or "").strip()
        # Another provider's model is unknown to the Gemini API: asking for it only costs time
        model = str(cfg.get("model", "") or "").strip() if cfg.get("api_provider", "gemini") == "gemini" else ""
        if not key:
            return None
        from perception.local_asr import transcribe_pcm_gemini_audio
        return lambda pcm: transcribe_pcm_gemini_audio(pcm, api_key=key, model=model, language=language)
    sid, secret = str(cfg.get("tencent_secret_id", "") or "").strip(), str(cfg.get("tencent_secret_key", "") or "").strip()
    if not sid or not secret:
        return None
    from perception.tencent_asr import transcribe_pcm
    engine = LANGUAGES.get(language, info()).tencent            # (it has none that finds out the language itself)
    return lambda pcm: transcribe_pcm(pcm, sid, secret, engine)


class VoiceInputMixin:
    """Shared Push-to-Talk & Hotkey Voice Input lifecycle for both Classic and Dynamic controllers."""

    def _init_voice_input(self):
        self._voice_stream = None
        self._voice_chunks = []
        self._voice_recording = False
        self._voice_transcribing = False
        self._voice_context = None

        self.voice_toggle_requested.connect(self._toggle_voice_input)
        self.voice_result_ready.connect(self._on_voice_result)

        self.pet.voice_input_start.connect(self._start_voice_input)
        self.pet.voice_input_stop.connect(self._finish_voice_recording)

        self.voice_timeout_timer = QTimer(self)
        self.voice_timeout_timer.setSingleShot(True)
        self.voice_timeout_timer.timeout.connect(self._finish_voice_recording)

    def _show_voice_status(self, message: str):
        picture = getattr(self, "picture", None)
        if picture and picture.voice_status(message):
            return
        self.pet.show()
        self.pet.show_critique(message)

    def _toggle_voice_input(self):
        live = getattr(self, "live", None)      # while she watches along, the key talks to her directly
        if live and live.key_talk_end():
            return
        if self._voice_recording:
            self._finish_voice_recording()
        else:
            self._start_voice_input()

    def _start_voice_input(self):
        if getattr(self, "click_consent", None):
            self.click_consent.cancel()         # the user is speaking: she does not click meanwhile
        if self._voice_recording:
            return
        live = getattr(self, "live", None)
        if live and live.key_talk():
            return
        hk_label = self.config_mgr.get("voice_hotkey", "Ctrl+F1") or "Ctrl+F1"
        if self._voice_transcribing:
            self._show_voice_status(tr("喵呜，正在识别刚才的语音，请稍等一下~"))
            return
        picture = getattr(self, "picture", None)
        if picture:
            picture.takes_voice()               # a picture the user has framed is what the words will be about
        asr_provider = self.config_mgr.get("asr_provider", "tencent").strip()
        if asr_provider == "tencent":
            if not self.config_mgr.get("tencent_secret_id", "").strip() or not self.config_mgr.get("tencent_secret_key", "").strip():
                self._show_voice_status(tr("请先在设置中心填写腾讯云 SecretId 和 SecretKey（或切换为 Gemini 原生/本地语音识别），再按 {hk_label} 录音喵~", hk_label=hk_label))
                self.show_settings("声音")
                return
        elif asr_provider == "local_asr":
            from perception import voice_model
            if not voice_model.ready():
                self._show_voice_status(tr("我的耳朵还没装好，请在设置的「对她说话」里下载语音模型喵~"))
                self.show_settings("声音")
                return
        elif asr_provider == "gemini_audio":
            if not self.config_mgr.get("api_key", "").strip():
                self._show_voice_status(tr("使用 Gemini 原生语音识别需要先配置 Gemini API Key 喵~"))
                self.show_settings("AI 模型")
                return

        make_way = getattr(self, "make_way_for_user", None)     # she stops talking and thinking: the user goes first
        if not (make_way() if make_way else not self._is_analyzing):
            self._show_voice_status(tr("我正在回复上一条消息，等一下再语音输入吧~"))
            return

        try:
            import sounddevice as sd

            self._voice_context = get_foreground_window_info()
            if self._voice_context.get("is_self", False):
                self._voice_context["scene"] = "general"
                self._voice_context["rect"] = None
            self._voice_chunks = []
            self._voice_recording = True
            self.pet.set_voice_listening(True)

            def collect_audio(indata, frames, time_info, status):
                self._voice_chunks.append(indata.copy().tobytes())

            self._voice_stream = sd.InputStream(
                samplerate=16000,
                channels=1,
                dtype="int16",
                callback=collect_audio,
            )
            self._voice_stream.start()
            self.voice_timeout_timer.start(55000)
            if asr_provider == "local_asr":
                from perception.local_asr import warm_up
                warm_up(_language(self.config_mgr))             # ready by the time the user has finished
            expect = getattr(getattr(self, "engine", None), "expect_reply", None)
            if callable(expect):
                expect()                                        # warm agy in parallel while speaking
            self._show_voice_status(tr("正在倾听… 按 {hk_label} 或松开右键即可结束并识别", hk_label=hk_label))
            self.logger.info("语音输入开始录音。")
        except Exception as exc:
            self._voice_recording = False
            self.pet.set_voice_listening(False)
            if self._voice_stream is not None:
                try:
                    self._voice_stream.close()
                except Exception:
                    pass
                self._voice_stream = None
            self._show_voice_status(tr("无法启动麦克风录音：{exc}", exc=exc))
            self.logger.error(f"无法启动麦克风录音: {exc}")

    def _finish_voice_recording(self):
        live = getattr(self, "live", None)
        if live and live.key_talk_end():
            return
        if not self._voice_recording:
            return
        self.voice_timeout_timer.stop()
        self._voice_recording = False
        self.pet.set_voice_listening(False)

        stream = self._voice_stream
        self._voice_stream = None
        try:
            if stream is not None:
                stream.stop()
                stream.close()
        except Exception as exc:
            self.logger.error(f"停止麦克风录音时出错: {exc}")

        pcm_data = b"".join(self._voice_chunks)
        self._voice_chunks = []
        if not pcm_data:
            self._show_voice_status(tr("没有录到语音，请检查麦克风后重试喵~"))
            return

        self._voice_transcribing = True
        asr_provider = self.config_mgr.get("asr_provider", "tencent").strip()
        if asr_provider == "gemini_audio":
            self._show_voice_status(tr("录音结束，正在使用 Gemini 原生听写…"))
        elif asr_provider == "local_asr":
            self._show_voice_status(tr("录音结束，正在使用本地离线模型识别…"))
        else:
            self._show_voice_status(tr("录音结束，正在连接腾讯云识别…"))

        hear = recogniser(self.config_mgr)

        def recognize():
            try:
                text = hear(pcm_data) if hear else ""
                if not text:
                    self.voice_result_ready.emit(False, tr("没有听清你说了什么，再试一次吧~"))
                else:
                    self.voice_result_ready.emit(True, text)
            except Exception as exc:
                self.voice_result_ready.emit(False, str(exc))

        threading.Thread(target=recognize, daemon=True).start()

    def _on_voice_result(self, success: bool, text: str):
        self._voice_transcribing = False
        if not success:
            self._voice_context = None
            self._show_voice_status(tr("语音识别失败：{text}", text=text))
            self.logger.error(f"语音识别失败: {text}")
            return

        # What she is to write down for the user is a message to somebody else: not for the log
        self.logger.info("语音识别结果: （要她代为输入的话，不记）" if type_order(text) else f"语音识别结果: {text}")
        context = self._voice_context
        self._voice_context = None
        picture = getattr(self, "picture", None)
        if picture and picture.heard(text):
            return
        self._show_voice_status(tr("听到啦：{text}", text=text))
        self.handle_user_reply(text, context)

    def _cleanup_voice_input(self):
        if getattr(self, "voice_timeout_timer", None):
            self.voice_timeout_timer.stop()
        if getattr(self, "_voice_stream", None) is not None:
            try:
                self._voice_stream.stop()
                self._voice_stream.close()
            except Exception:
                pass
            self._voice_stream = None
        self._voice_recording = False
        try:
            self.pet.set_voice_listening(False)
        except Exception:
            pass
