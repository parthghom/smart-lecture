from dotenv import load_dotenv
import os
import torch
import soundfile as sf

from pyannote.audio import Pipeline

load_dotenv()

pipeline = Pipeline.from_pretrained(
    "pyannote/speaker-diarization-community-1",
    token=os.getenv("HF_TOKEN"),
)

pipeline.to(torch.device("cuda"))

audio_file = "test_audio/test2.wav"

# Load audio ourselves instead of using TorchCodec
waveform, sample_rate = sf.read(audio_file)

# Convert to torch tensor
waveform = torch.tensor(waveform, dtype=torch.float32)

# Make shape (channels, time)
if waveform.ndim == 1:
    waveform = waveform.unsqueeze(0)
else:
    waveform = waveform.T

# Put audio on GPU
waveform = waveform.to(torch.device("cuda"))

audio = {
    "waveform": waveform,
    "sample_rate": sample_rate,
}

diarization = pipeline(audio)

for turn, speaker in diarization.speaker_diarization:
    print(f"{turn.start:.1f}s -> {turn.end:.1f}s : {speaker}")