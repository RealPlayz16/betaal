# Credits

Betaal is made by Ishaan. It builds on the work of the people below. It is a free prototype for **non-commercial use only**, because the wake word models are.

| Part | Made by | Licence |
| --- | --- | --- |
| "Hey Betaal" wake word model | Ishaan, trained on computer-made speech (see below) | **CC BY-NC-SA 4.0**, for non-commercial use only |
| "Hey Jarvis" wake word model, openWakeWord | David Scripka | Model CC BY-NC-SA 4.0, code Apache 2.0 |
| Pocket TTS and the "Stuart" voice | Kyutai | Model and voice CC BY 4.0, code MIT |
| Qwen3-VL (downloaded on first start) | Alibaba Cloud | Apache 2.0 |
| Whisper small.en, faster-whisper, CTranslate2 | OpenAI, SYSTRAN | MIT |
| Ollama, llama.cpp (see `ollama/lib/ollama`) | Ollama, ggml authors | MIT |
| Vosk and its small English model | Alpha Cephei | Apache 2.0 |
| Qt for Python (PySide6) | The Qt Company | LGPL 3.0, see [licenses](licenses); source at [code.qt.io](https://code.qt.io/cgit/pyside/pyside-setup.git/) |
| CUDA cuBLAS library (downloaded on first start, only on PCs with an NVIDIA card) | NVIDIA | NVIDIA CUDA EULA |
| PyTorch, ONNX Runtime | PyTorch and Microsoft | BSD 3-Clause, MIT |
| PyObjC (in the Mac version) | Ronald Oussoren and others | MIT |
| pyttsx3, pywinauto, keyboard, NumPy, SciPy and others | Their authors | See the `licenses` folder |

"Jarvis" is only an optional wake phrase that comes with openWakeWord. Betaal has no connection to Marvel or Disney.

## What the "Hey Betaal" model learned from

The "Hey Betaal" wake word model is released under the Creative Commons Attribution-NonCommercial-ShareAlike 4.0 licence
(CC BY-NC-SA 4.0, https://creativecommons.org/licenses/by-nc-sa/4.0/): you may use and share it for non-commercial purposes, with credit, under the same licence. It was trained
on speech made with these Piper voices and recordings:

| Data | Made by | Licence |
| --- | --- | --- |
| Rohan voice (Piper) | Trained on the Indic TTS data of IIT Madras (TTS Consortium, TDIL, MeitY) | IIT Madras Indic TTS licence, see below and `licenses/iitm-indic-tts-license.pdf` |
| Meera voice (Piper) | Its source page states no licence. It probably comes from the same IIT Madras Indic TTS data | Not stated; treated as the IIT Madras licence, see below |
| Pratham voice (Piper) | Its authors, see its model card | CC BY-NC-SA 4.0 |
| Google Nepali voices (Piper) | Google, see their model card | CC BY-SA 4.0 |
| LibriTTS-R and VCTK voices (Piper) | Their authors, see their model cards | CC BY 4.0 |
| Google FLEURS and Speech Commands recordings | Google | CC BY 4.0 |
| Speech embedding model (through openWakeWord) | Google | Apache 2.0 |

## IIT Madras Indic TTS

The Rohan voice, and probably the Meera voice, were trained on the Indic TTS data of IIT Madras. Its licence lets licensees make derivative works and distribute them freely. Redistributors must retain this copyright notice, quoted exactly from the licence:

> “ COPYRIGHT 2016 TTS Consortium, TDIL, Meity represented by Hema A Murthy & S Umesh, DEPARTMENT OF Computer Science and Engineering and Electrical Engineering, IIT Madras. ALL RIGHTS RESERVED”

The full licence is in `licenses/iitm-indic-tts-license.pdf`, unchanged. Its original address is https://www.iitm.ac.in/donlab/indictts/downloads/license.pdf; this copy comes from the Indic TTS corpus mirror kept by Swathanthra Malayalam Computing, https://gitlab.com/smc/indic-tts-speech-corpus (file `license.pdf`, SHA-256 e45a02755dcbb6015e3ff0a8e6de54a929ea5a85233e49773cb8c0fd6177b6ae).
