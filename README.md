# German vocabulary deck builder

Run the app on the PC with the RTX 3090. Install Python 3.9 or newer and Ollama, then open PowerShell in this folder and run:

```powershell
py -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
ollama pull qwen2.5:14b
.\.venv\Scripts\python -m streamlit run app.py
```

Keep Ollama running locally. If its desktop app is closed, start it or run `ollama serve`. The app uses localhost port 11434. You can enter another installed Ollama model in the web interface.

Paste one English word or phrase per line, upload a UTF-8 text file, or upload an Anki package and choose the field with the English vocabulary. For pictures, upload matching image files such as `apple.jpg` for “apple”. For an Anki package, select one note type and preview its text fields. Choose the English headword, then map other fields to German, IPA, examples, or verb labels. Choose FrontNotes or BackNotes to display extra text under its original label, or Skip to omit it. Mapped values take priority over generated text. Each source note with a headword produces a separate card. Embedded media and HTML formatting are omitted during text import. Upload pictures separately.

Click **Generate deck**, then download the package. Each card prompts in English and displays the German translation on the back. Both faces include IPA, a matching example sentence, and any supplied picture. Pronunciation is written IPA. Review the generated articles, verb labels, IPA and examples in Anki's browser.

Copy the downloaded .apkg to your Mac and open it with Anki, or choose **File → Import** in Anki. Only the generation PC needs Python and Ollama.

Run the tests with the virtual environment's Python using `python -m unittest test_app`.
