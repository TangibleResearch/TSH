import shutil
import subprocess
import sys
import os
import pty
import textwrap
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

import checks


VERSION = "1.1.0"
AUTHOR = "Tangible Research Team"
DATE = "2026-06-24"
DEFAULT_ORG = "TangibleResearch"
HALGO_REPO = "https://github.com/TangibleResearch/Halgorithem.git"
HALGO_DIR = "/Halgorithem"
SANDBOX_IMAGE = "python:3.11-slim"
GITHUB_API = "https://api.github.com"


RUN_COMMAND_RE = re.compile(
    r"^\s*((?:python|python3|pip|uv|poetry|pdm|npm|pnpm|yarn|bun|docker|make|cargo|go)\b[^\n]*)",
    re.IGNORECASE,
)
CODE_BLOCK_RE = re.compile(r"```(?:\w+)?\n(.*?)```", re.DOTALL)
VAGUE_COMMANDS = {
    "python",
    "python3",
    "pip",
    "uv",
    "poetry",
    "npm",
    "pnpm",
    "yarn",
    "bun",
    "docker",
    "make",
    "cargo",
    "go",
}


@dataclass
class Project:
    name: str
    description: str
    url: str
    default_branch: str
    language: str
    run_command: str
    source: str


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


def github_request(url, accept="application/vnd.github+json"):
    headers = {
        "Accept": accept,
        "User-Agent": f"tsh/{VERSION}",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"

    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            payload = response.read()
            content_type = response.headers.get("content-type", "")
    except urllib.error.HTTPError as exc:
        message = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GitHub returned {exc.code} for {url}: {message}") from exc
    except urllib.error.URLError as exc:
        raise Neterror(f"Could not reach GitHub: {exc.reason}") from exc

    if "application/json" in content_type or accept.endswith("+json"):
        return json.loads(payload.decode("utf-8"))
    return payload.decode("utf-8", errors="replace")


def list_org_repos(org=DEFAULT_ORG):
    repos = []
    page = 1
    while True:
        url = f"{GITHUB_API}/orgs/{org}/repos?type=public&sort=full_name&per_page=100&page={page}"
        batch = github_request(url)
        if not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return repos


def fetch_repo_file(org, repo, path, ref):
    encoded_org = urllib.parse.quote(org)
    encoded_repo = urllib.parse.quote(repo)
    encoded_ref = urllib.parse.quote(ref, safe="")
    encoded_path = urllib.parse.quote(path, safe="/")
    url = f"https://raw.githubusercontent.com/{encoded_org}/{encoded_repo}/{encoded_ref}/{encoded_path}"
    headers = {"User-Agent": f"tsh/{VERSION}"}
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            return response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise RuntimeError(f"GitHub returned {exc.code} for {url}") from exc
    except urllib.error.URLError as exc:
        raise Neterror(f"Could not fetch {path} from {repo}: {exc.reason}") from exc


def repo_has_file(org, repo, path, ref):
    try:
        return fetch_repo_file(org, repo, path, ref) is not None
    except RuntimeError:
        return None


def extract_commands_from_readme(readme):
    if not readme:
        return []

    commands = []
    for block in CODE_BLOCK_RE.findall(readme):
        for line in block.splitlines():
            match = RUN_COMMAND_RE.match(line)
            if match:
                command = match.group(1).strip()
                if command and command.lower() not in VAGUE_COMMANDS and command not in commands:
                    commands.append(command)

    if commands:
        return commands[:3]

    for line in readme.splitlines():
        match = RUN_COMMAND_RE.match(line.strip("` "))
        if match:
            command = match.group(1).strip()
            if command and command.lower() not in VAGUE_COMMANDS and command not in commands:
                commands.append(command)
    return commands[:3]


def infer_run_command(org, repo):
    name = repo["name"]
    ref = repo.get("default_branch") or "main"

    for readme_name in ("README.md", "Readme.md", "readme.md"):
        readme = fetch_repo_file(org, name, readme_name, ref)
        commands = extract_commands_from_readme(readme)
        if commands:
            return " ; ".join(commands), readme_name

    if repo_has_file(org, name, "pyproject.toml", ref):
        return "python -m pip install -e .", "pyproject.toml"
    if repo_has_file(org, name, "requirements.txt", ref):
        return "pip install -r requirements.txt", "requirements.txt"
    if repo_has_file(org, name, "package.json", ref):
        return "npm install ; npm run dev", "package.json"
    if repo_has_file(org, name, "Cargo.toml", ref):
        return "cargo run", "Cargo.toml"
    if repo_has_file(org, name, "go.mod", ref):
        return "go run .", "go.mod"
    if repo_has_file(org, name, "main.py", ref):
        return "python main.py", "main.py"

    return "No run command found yet", "metadata"


def scan_projects(org=DEFAULT_ORG):
    print(f"Scanning github.com/{org} for projects...", flush=True)
    repos = list_org_repos(org)
    projects = []
    for repo in repos:
        if repo.get("archived"):
            continue
        run_command, source = infer_run_command(org, repo)
        projects.append(
            Project(
                name=repo["name"],
                description=repo.get("description") or "",
                url=repo.get("html_url") or "",
                default_branch=repo.get("default_branch") or "main",
                language=repo.get("language") or "Unknown",
                run_command=run_command,
                source=source,
            )
        )
    return projects


def print_projects(projects):
    if not projects:
        print("No projects found.")
        return

    width = max(len(project.name) for project in projects)
    for project in projects:
        print(f"\n{project.name.ljust(width)}  {project.language}")
        if project.description:
            print(f"  {project.description}")
        print(f"  Repo: {project.url}")
        print(f"  Get:  git clone {project.url} && cd {project.name}")
        print(f"  Run:  {project.run_command}")
        print(f"  From: {project.source}")


def projects_command(argv):
    org = DEFAULT_ORG
    if argv:
        org = argv[0]
    require_online()
    projects = scan_projects(org)
    print_projects(projects)
    return 0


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


def print_help():
    print("\nCommands")
    print("  help                 Show this command list.")
    print("  connect Halgo        Launch Halgorithem in a Docker sandbox.")
    print("  projects             Scan TangibleResearch and list project run commands.")
    print("  scan org             Same as projects.")
    print("  projects <org>       Scan a different GitHub org.")
    print("  exit                 Close tsh.\n")


def dispatch(command, interactive=False):
    normalized = command.strip().lower()
    parts = command.strip().split()
    lowered_parts = normalized.split()

    if not normalized:
        return None
    if normalized in {"exit", "quit"}:
        return 0
    if normalized in {"help", "--help", "-h"}:
        print_help()
        return None if interactive else 0
    if normalized == "connect halgo" or normalized == "connect halgorithem":
        return connect_halgo()
    if normalized in {"projects", "scan org", "scan projects"}:
        return projects_command([])
    if lowered_parts[:1] == ["projects"] and len(parts) == 2:
        return projects_command([parts[1]])
    if lowered_parts[:2] == ["scan", "org"] and len(parts) == 3:
        return projects_command([parts[2]])

    print(f"Unknown command: {command}")
    print("Type 'help' to see available commands.")
    return None if interactive else 2


def shell():
    print("\n--- Tangible Shell Ready ---")
    print("Type 'help' to see commands.")
    print("Type 'projects' to scan TangibleResearch for runnable projects.")
    print("Type 'exit' to close tsh.\n")

    while True:
        try:
            command = input("tsh> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0

        if not command:
            continue
        result = dispatch(command, interactive=True)
        if result is not None:
            return result


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    print_banner()
    if argv:
        return dispatch(" ".join(argv), interactive=False)
    return shell()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (Neterror, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1)
