import os
import queue
import threading
import tkinter as tk
import customtkinter as ctk
import ollama
import pyttsx3
import sounddevice as sd
import numpy as np
import whisper

# Required on Windows to initialize COM interface per background thread
try:
    import pythoncom
except ImportError:
    pythoncom = None

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")


class OfflineVoiceAssistant(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("Offline Voice Assistant (Multi-Model Memory)")
        self.geometry("640x740")

        # State Variables
        self.speech_queue = queue.Queue()
        self.current_state = "idle"
        self.listen_duration = 5

        # Fetch voices safely once at start
        self.voices = self._fetch_system_voices()

        # Load Whisper model directly once on start
        self.whisper_model = whisper.load_model("base")

        # PERSISTENT CONVERSATION HISTORY
        self.system_prompt = {
            "role": "system",
            "content": "You are a concise voice assistant. Speak naturally in short sentences without markdown, bullet points, or code blocks."
        }
        self.messages = [self.system_prompt]

        # Animation variables
        self.anim_radius = 20
        self.anim_growing = True

        # --- UI LAYOUT ---
        self.label = ctk.CTkLabel(self, text="Offline Voice Assistant", font=("Arial", 22, "bold"))
        self.label.pack(pady=(15, 5))

        # Model Selector Frame
        self.model_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.model_frame.pack(pady=5)

        self.model_label = ctk.CTkLabel(self.model_frame, text="Active Model:", font=("Arial", 12, "bold"))
        self.model_label.pack(side="left", padx=(0, 10))

        installed_models = self.get_ollama_models()
        default_model = installed_models[0] if installed_models else "qwen2.5:3b"

        self.model_dropdown = ctk.CTkOptionMenu(
            self.model_frame,
            values=installed_models,
            font=("Arial", 12),
            width=220
        )
        self.model_dropdown.set(default_model)
        self.model_dropdown.pack(side="left")

        # --- VOICE SELECTOR FRAME ---
        self.voice_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.voice_frame.pack(pady=5)

        self.voice_label = ctk.CTkLabel(self.voice_frame, text="Assistant Voice:", font=("Arial", 12, "bold"))
        self.voice_label.pack(side="left", padx=(0, 10))

        voice_options = [v.name for v in self.voices]
        self.voice_dropdown = ctk.CTkOptionMenu(
            self.voice_frame,
            values=voice_options if voice_options else ["Default"],
            font=("Arial", 12),
            width=220
        )
        if voice_options:
            self.voice_dropdown.set(voice_options[0])
        self.voice_dropdown.pack(side="left")

        # --- DURATION SETTINGS FRAME ---
        self.duration_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.duration_frame.pack(pady=5)

        self.duration_label = ctk.CTkLabel(self.duration_frame, text="Listen Duration (sec):", font=("Arial", 12, "bold"))
        self.duration_label.pack(side="left", padx=(0, 10))

        self.duration_entry = ctk.CTkEntry(self.duration_frame, width=60, font=("Arial", 12))
        self.duration_entry.insert(0, str(self.listen_duration))
        self.duration_entry.pack(side="left", padx=(0, 10))

        self.save_duration_btn = ctk.CTkButton(
            self.duration_frame,
            text="Save",
            font=("Arial", 12, "bold"),
            width=60,
            command=self.save_duration
        )
        self.save_duration_btn.pack(side="left")

        # Status Indicator Frame
        self.status_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.status_frame.pack(pady=5)

        self.canvas = tk.Canvas(self.status_frame, width=50, height=50, bg="#242424", highlightthickness=0)
        self.canvas.pack(side="left", padx=10)

        self.status_label = ctk.CTkLabel(
            self.status_frame,
            text="IDLE",
            font=("Arial", 14, "bold"),
            text_color="#808080"
        )
        self.status_label.pack(side="left")

        # Chat History Text Box
        self.text_box = ctk.CTkTextbox(self, width=580, height=300, wrap="word")
        self.text_box.pack(pady=10)

        # Action Buttons Frame
        self.btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.btn_frame.pack(pady=10)

        self.listen_button = ctk.CTkButton(
            self.btn_frame,
            text="🎤 Push to Speak",
            font=("Arial", 14, "bold"),
            height=40,
            width=200,
            command=self.start_listening_thread
        )
        self.listen_button.pack(side="left", padx=10)

        self.clear_button = ctk.CTkButton(
            self.btn_frame,
            text="🗑️ Clear Memory",
            font=("Arial", 14, "bold"),
            fg_color="#34495E",
            hover_color="#2C3E50",
            height=40,
            width=160,
            command=self.clear_conversation_history
        )
        self.clear_button.pack(side="left", padx=10)

        # Background Thread for TTS
        threading.Thread(target=self._tts_worker, daemon=True).start()

        # Start Visual Animation Loop
        self.animate_indicator()

    def _fetch_system_voices(self):
        try:
            if pythoncom:
                pythoncom.CoInitialize()
            engine = pyttsx3.init()
            voices = engine.getProperty('voices')
            engine.stop()
            del engine
            if pythoncom:
                pythoncom.CoUninitialize()
            return voices
        except Exception:
            return []

    # --- SETTINGS MANAGEMENT ---
    def save_duration(self):
        try:
            val = float(self.duration_entry.get().strip())
            if val <= 0:
                raise ValueError
            self.listen_duration = val
            self.update_textbox(f"[System]: Listening duration set to {self.listen_duration} seconds.\n")
        except ValueError:
            self.update_textbox("[System Error]: Please enter a valid number greater than 0.\n")

    def get_ollama_models(self):
        try:
            response = ollama.list()
            models = [m['name'] for m in response.get('models', [])]
            return models if models else ["qwen2.5:3b"]
        except Exception as e:
            print(f"Error fetching Ollama models: {e}")
            return ["qwen2.5:3b"]

    def clear_conversation_history(self):
        self.messages = [self.system_prompt]
        self.text_box.delete("1.0", "end")
        self.update_textbox("[System Memory Cleared]\n")

    def set_state(self, new_state):
        self.current_state = new_state
        labels = {
            "idle": ("IDLE", "#808080"),
            "listening": ("LISTENING...", "#E74C3C"),
            "processing": ("THINKING...", "#F39C12"),
            "speaking": ("SPEAKING...", "#2ECC71")
        }
        text, color = labels.get(new_state, ("IDLE", "#808080"))
        self.status_label.configure(text=text, text_color=color)

    def animate_indicator(self):
        self.canvas.delete("all")
        color_map = {
            "idle": "#404040",
            "listening": "#E74C3C",
            "processing": "#F39C12",
            "speaking": "#2ECC71"
        }
        color = color_map.get(self.current_state, "#404040")

        if self.current_state != "idle":
            if self.anim_growing:
                self.anim_radius += 1
                if self.anim_radius >= 22:
                    self.anim_growing = False
            else:
                self.anim_radius -= 1
                if self.anim_radius <= 12:
                    self.anim_growing = True
        else:
            self.anim_radius = 12

        center_x, center_y = 25, 25
        r = self.anim_radius

        self.canvas.create_oval(
            center_x - r, center_y - r, center_x + r, center_y + r,
            fill=color, outline=""
        )
        self.canvas.create_oval(
            center_x - 8, center_y - 8, center_x + 8, center_y + 8,
            fill="#FFFFFF", outline=""
        )

        self.after(40, self.animate_indicator)

    # --- AUDIO & PIPELINE LOGIC ---
    def start_listening_thread(self):
        self.listen_button.configure(state="disabled", text="Listening...")
        self.set_state("listening")
        threading.Thread(target=self.listen_and_process, daemon=True).start()

    def listen_and_process(self):
        try:
            sample_rate = 16000
            duration = self.listen_duration

            audio_data = sd.rec(int(duration * sample_rate), samplerate=sample_rate, channels=1, dtype='float32')
            sd.wait()

            self.after(0, lambda: self.set_state("processing"))

            result = self.whisper_model.transcribe(audio_data.flatten(), fp16=False)
            user_text = result.get("text", "").strip()

            if not user_text:
                raise Exception("No speech recognized")

            self.after(0, lambda user_text=user_text: self.update_textbox(f"\n You: {user_text}\n Assistant: "))

            self.messages.append({"role": "user", "content": user_text})

            if len(self.messages) > 11:
                self.messages = [self.system_prompt] + self.messages[-10:]

            self.stream_ollama_response()

        except Exception as e:
            err_msg = str(e)
            self.after(0, lambda: self.update_textbox(f"\n[Error/Status]: {err_msg}\n"))
            self.after(0, lambda: self.set_state("idle"))
            self.after(0, lambda: self.listen_button.configure(state="normal", text="🎤 Push to Speak"))

    def stream_ollama_response(self):
        selected_model = self.model_dropdown.get()

        response = ollama.chat(
            model=selected_model,
            messages=self.messages,
            stream=True
        )

        full_assistant_response = ""

        for chunk in response:
            content = chunk['message']['content']
            text_to_insert = content
            self.after(0, lambda t=text_to_insert: self.update_textbox(t))
            full_assistant_response += content

        self.messages.append({"role": "assistant", "content": full_assistant_response})

        if full_assistant_response.strip():
            self.speech_queue.put(full_assistant_response.strip())

    def _tts_worker(self):
        """Worker thread that dynamically creates and destroys pyttsx3 instances per request."""
        while True:
            text = self.speech_queue.get()
            if text:
                self.after(0, lambda: self.set_state("speaking"))
                try:
                    # Windows COM setup
                    if pythoncom:
                        pythoncom.CoInitialize()

                    engine = pyttsx3.init()
                    selected_voice_name = self.voice_dropdown.get()

                    for voice in self.voices:
                        if voice.name == selected_voice_name:
                            engine.setProperty('voice', voice.id)
                            break

                    engine.say(text)
                    engine.runAndWait()
                    engine.stop()
                    del engine

                    if pythoncom:
                        pythoncom.CoUninitialize()

                except Exception as ex:
                    print(f"TTS Error: {ex}")

            self.speech_queue.task_done()

            if self.speech_queue.empty():
                self.after(0, lambda: self.set_state("idle"))
                self.after(0, lambda: self.listen_button.configure(state="normal", text="🎤 Push to Speak"))

    def update_textbox(self, text):
        self.text_box.insert("end", text)
        self.text_box.see("end")


if __name__ == "__main__":
    app = OfflineVoiceAssistant()
    app.mainloop()