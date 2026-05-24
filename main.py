import shutil
import subprocess
import sys
import os
import pty
import textwrap

import checks


VERSION = "1.0.0"
AUTHOR = "Tangible Research Team"
DATE = "2026-05-18"
HALGO_REPO = "https://github.com/TangibleResearch/Halgorithem.git"
HALGO_DIR = "/Halgorithem"
SANDBOX_IMAGE = "python:3.11-slim"


class Neterror(Exception):
    """Raised when tsh needs the network but cannot reach it."""


def print_banner():
    print("Finding Data on tsh", flush=True)
    print(f"Tangible Shell (tsh) - Version {VERSION}", flush=True)
    print(f"Author: {AUTHOR}", f"Date: {DATE}", flush=True)
    print("Copyright 2026. All rights reserved.", flush=True)


def require_online():
    print("Checking internet connection...", flush=True)
    if not checks.is_online(host="github.com", port=443):
        print("Warning: tsh could not confirm internet access. Continuing to GitHub clone anyway.", flush=True)
        return
    print("Internet connection is active.", flush=True)


def run_docker_tui():
    if not shutil.which("docker"):
        raise RuntimeError("Docker CLI was not found. Install Docker Desktop and make sure the docker command is available.")

    setup_and_run = textwrap.dedent(f"""\
        set -e
        apt-get update
        apt-get install -y git
        git clone {HALGO_REPO} {HALGO_DIR}
        cd {HALGO_DIR}
        python3 -m venv venv
        source venv/bin/activate
        pip install clean-text stemming beautifulsoup4 html2text nltk openai pysbd requests scikit-learn spacy textacy rich quantulum3 markdown-it-py negspacy sympy
        python -m spacy download en_core_web_sm || python3 -m pip install --user stemming || pip install https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl
        python3 - <<'PY'
        from pathlib import Path

        core = Path("Halgorithem/core.py")
        source = core.read_text()
        source = source.replace(
            "from sentence_transformers import SentenceTransformer, util\\n",
            "from sklearn.feature_extraction.text import TfidfVectorizer\\nfrom sklearn.metrics.pairwise import cosine_similarity\\n",
        )
        source = source.replace(
            '_embedder = SentenceTransformer("all-MiniLM-L6-v2")',
            '# Hugging Face embedding model disabled in the tsh Docker sandbox.',
        )
        source = source.replace(
            '"embedding": _embedder.encode(chunk, convert_to_tensor=True),',
            '"embedding": None,',
        )
        start = source.index("    def support_score(self, claim, chunk):")
        end = source.index("\\n    # ── Math claims", start)
        source = (
            source[:start]
            + '''    def support_score(self, claim, chunk):
                vectorizer = TfidfVectorizer(stop_words="english")
                matrix = vectorizer.fit_transform([claim, chunk["text"]])
                return float(cosine_similarity(matrix[0], matrix[1])[0][0])
        '''
            + source[end:]
        )
        core.write_text(source)

        nlp = Path("Halgorithem/nlp.py")
        nlp.write_text(nlp.read_text().replace('spacy.load("en_core_web_lg")', 'spacy.load("en_core_web_sm")'))

        tui = Path("tui.py")
        tui.write_text(tui.read_text().replace("password=True", "password=False"))
        PY
        python3 tui.py
        """)
    command = ["docker", "run", "--rm", "-it"]
    if os.environ.get("OPENAI_API_KEY"):
        command.extend(["-e", "OPENAI_API_KEY"])
    command.extend([SANDBOX_IMAGE, "bash", "-lc", setup_and_run])

    print("Summoning temporary sandbox container...", flush=True)
    print("Cloning and launching Halgorithem tui.py...", flush=True)
    if os.name == "posix":
        return pty.spawn(command)
    return subprocess.run(command).returncode


def connect_halgo():
    require_online()
    return run_docker_tui()


def shell():
    print("\n--- Tangible Shell Ready ---")
    print("Type 'connect Halgo' to launch Halgorithem in a Docker sandbox.")
    print("You can also run: python main.py connect Halgo")
    print("Type 'exit' to close tsh.\n")

    while True:
        try:
            command = input("tsh> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0

        if not command:
            continue
        normalized = command.lower()
        if normalized == "exit":
            return 0
        if normalized == "connect halgo":
            return connect_halgo()

        print(f"Unknown command: {command}")
        print("Available command: connect Halgo")


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    print_banner()
    if argv:
        command = " ".join(argv).strip().lower()
        if command == "connect halgo":
            return connect_halgo()
        print(f"Unknown command: {' '.join(argv)}")
        print("Available command: connect Halgo")
        return 2
    return shell()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (Neterror, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1)
